import re
import unicodedata
from functools import cache
from pathlib import Path
from typing import Any

import numpy as np
from kokoro_onnx import Kokoro

MODELS = Path(__file__).resolve().parent.parent / "assets" / "voice"
VOICE = "jf_alpha"
LANG = "es"
STEP_MS = 90  # cada cuánto se actualiza la boca


@cache
def _model() -> Kokoro:
    return Kokoro(str(MODELS / "kokoro-v1.0.onnx"), str(MODELS / "voices-v1.0.bin"))


def synthesize(text: str) -> tuple[Any, int] | None:
    """Convierte texto en audio. Devuelve None si no hay nada que leer."""
    plain = re.sub(r"[*_`#«»]", "", text)
    clean = "".join(
        char
        for char in plain
        if char == "°"
        or (unicodedata.category(char) not in {"So", "Sk"} and char not in "\ufe0f\u200d")
    ).strip()
    if not clean:
        return None
    samples, rate = _model().create(clean, voice=VOICE, speed=1.0, lang=LANG)
    return samples, rate


def sentences(text: str) -> list[str]:
    """Divide el texto en frases para empezar a hablar antes."""
    return [
        part for part in re.split(r"(?<=[.!?…])\s+(?=[A-ZÁÉÍÓÚÑ¿¡«*])|\n+", text) if part.strip()
    ]


def mouth_frames(samples: Any, rate: int) -> list[bool]:
    """Boca abierta o cerrada en cada tramo, según el volumen del audio."""
    size = rate * STEP_MS // 1000
    levels = [
        float(np.sqrt(np.mean(np.square(samples[start : start + size]))))
        for start in range(0, len(samples), size)
    ]
    threshold = max(levels) * 0.3
    loud = [level > threshold for level in levels]
    # Se mantiene abierta un tramo más, sin pasar de 3 seguidos.
    frames: list[bool] = []
    for index, is_loud in enumerate(loud):
        opened = is_loud or (index > 0 and loud[index - 1])
        if frames[-3:] == [True, True, True]:
            opened = False
        frames.append(opened)
    return frames
