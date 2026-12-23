import sys
import time
from pathlib import Path

import sounddevice as sd
from llm import ask
from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QCloseEvent, QKeySequence, QMouseEvent, QPixmap, QShortcut
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QVBoxLayout, QWidget
from tools import TIMERS
from voice import STEP_MS, mouth_frames, sentences, synthesize

ASSETS = Path(__file__).resolve().parent.parent / "assets" / "model"
SIZE = 250


class Worker(QThread):
    piece = Signal(str)
    failed = Signal(str)
    speaking = Signal(list)

    def __init__(self, text: str, announcement: bool = False) -> None:
        super().__init__()
        self.text = text
        self.announcement = announcement  # se dice tal cual, sin pasar por el modelo

    def run(self) -> None:
        reply = ""
        try:
            for piece in [self.text] if self.announcement else ask(self.text):
                reply += piece
                self.piece.emit(piece)
        except Exception as error:
            self.failed.emit(str(error))
            return
        try:
            self.speak(reply)
        except Exception as error:
            print(f"Error de voz: {error}")

    def speak(self, text: str) -> None:
        for sentence in sentences(text):
            audio = synthesize(sentence)  # se prepara mientras suena la anterior
            sd.wait()
            if self.isInterruptionRequested():
                return
            if audio is not None:
                self.speaking.emit(mouth_frames(*audio))
                sd.play(*audio)
        sd.wait()


class Pet(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose)

        self.images = {name: self._load(name) for name in ("idle", "talk", "blink", "thinking")}
        self.worker: Worker | None = None
        self.reply = ""

        self.bubble = QLabel()
        self.bubble.setWordWrap(True)
        self.bubble.setTextFormat(Qt.TextFormat.MarkdownText)
        self.bubble.setStyleSheet(
            "background: white; color: black; border-radius: 8px; padding: 8px;"
        )
        self.bubble.hide()

        self.avatar = QLabel()
        self.avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.entry = QLineEdit()
        self.entry.setPlaceholderText("Escribe y presiona Enter (Esc para salir)")
        self.entry.returnPressed.connect(self.send)

        self.countdown = QLabel()
        self.countdown.setStyleSheet(
            "background: #222; color: white; border-radius: 6px; padding: 4px 8px;"
        )
        self.countdown.hide()

        layout = QVBoxLayout(self)
        layout.addStretch()
        layout.addWidget(self.bubble)
        layout.addWidget(self.avatar)
        layout.addWidget(self.countdown, alignment=Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.entry)
        self.setFixedSize(320, 560)
        QShortcut(QKeySequence("Escape"), self).activated.connect(self.close)

        self.talk_timer = QTimer(self, interval=STEP_MS)
        self.talk_timer.timeout.connect(self.talk)
        self.frames: list[bool] = []

        self.blink_timer = QTimer(self, interval=4000)
        self.blink_timer.timeout.connect(self.blink)
        self.blink_timer.start()

        self.timer_check = QTimer(self, interval=500)
        self.timer_check.timeout.connect(self.check_timers)
        self.timer_check.start()

        self.show_image("idle")

    def check_timers(self) -> None:
        now = time.monotonic()
        if self.worker is None:
            for item in sorted(TIMERS):
                if item[0] <= now:
                    TIMERS.remove(item)
                    self.start_worker(f"⏰ {item[1]}", announcement=True)
                    break
        lines = []
        for end, message in sorted(TIMERS):
            minutes, seconds = divmod(max(0, round(end - now)), 60)
            lines.append(f"⏳ {minutes:02d}:{seconds:02d}  {message[:25]}")
        self.countdown.setText("\n".join(lines))
        self.countdown.setVisible(bool(lines))

    def _load(self, name: str) -> QPixmap:
        pixmap = QPixmap(str(ASSETS / f"{name}.png"))
        if pixmap.isNull():
            return pixmap
        return pixmap.scaled(
            SIZE,
            SIZE,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )

    def show_image(self, name: str) -> None:
        pixmap = self.images[name]
        self.avatar.setPixmap(self.images["idle"] if pixmap.isNull() else pixmap)

    def talk(self) -> None:
        opened = self.frames.pop(0) if self.frames else False
        self.show_image("talk" if opened else "idle")

    def blink(self) -> None:
        if self.worker is None:
            self.show_image("blink")
            QTimer.singleShot(150, self.end_blink)

    def end_blink(self) -> None:
        if self.worker is None:
            self.show_image("idle")

    def send(self) -> None:
        text = self.entry.text().strip()
        if not text or self.worker is not None:
            return
        self.entry.clear()
        self.start_worker(text)

    def start_worker(self, text: str, announcement: bool = False) -> None:
        self.reply = ""
        self.bubble.hide()
        self.show_image("thinking")
        self.worker = Worker(text, announcement)
        self.worker.piece.connect(self.add_piece)
        self.worker.failed.connect(self.show_text)
        self.worker.speaking.connect(self.start_talking)
        self.worker.finished.connect(self.done)
        self.worker.start()

    def start_talking(self, frames: list[bool]) -> None:
        self.frames = frames
        self.talk_timer.start()

    def add_piece(self, piece: str) -> None:
        self.reply += piece
        self.show_text(self.reply)

    def show_text(self, text: str) -> None:
        self.bubble.setText(text)
        self.bubble.show()

    def done(self) -> None:
        self.talk_timer.stop()
        self.worker = None
        self.show_image("idle")

    def closeEvent(self, event: QCloseEvent) -> None:
        self.hide()
        if self.worker is not None:
            self.worker.requestInterruption()
            sd.stop()
            self.worker.wait()
        event.accept()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.windowHandle().startSystemMove()


def run() -> None:
    app = QApplication(sys.argv)
    pet = Pet()
    pet.show()
    sys.exit(app.exec())
