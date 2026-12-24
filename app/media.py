"""Volumen y reproducción con las funciones de Windows, sin simular teclado ni mouse."""

import asyncio
import re
import unicodedata
from collections.abc import Callable
from ctypes import COMError
from typing import Any

import comtypes
from pycaw.pycaw import AudioUtilities
from winrt.windows.media.control import (
    GlobalSystemMediaTransportControlsSession as Session,
)
from winrt.windows.media.control import (
    GlobalSystemMediaTransportControlsSessionManager as MediaManager,
)
from winrt.windows.media.control import (
    GlobalSystemMediaTransportControlsSessionPlaybackStatus as Status,
)
from youtube import play_youtube

VOLUME_STEP = 10  # puntos por orden si no se dice cuántos

# El modelo no siempre usa la palabra exacta
ACTIONS = {
    "reproducir": "reproducir",
    "reanudar": "reproducir",
    "continuar": "reproducir",
    "pausar": "pausar",
    "pausa": "pausar",
    "detener": "pausar",
    "siguiente": "siguiente",
    "adelantar": "siguiente",
    "anterior": "anterior",
    "devolver": "anterior",
    "regresar": "anterior",
    "retroceder": "anterior",
}
DIRECTIONS = {
    "subir": 1,
    "sube": 1,
    "aumentar": 1,
    "bajar": -1,
    "baja": -1,
    "disminuir": -1,
}
MUTE_ACTIONS = {"silenciar": True, "activar": False}


async def _title(session: Session) -> str | None:
    properties = await session.try_get_media_properties_async()
    return properties.title if properties else None


async def _send(action: str) -> bool | None:
    """None si no hay nada reproduciéndose; si no, si la aplicación aceptó la orden."""
    manager = await MediaManager.request_async()
    playing = [
        item
        for item in manager.get_sessions()
        if item.get_playback_info().playback_status == Status.PLAYING
    ]
    session = playing[0] if playing else manager.get_current_session()
    if session is None:
        return None
    print(f"[multimedia] {action} en {session.source_app_user_model_id}")
    if action == "reproducir":
        return await session.try_play_async()
    if action == "pausar":
        return await session.try_pause_async()
    if action == "siguiente":
        return await session.try_skip_next_async()
    # Muchos reproductores reinician la canción con la primera orden: si el título
    # no cambió, se envía otra
    title = await _title(session)
    if not await session.try_skip_previous_async():
        return False
    await asyncio.sleep(1)
    if title is not None and await _title(session) == title:
        return await session.try_skip_previous_async()
    return True


def control_media(action: str) -> str:
    """Controla música o video (no volumen): reproducir, pausar, siguiente, anterior."""
    action = ACTIONS.get(action.strip().lower(), "")
    if not action:
        return "Solo puedo reproducir, pausar, pasar a la siguiente o volver a la anterior."
    accepted = asyncio.run(_send(action))
    if accepted is None:
        return "No encontré nada que controlar."
    return f"Listo: {action}." if accepted else f"La aplicación no permitió {action}."


def _with_volume(operation: Callable[[Any], str]) -> str:
    """Ejecuta una operación sobre el volumen principal de Windows."""
    # Las herramientas corren en un hilo distinto al principal: hay que iniciar COM
    comtypes.CoInitialize()  # type: ignore[no-untyped-call]
    try:
        return operation(AudioUtilities.GetSpeakers().EndpointVolume)
    except COMError:
        return "No pude cambiar el volumen."
    finally:
        comtypes.CoUninitialize()  # type: ignore[no-untyped-call]


def _apply_volume(new_level: Callable[[float], float], unmute: bool) -> str:
    """Cambia el volumen según el nivel actual (escala de 0.0 a 1.0)."""

    def operation(volume: Any) -> str:
        level = min(1.0, max(0.0, new_level(volume.GetMasterVolumeLevelScalar())))
        volume.SetMasterVolumeLevelScalar(level, None)
        if unmute and level > 0:
            volume.SetMute(0, None)
        muted = " (sigue silenciado)" if volume.GetMute() else ""
        return f"Volumen al {round(level * 100)} %{muted}."

    return _with_volume(operation)


def _number(value: object) -> float:
    # El modelo a veces envía el número como texto, incluso con «%»
    return float(str(value).strip().rstrip("%"))


