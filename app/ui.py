import sys
from pathlib import Path

from llm import ask
from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QCloseEvent, QKeySequence, QMouseEvent, QPixmap, QShortcut
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QVBoxLayout, QWidget

ASSETS = Path(__file__).resolve().parent.parent / "assets" / "model"
SIZE = 250


class Worker(QThread):
    piece = Signal(str)
    failed = Signal(str)

    def __init__(self, text: str) -> None:
        super().__init__()
        self.text = text

    def run(self) -> None:
        try:
            for piece in ask(self.text):
                self.piece.emit(piece)
        except Exception as error:
            self.failed.emit(str(error))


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

        layout = QVBoxLayout(self)
        layout.addStretch()
        layout.addWidget(self.bubble)
        layout.addWidget(self.avatar)
        layout.addWidget(self.entry)
        self.setFixedSize(320, 560)
        QShortcut(QKeySequence("Escape"), self).activated.connect(self.close)

        self.talk_timer = QTimer(self, interval=150)
        self.talk_timer.timeout.connect(self.talk)
        self.mouth_open = False

        self.blink_timer = QTimer(self, interval=4000)
        self.blink_timer.timeout.connect(self.blink)
        self.blink_timer.start()

        self.show_image("idle")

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
        self.mouth_open = not self.mouth_open
        self.show_image("talk" if self.mouth_open else "idle")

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
        self.reply = ""
        self.bubble.hide()
        self.show_image("thinking")
        self.worker = Worker(text)
        self.worker.piece.connect(self.add_piece)
        self.worker.failed.connect(self.show_text)
        self.worker.finished.connect(self.done)
        self.worker.start()

    def add_piece(self, piece: str) -> None:
        if not self.talk_timer.isActive():
            self.talk_timer.start()
        self.reply += piece
        self.show_text(self.reply)

    def show_text(self, text: str) -> None:
        self.bubble.setText(text)
        self.bubble.show()

    def done(self) -> None:
        self.talk_timer.stop()
        self.worker = None
        self.show_image("idle")

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.windowHandle().startSystemMove()

    def closeEvent(self, event: QCloseEvent) -> None:
        self.hide()
        if self.worker is not None:
            self.worker.wait()
        event.accept()


def run() -> None:
    app = QApplication(sys.argv)
    pet = Pet()
    pet.show()
    sys.exit(app.exec())
