import subprocess
from collections.abc import Callable
from datetime import datetime

import psutil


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


TOOLS: dict[str, Callable[[], str]] = {
    function.__name__: function
    for function in (get_datetime, get_battery, get_system_usage, get_gpu_usage)
}