def change_volume(direction: str, amount: int = VOLUME_STEP) -> str:
    """Suma o resta puntos al volumen del PC. direction: subir o bajar. amount: cuántos puntos."""
    sign = DIRECTIONS.get(direction.strip().lower())
    if sign is None:
        return "Solo puedo subir o bajar el volumen."
    points = _number(amount)
    if not 0 < points <= 100:
        return "La cantidad debe estar entre 1 y 100."
    return _apply_volume(lambda current: current + sign * points / 100, unmute=sign > 0)


def set_volume(level: int) -> str:
    """Deja el volumen del PC en un porcentaje exacto, de 0 a 100. No suma ni resta."""
    value = _number(level)
    if not 0 <= value <= 100:
        return "El volumen va de 0 a 100."
    return _apply_volume(lambda _: value / 100, unmute=True)


def control_mute(action: str) -> str:
    """Silencia el PC o le quita el silencio, sin cambiar el nivel. Opciones: silenciar, activar."""
    muted = MUTE_ACTIONS.get(action.strip().lower())
    if muted is None:
        return "Solo puedo silenciar o activar el sonido."

    def operation(volume: Any) -> str:
        volume.SetMute(int(muted), None)
        return "PC silenciado." if muted else "Sonido activado."

    return _with_volume(operation)


# Órdenes cortas que se ejecutan sin pasar por el modelo
_THING = r"(?: (?:la |el )?(?:musica|cancion|video))?"
_UP = r"sube|subir|subele|aumenta|aumentar"
_DOWN = r"baja|bajar|bajale|disminuye|disminuir"
_VOLUME = r"(?: (?:el )?volumen)?"
_PERCENT = r"(\d{1,3})(?: por ciento)?"
# «a 30» fija el nivel; «un 10», «en 10» o solo «10» suman o restan
_SET_VOLUME = (
    rf"(?:(?:{_UP}|{_DOWN}){_VOLUME} (?:a|al)"
    r"|(?:(?:pon|poner|ponle|ajusta|ajustar|deja) )?(?:el )?volumen (?:a|al|en))"
    rf" {_PERCENT}"
)
_CHANGE_VOLUME = rf"({_UP}|{_DOWN}){_VOLUME}(?: (?:un|en))? {_PERCENT}"
_DEVICE = r"(?: (?:mi |el )?(?:pc|computador|equipo|volumen|audio|sonido))?"
_MUTE = (
    rf"(?:(?:silencia|silenciar|mutea|mutear){_DEVICE}|quita(?:le)? el (?:sonido|volumen|audio))"
)
_UNMUTE = (
    rf"(?:(?:desmutea|desmutear){_DEVICE}|quita(?:le)? el silencio{_DEVICE}"
    r"|activa(?:r)? el (?:sonido|volumen|audio))"
)
_ALBUM = r"(?:pon|ponme|reproduce) (?:el )?(album .+)"
COMMANDS: list[tuple[str, str]] = [
    (r"(?:sube|subir|subele|aumenta)(?: (?:el |al )?volumen)?", "subir"),
    (r"(?:baja|bajar|bajale|disminuye)(?: (?:el |al )?volumen)?", "bajar"),
    (rf"(?:pausa|pausar|pausalo|pausala){_THING}", "pausar"),
    (rf"(?:reproduce|reproducir|reanuda|continua|play){_THING}", "reproducir"),
    (rf"(?:(?:pasa a |pon )?(?:la )?)?siguiente{_THING}", "siguiente"),
    (r"(?:(?:pon |regresa a |devuelve a )?(?:la )?)?(?:cancion )?anterior", "anterior"),
    (r"(?:devuelve|devolver|regresa|retrocede)(?: (?:la )?cancion)?", "anterior"),
]


def quick_command(text: str) -> str | None:
    """Ejecuta la orden si el texto es exactamente una orden conocida; si no, None."""
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    plain = " ".join(re.findall(r"[a-z0-9]+", plain))
    plain = re.sub(r"^(?:nyx|nix|niks) | por favor$| un poco$", "", plain)
    if match := re.fullmatch(_ALBUM, plain):
        return play_youtube(match[1])
    if match := re.fullmatch(_SET_VOLUME, plain):
        return set_volume(int(match[1]))
    if match := re.fullmatch(_CHANGE_VOLUME, plain):
        direction = "subir" if re.fullmatch(_UP, match[1]) else "bajar"
        return change_volume(direction, int(match[2]))
    if re.fullmatch(_MUTE, plain):
        return control_mute("silenciar")
    if re.fullmatch(_UNMUTE, plain):
        return control_mute("activar")
    for pattern, action in COMMANDS:
        if re.fullmatch(pattern, plain):
            if action in ("subir", "bajar"):
                return change_volume(action)
            return control_media(action)
    return None
