import json
import os
import shutil
import subprocess
import time
import webbrowser
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from urllib.parse import quote_plus

import psutil
from actions import (
    _desktop,
    close_program,
    delete_office_file,
    empty_recycle_bin,
    list_office_files,
    move_office_file,
    power_action,
)
from media import change_volume, control_media, control_mute, set_volume
from steam import open_game
from youtube import play_artist, play_youtube

# Solo se pueden abrir las aplicaciones lo que estén en este JSON.
APPS_FILE = Path(__file__).resolve().parent.parent / "apps.json"
APPS: dict[str, str] = (
    json.loads(APPS_FILE.read_text(encoding="utf-8")) if APPS_FILE.exists() else {}
)

NOTES = _desktop() / "Nyx_office" / "notas.md"
TIMERS: list[tuple[float, str]] = []  # (momento en que termina, mensaje)


SITES = {
    "github": "https://github.com",
    "youtube": "https://youtube.com",
    "gmail": "https://mail.google.com",
    "drive": "https://drive.google.com",
}


def get_datetime() -> str:
    """Devuelve la fecha y la hora actuales del PC."""
    now = datetime.now()
    hour = now.hour % 12 or 12
    verb = "Es la" if hour == 1 else "Son las"
    suffix = "a. m." if now.hour < 12 else "p. m."
    return f"{verb} {hour}:{now:%M} {suffix} del {now:%d/%m/%Y}."


def get_battery() -> str:
    """Devuelve el nivel de batería del PC y si está conectado."""
    battery = psutil.sensors_battery()
    if battery is None:
        return "Este equipo no reporta batería."
    state = "conectado" if battery.power_plugged else "sin conectar"
    return f"{battery.percent:.0f} %, {state}"


def get_system_usage() -> str:
    """Devuelve el porcentaje de uso de CPU y de memoria RAM."""
    cpu = psutil.cpu_percent(interval=0.5)
    ram = psutil.virtual_memory().percent
    return f"CPU: {cpu} %, RAM: {ram} %"


def get_gpu_usage() -> str:
    """Devuelve uso, temperatura y memoria de la GPU NVIDIA."""
    command = [
        "nvidia-smi",
        "--query-gpu=utilization.gpu,temperature.gpu,memory.used,memory.total",
        "--format=csv,noheader,nounits",
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=5, check=True)
    except OSError, subprocess.SubprocessError:
        return "No pude consultar la GPU."
    use, temperature, used, total = result.stdout.splitlines()[0].split(", ")
    return f"Uso: {use} %, temperatura: {temperature} °C, VRAM: {used} de {total} MiB"


def open_app(name: str) -> str:
    """Abre una aplicación de APPS."""
    command = APPS.get(name.strip().lower())
    path = shutil.which(command) if command else None
    if path is None:
        return f"No puedo abrir «{name}»."
    os.startfile(path)
    return f"Abrí {name}."


open_app.__doc__ = f"Abre una aplicación. Opciones: {', '.join(APPS)}."


def open_site(name: str) -> str:
    """Abre un sitio web. Opciones: github, youtube, gmail, drive."""
    url = SITES.get(name.strip().lower())
    if url is None:
        return f"«{name}» no está en mi lista de sitios."
    webbrowser.open(url)
    return f"Abrí {name}."


def search_web(query: str) -> str:
    """Abre en el navegador una búsqueda en Google."""
    webbrowser.open(f"https://www.google.com/search?q={quote_plus(query)}")
    return f"Abrí la búsqueda de «{query}»."


def search_youtube(query: str) -> str:
    """Busca un tema en YouTube y muestra los resultados, sin reproducir nada."""
    if not query.strip():
        return "Dime qué quieres buscar en YouTube."
    webbrowser.open(f"https://www.youtube.com/results?search_query={quote_plus(query)}")
    return f"Busqué «{query}» en YouTube."


def set_timer(minutes: float, message: str = "Se acabó el tiempo.") -> str:
    """Programa un temporizador en minutos, con un mensaje de aviso."""
    seconds = float(minutes) * 60
    if not 0 < seconds <= 24 * 3600:
        return "El temporizador debe durar entre unos segundos y 24 horas."
    TIMERS.append((time.monotonic() + seconds, message))
    return f"Temporizador de {float(minutes):g} minutos programado."


def save_note(text: str) -> str:
    """Guarda una nota del usuario."""
    NOTES.parent.mkdir(exist_ok=True)
    with NOTES.open("a", encoding="utf-8") as file:
        file.write(f"- {datetime.now():%d/%m/%Y %H:%M}: {text}\n")
    return "Nota guardada."


TOOLS: dict[str, Callable[..., str]] = {
    function.__name__: function
    for function in (
        get_datetime,
        get_battery,
        get_system_usage,
        get_gpu_usage,
        open_app,
        open_site,
        search_web,
        search_youtube,
        play_youtube,
        play_artist,
        open_game,
        control_media,
        change_volume,
        set_volume,
        control_mute,
        set_timer,
        save_note,
        close_program,
        delete_office_file,
        empty_recycle_bin,
        list_office_files,
        move_office_file,
        power_action,
    )
}
