import ctypes
import sys
import threading
import time
from contextlib import closing
from ctypes import wintypes
from pathlib import Path
from typing import Any

import actions
import numpy as np
import sounddevice as sd
from llm import ask
from PySide6.QtCore import QByteArray, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QCloseEvent, QKeySequence, QMouseEvent, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)
from stt import Recorder, transcribe
from tools import TIMERS
from voice import STEP_MS, mouth_frames, sentences, synthesize

ASSETS = Path(__file__).resolve().parent.parent / "assets" / "model"
SIZE = 250

# Atajo global Ctrl+Shift+Espacio (API de Windows)
HOTKEY_ID = 1
MIC_HOTKEY_ID = 2  # Ctrl+Alt+Espacio: iniciar y detener el micrófono
MOD_ALT = 0x0001
MAX_RECORDING_MS = 60_000
WM_HOTKEY = 0x0312
MOD_CONTROL, MOD_SHIFT, MOD_NOREPEAT = 0x0002, 0x0004, 0x4000
VK_SPACE = 0x20


class Worker(QThread):
    piece = Signal(str)
    failed = Signal(str)
    speaking = Signal(list)

    def __init__(self, text: str, announcement: bool = False) -> None:
        super().__init__()
        self.text = text
        self.announcement = announcement  # se dice tal cual, sin pasar por el modelo
        self.silenced = threading.Event()  # calla la voz sin cortar el texto

    def run(self) -> None:
        reply = ""
        try:
            if self.announcement:
                reply = self.text
                self.piece.emit(reply)
            else:
                with closing(ask(self.text)) as pieces:
                    for piece in pieces:
                        if self.isInterruptionRequested():
                            return
                        reply += piece
                        self.piece.emit(piece)
        except Exception as error:
            self.failed.emit(str(error))
            return
        try:
            self.speak(reply)
        except Exception as error:
            print(f"Error de voz: {error}")

    def stop_voice(self) -> bool:
        return self.isInterruptionRequested() or self.silenced.is_set()

    def speak(self, text: str) -> None:
        for sentence in sentences(text):
            if self.stop_voice():
                return
            audio = synthesize(sentence)
            if audio is None or self.stop_voice():
                continue
            self.speaking.emit(mouth_frames(*audio))
            sd.play(*audio)
            self.wait_audio()

    def wait_audio(self) -> None:
        # Solo este hilo toca sounddevice, así no hay carreras con la interfaz.
        while sd.get_stream().active:
            if self.stop_voice():
                sd.stop()
                return
            self.msleep(30)


