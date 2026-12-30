"""Acciones delicadas, solo se ejecutan desde los botones de la interfaz."""

import ctypes
import os
import subprocess
import threading
import time
import winreg
from collections.abc import Callable
from ctypes import wintypes
from dataclasses import dataclass, field
from pathlib import Path

import psutil
from send2trash import send2trash

EXPIRES = 60  # segundos para responder Sí o No
SHUTDOWN_DELAY = 30  # segundos para cancelar un apagado o reinicio
WM_CLOSE = 0x0010


def _desktop() -> Path:
    """Escritorio real del usuario, aunque esté redirigido (por ejemplo, a OneDrive)."""
    key_name = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_name) as key:
            return Path(os.path.expandvars(winreg.QueryValueEx(key, "Desktop")[0]))
    except OSError:
        return Path.home() / "Desktop"


OFFICE = _desktop() / "Nyx_office"
OFFICE.mkdir(parents=True, exist_ok=True)


@dataclass
class Pending:
    description: str
    run: Callable[[], str]
    delay: int = 0  # cuenta regresiva después de confirmar
    created: float = field(default_factory=time.monotonic)


_lock = threading.Lock()
_pending: Pending | None = None


def pending() -> Pending | None:
    """La acción que espera respuesta, si no ha vencido."""
    global _pending
    with _lock:
        if _pending and time.monotonic() - _pending.created > EXPIRES:
            _pending = None
        return _pending


def discard(action: Pending) -> None:
    global _pending
    with _lock:
        if _pending is action:
            _pending = None


def _propose(description: str, run: Callable[[], str], delay: int = 0) -> str:
    global _pending
    if pending() is not None:
        return "Ya hay una acción esperando respuesta. Primero pulsa Sí o No."
    with _lock:
        _pending = Pending(description, run, delay)
    return f"Todavía NO se ha hecho. El usuario debe pulsar Sí para: {description}"


def _inside(relative: str) -> Path | None:
    """Ruta dentro de Nyx_office, o None si se sale de ella."""
    root = OFFICE.resolve()
    path = (root / relative.strip()).resolve()
    return path if path.is_relative_to(root) else None


def _find(name: str) -> Path | str:
    """El archivo o carpeta pedido, o un mensaje que explica por qué no se pudo."""
    path = _inside(name)
    if path is None or path == OFFICE.resolve():
        return "Solo puedo tocar lo que está dentro de Nyx_office."
    if path.exists():
        return path
    wanted = name.strip().casefold()
    matches = [
        item
        for item in OFFICE.resolve().rglob("*")
        if wanted in (item.name.casefold(), item.stem.casefold())
    ]
    if len(matches) != 1:
        return f"No encontré un único «{name}» en Nyx_office."
    found = _inside(str(matches[0]))
    return found if found else "Solo puedo tocar lo que está dentro de Nyx_office."


def _relative(path: Path) -> str:
    return path.relative_to(OFFICE.resolve()).as_posix()


def list_office_files() -> str:
    """Muestra los archivos y carpetas de Nyx_office."""
    names = sorted(
        item.relative_to(OFFICE).as_posix() + ("/" if item.is_dir() else "")
        for item in OFFICE.rglob("*")
    )
    if not names:
        return "Nyx_office está vacía."
    extra = f" y {len(names) - 30} más" if len(names) > 30 else ""
    return ", ".join(names[:30]) + extra


def move_office_file(name: str, folder: str) -> str:
    """Mueve un archivo dentro de Nyx_office. folder: subcarpeta destino; «.» es la principal."""
    source = _find(name)
    if isinstance(source, str):
        return source
    directory = _inside(folder)
    if directory is None:
        return "Solo puedo mover cosas dentro de Nyx_office."
    target = directory / source.name
    if target.exists() or directory.is_relative_to(source):
        return "No puedo moverlo ahí: ya existe o es la misma carpeta."

    def run() -> str:
        if not source.exists() or target.exists() or _inside(str(target)) is None:
            return "Los archivos cambiaron; no moví nada."
        directory.mkdir(parents=True, exist_ok=True)
        source.rename(target)
        return f"Moví {source.name}."

    return _propose(f"Mover «{_relative(source)}» a «{_relative(directory)}»", run)


def delete_office_file(name: str) -> str:
    """Envía a la papelera un archivo o carpeta de Nyx_office."""
    path = _find(name)
    if isinstance(path, str):
        return path

    def run() -> str:
        if not path.exists() or _inside(str(path)) != path:
            return "El archivo cambió; no borré nada."
        send2trash(str(path))
        return f"Envié {path.name} a la papelera."

    return _propose(f"Enviar «{_relative(path)}» a la papelera", run)


def _windows(name: str) -> list[tuple[int, str]]:
    """Ventanas visibles cuyo programa o título coincide con name."""
    user32 = ctypes.windll.user32
    found: list[tuple[int, str, str]] = []

    def collect(hwnd: int, _: int) -> bool:
        length = user32.GetWindowTextLengthW(hwnd)
        if user32.IsWindowVisible(hwnd) and length:
            title = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, title, length + 1)
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value != os.getpid() and title.value != "Program Manager":
                try:
                    program = Path(psutil.Process(pid.value).name()).stem
                except psutil.Error:
                    program = ""
                found.append((hwnd, title.value, program))
        return True

    callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(collect)
    user32.EnumWindows(callback, 0)
    wanted = name.strip().casefold()
    if not wanted:
        return []
    exact = [(h, t) for h, t, p in found if p.casefold() == wanted]
    return exact or [(h, t) for h, t, _ in found if wanted in t.casefold()]


def close_program(name: str) -> str:
    """Cierra las ventanas de un programa, sin forzar. name: nombre del programa."""
    windows = _windows(name)
    if not windows:
        return f"No encontré ventanas de «{name}»."

    def run() -> str:
        for hwnd, _ in windows:
            ctypes.windll.user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
        return "Pedí el cierre. Si hay algo sin guardar, el programa puede preguntarte."

    titles = "; ".join(title[:40] for _, title in windows[:4])
    return _propose(f"Cerrar {len(windows)} ventana(s): {titles}", run)


def _shutdown(flag: str) -> str:
    # Con /t 0 no se fuerza el cierre de los programas
    subprocess.run(["shutdown", flag, "/t", "0"], check=True, timeout=10)
    return "Listo."


def power_action(action: str) -> str:
    """Energía del PC. Opciones: apagar, reiniciar, suspender, bloquear."""
    match action.strip().lower():
        case "apagar":
            return _propose("Apagar el PC", lambda: _shutdown("/s"), SHUTDOWN_DELAY)
        case "reiniciar":
            return _propose("Reiniciar el PC", lambda: _shutdown("/r"), SHUTDOWN_DELAY)
        case "suspender":
            ok = ctypes.windll.powrprof.SetSuspendState(0, 0, 0)
            return "PC suspendido." if ok else "No pude suspender el PC."
        case "bloquear":
            ok = ctypes.windll.user32.LockWorkStation()
            return "Sesión bloqueada." if ok else "No pude bloquear la sesión."
        case _:
            return "Solo puedo apagar, reiniciar, suspender o bloquear."


def empty_recycle_bin() -> str:
    """Vacía la papelera de reciclaje."""

    def run() -> str:
        # 7: sin confirmación, sin ventana de progreso y sin sonido de Windows
        failed = ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, 7)
        return "No pude vaciarla (quizá ya estaba vacía)." if failed else "Papelera vaciada."

    return _propose("Vaciar TODA la papelera (no se puede deshacer)", run)
