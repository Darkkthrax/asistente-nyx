"""Grabación del micrófono y transcripción local con faster-whisper."""

from functools import lru_cache
from typing import Any

import numpy as np
import sounddevice as sd
from faster_whisper import WhisperModel

SAMPLE_RATE = 16000  # frecuencia que espera Whisper al recibir un arreglo
MODEL_SIZE = "small"  # "base" es más rápido; "medium", más pesado


class Recorder:
    def __init__(self) -> None:
        self.stream: sd.InputStream | None = None
        self.chunks: list[np.ndarray[Any, Any]] = []

    @property
    def recording(self) -> bool:
        return self.stream is not None

    def start(self) -> None:
        self.chunks = []
        stream = sd.InputStream(
            samplerate=SAMPLE_RATE, channels=1, dtype="float32", callback=self._collect
        )
        stream.start()
        self.stream = stream

    def _collect(self, data: np.ndarray[Any, Any], *_: object) -> None:
        self.chunks.append(data.copy())

    def stop(self) -> np.ndarray[Any, Any]:
        if self.stream is not None:
            self.stream.stop()
            self.stream.close()
            self.stream = None
        if not self.chunks:
            return np.zeros(0, dtype=np.float32)
        return np.concatenate(self.chunks)[:, 0]


@lru_cache(maxsize=1)
def _model() -> WhisperModel:
    # En CPU para no quitarle VRAM al modelo de Ollama
    return WhisperModel(MODEL_SIZE, device="cpu", compute_type="int8")


def transcribe(audio: np.ndarray[Any, Any]) -> str:
    if audio.size < SAMPLE_RATE // 2:  # menos de medio segundo
        return ""
    segments, _ = _model().transcribe(audio, language="es", vad_filter=True)
    return " ".join(segment.text.strip() for segment in segments).strip()
