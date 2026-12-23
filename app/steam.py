"""Busca los juegos instalados en Steam (Windows) y los abre."""

import difflib
import os
import re
import unicodedata
import winreg
from pathlib import Path

IGNORED = {"228980"}  # Steamworks Common Redistributables: no es un juego


def _steam_path() -> Path | None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            return Path(winreg.QueryValueEx(key, "SteamPath")[0])
    except OSError:
        return None


def _values(file: Path, key: str) -> list[str]:
    """Valores de una clave en un archivo VDF/ACF de Steam."""
    try:
        text = file.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    found = re.findall(rf'"{key}"\s+"((?:\\.|[^"\\])*)"', text)
    return [re.sub(r"\\(.)", r"\1", value) for value in found]


def installed_games() -> dict[str, str]:
    """Devuelve {nombre del juego: appid} de todas las bibliotecas."""
    root = _steam_path()
    if root is None:
        return {}
    libraries = {root}
    libraries.update(map(Path, _values(root / "steamapps" / "libraryfolders.vdf", "path")))
    games: dict[str, str] = {}
    for library in libraries:
        for manifest in (library / "steamapps").glob("appmanifest_*.acf"):
            appid, name = _values(manifest, "appid"), _values(manifest, "name")
            if appid and name and appid[0] not in IGNORED:
                games[name[0]] = appid[0]
    return games


def _normalize(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return " ".join(re.findall(r"[a-z0-9]+", plain.lower()))


def find_games(query: str, games: dict[str, str]) -> list[str]:
    """Nombres que coinciden: exacto, luego parcial y por último parecido."""
    wanted = _normalize(query)
    if not wanted:
        return []
    names = {_normalize(name): name for name in games}
    if wanted in names:
        return [names[wanted]]
    partial = [name for plain, name in names.items() if wanted in plain]
    if partial:
        return sorted(partial)
    close = difflib.get_close_matches(wanted, names, n=1, cutoff=0.6)
    return [names[plain] for plain in close]


def open_game(name: str) -> str:
    """Abre un juego instalado en Steam a partir de su nombre."""
    games = installed_games()
    if not games:
        return "No encontré juegos instalados en Steam."
    matches = find_games(name, games)
    if not matches:
        return f"No encontré «{name}» entre los juegos instalados."
    if len(matches) > 1:
        return f"Hay varios parecidos: {', '.join(matches[:5])}. ¿Cuál abro?"
    os.startfile(f"steam://rungameid/{games[matches[0]]}")
    return f"Abrí {matches[0]}."