class Transcriber(QThread):
    heard = Signal(str)
    failed = Signal(str)

    def __init__(self, audio: np.ndarray[Any, Any]) -> None:
        super().__init__()
        self.audio = audio

    def run(self) -> None:
        try:
            self.heard.emit(transcribe(self.audio))
        except Exception as error:
            self.failed.emit(f"No pude transcribir: {error}")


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
        self.pending: tuple[str, bool] | None = None  # (mensaje, es_anuncio)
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

        self.recorder = Recorder()
        self.transcriber: Transcriber | None = None
        self.record_limit = QTimer(self, interval=MAX_RECORDING_MS)
        self.record_limit.setSingleShot(True)
        self.record_limit.timeout.connect(self.toggle_mic)

        self.mic = QPushButton("🎤")
        self.mic.setToolTip("Iniciar o detener el micrófono (Ctrl+Alt+Espacio)")
        self.mic.clicked.connect(self.toggle_mic)

        self.hush_button = QPushButton("✋")
        self.hush_button.setToolTip("Cortar lo que está diciendo")
        self.hush_button.clicked.connect(self.hush)

        self.voice_button = QPushButton("🔊")
        self.voice_button.setToolTip("Activar o desactivar la voz")
        self.voice_button.setCheckable(True)  # presionado = sin voz
        self.voice_button.toggled.connect(self.toggle_voice)

        self.countdown = QLabel()
        self.countdown.setStyleSheet(
            "background: #222; color: white; border-radius: 6px; padding: 4px 8px;"
        )
        self.countdown.hide()

        # Confirmación de acciones delicadas: solo estos botones las ejecutan
        self.action: actions.Pending | None = None
        self.run_at: float | None = None  # fin de la cuenta regresiva
        self.question = QLabel()
        self.question.setWordWrap(True)
        self.question.setTextFormat(Qt.TextFormat.PlainText)
        self.question.setStyleSheet(
            "background: #222; color: white; border-radius: 6px; padding: 6px;"
        )
        self.yes = QPushButton("Sí")
        self.yes.clicked.connect(self.accept_action)
        self.no = QPushButton("No")
        self.no.clicked.connect(self.cancel_action)
        self.confirm_box = QWidget()
        confirm_layout = QVBoxLayout(self.confirm_box)
        confirm_layout.setContentsMargins(0, 0, 0, 0)
        confirm_layout.addWidget(self.question)
        answers = QHBoxLayout()
        for button in (self.yes, self.no):
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            answers.addWidget(button)
        confirm_layout.addLayout(answers)
        self.confirm_box.hide()

        layout = QVBoxLayout(self)
        layout.addStretch()
        layout.addWidget(self.bubble)
        layout.addWidget(self.avatar)
        layout.addWidget(self.countdown, alignment=Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.confirm_box)
        layout.addWidget(self.entry)
        row = QHBoxLayout()
        row.addWidget(self.mic)
        row.addWidget(self.hush_button)
        row.addWidget(self.voice_button)
        layout.addLayout(row)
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
        self.register_hotkey()

    def register_hotkey(self) -> None:
        modifiers = MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT
        if not ctypes.windll.user32.RegisterHotKey(
            int(self.winId()), HOTKEY_ID, modifiers, VK_SPACE
        ):
            print("No pude registrar Ctrl+Shift+Espacio: quizá otra aplicación ya lo usa.")
        modifiers = MOD_CONTROL | MOD_ALT | MOD_NOREPEAT
        if not ctypes.windll.user32.RegisterHotKey(
            int(self.winId()), MIC_HOTKEY_ID, modifiers, VK_SPACE
        ):
            print("No pude registrar Ctrl+Alt+Espacio: quizá otra aplicación ya lo usa.")

    def summon(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()
        ctypes.windll.user32.SetForegroundWindow(int(self.winId()))
        self.entry.setFocus()

    def nativeEvent(
        self, eventType: QByteArray | bytes | bytearray | memoryview, message: int
    ) -> object:
        if eventType == b"windows_generic_MSG":
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == WM_HOTKEY and msg.wParam == HOTKEY_ID:
                self.summon()
                return True, 0
            if msg.message == WM_HOTKEY and msg.wParam == MIC_HOTKEY_ID:
                self.toggle_mic()
                return True, 0
        return super().nativeEvent(eventType, message)

    def check_action(self) -> None:
        if self.run_at is not None and self.action is not None:
            left = round(self.run_at - time.monotonic())
            if left > 0:
                self.question.setText(f"{self.action.description} en {left} s")
            else:
                self.execute_action()
            return
        self.action = actions.pending()
        if self.action is None:
            self.confirm_box.hide()
            return
        self.question.setText(f"¿{self.action.description}?")
        self.yes.show()
        self.no.setText("No")
        self.confirm_box.show()

    def accept_action(self) -> None:
        # Solo se acepta lo que está escrito en pantalla y sigue vigente
        if self.action is None or actions.pending() is not self.action:
            return
        if self.action.delay:
            self.run_at = time.monotonic() + self.action.delay
            self.yes.hide()
            self.no.setText("Cancelar")
            self.check_action()
            self.announce(f"Tienes {self.action.delay} segundos para cancelar.")
        else:
            self.execute_action()

    def execute_action(self) -> None:
        action = self.action
        if action is None:
            return
        self.reject_action()
        try:
            result = action.run()
        except Exception as error:
            result = f"No pude completar la acción: {error}"
        print(f"[confirmado] {action.description} -> {result}")
        self.announce(result)

    def reject_action(self) -> None:
        if self.action is not None:
            actions.discard(self.action)
        self.action = None
        self.run_at = None
        self.confirm_box.hide()

    def cancel_action(self) -> None:
        self.reject_action()
        self.announce("Cancelado, no hice nada.")

    def check_timers(self) -> None:
        self.check_action()
        now = time.monotonic()
        if self.worker is None and not self.recorder.recording:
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
        if not text:
            return
        self.entry.clear()
        if self.recorder.recording:  # escribir cancela la grabación
            self.stop_recording()
        self.submit(text)

    def submit(self, text: str, announcement: bool = False) -> None:
        if self.worker is None:
            self.start_worker(text, announcement)
        else:
            self.pending = (text, announcement)  # si llegan varios, gana el último
            self.interrupt()
            self.show_image("thinking")

    def announce(self, message: str) -> None:
        """Corta lo que esté diciendo y dice el mensaje nuevo."""
        if self.recorder.recording:  # no hablar encima del micrófono
            self.status(message)
            return
        self.submit(message, announcement=True)

    def interrupt(self) -> None:
        if self.worker is not None:
            self.worker.requestInterruption()
        self.talk_timer.stop()
        self.frames = []
        self.bubble.hide()

    def hush(self) -> None:
        if self.worker is None:
            return
        self.worker.silenced.set()
        if self.talk_timer.isActive():
            self.talk_timer.stop()
            self.frames = []
            self.show_image("idle")

    def toggle_voice(self, off: bool) -> None:
        self.voice_button.setText("🔇" if off else "🔊")
        if off:
            self.hush()

    def status(self, message: str) -> None:
        # Avisos del micrófono: se muestran aunque haya una respuesta cortándose
        self.bubble.setText(message)
        self.bubble.show()

    def stop_recording(self) -> np.ndarray[Any, Any]:
        self.record_limit.stop()
        self.mic.setText("🎤")
        return self.recorder.stop()

    def toggle_mic(self) -> None:
        if self.transcriber is not None:
            return
        if not self.recorder.recording:
            self.pending = None
            self.interrupt()  # que Nyx calle antes de escuchar
            try:
                self.recorder.start()
            except sd.PortAudioError as error:
                self.status(f"No pude abrir el micrófono: {error}")
                return
            self.record_limit.start()
            self.mic.setText("⏹")
            self.show_image("idle")
            self.status("🎤 Te escucho… pulsa otra vez para enviar.")
            return
        self.transcriber = Transcriber(self.stop_recording())
        self.transcriber.heard.connect(self.heard)
        self.transcriber.failed.connect(self.status)
        self.transcriber.finished.connect(self.transcribed)
        self.status("Transcribiendo…")
        self.transcriber.start()

    def heard(self, text: str) -> None:
        if not text:
            self.status("No escuché nada.")
            return
        print(f"Tú (voz): {text}")
        self.submit(text)

    def transcribed(self) -> None:
        if self.transcriber is not None:
            self.transcriber.wait()
        self.transcriber = None

    def start_worker(self, text: str, announcement: bool = False) -> None:
        self.reply = ""
        self.bubble.hide()
        self.show_image("thinking")
        self.worker = Worker(text, announcement)
        if self.voice_button.isChecked():
            self.worker.silenced.set()
        self.worker.piece.connect(self.add_piece)
        self.worker.failed.connect(self.show_text)
        self.worker.speaking.connect(self.start_talking)
        self.worker.finished.connect(self.done)
        self.worker.start()

    def muted(self) -> bool:
        if self.worker is not None and self.worker.isInterruptionRequested():
            return True
        return self.pending is not None or self.recorder.recording

    def start_talking(self, frames: list[bool]) -> None:
        # señal atrasada de una respuesta cortada o silenciada
        if self.muted() or (self.worker is not None and self.worker.silenced.is_set()):
            return
        self.frames = frames
        self.talk_timer.start()

    def add_piece(self, piece: str) -> None:
        if self.muted():
            return
        self.reply += piece
        self.show_text(self.reply)

    def show_text(self, text: str) -> None:
        if self.muted():
            return
        self.bubble.setText(text)
        self.bubble.show()

    def done(self) -> None:
        self.talk_timer.stop()
        self.frames = []
        if self.worker is not None:
            self.worker.wait()  # no soltar el QThread antes de que salga del todo
        self.worker = None
        self.show_image("idle")
        if self.pending is not None:
            text, announcement = self.pending
            self.pending = None
            self.start_worker(text, announcement)

    def closeEvent(self, event: QCloseEvent) -> None:
        ctypes.windll.user32.UnregisterHotKey(int(self.winId()), HOTKEY_ID)
        ctypes.windll.user32.UnregisterHotKey(int(self.winId()), MIC_HOTKEY_ID)
        self.hide()
        self.pending = None
        self.stop_recording()
        if self.transcriber is not None:
            self.transcriber.heard.disconnect()
            self.transcriber.wait()
        if self.worker is not None:
            self.worker.requestInterruption()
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
