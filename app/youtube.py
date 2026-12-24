"""Busca un video con la YouTube Data API y lo abre en el navegador."""

import html
import json
import os
import random
import re
import webbrowser
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

API_URL = "https://www.googleapis.com/youtube/v3"


# Si piden una de estas versiones, no se agrega «audio»
OTHER_VERSION = re.compile(r"\b(audio|videoclip|video oficial|official video|en vivo)\b", re.I)


ALBUM = re.compile(r"\b(álbum|album)\b", re.I)


def _song_query(query: str) -> str:
    """Prefiere la versión de solo audio, salvo que se pida otra."""
    return query if OTHER_VERSION.search(query) else f"{query} audio"


def _get(resource: str, key: str, **params: str | int) -> list[dict[str, Any]]:
    """Consulta la API y devuelve los elementos de la respuesta."""
    # La clave va en una cabecera para que no quede en la URL
    request = Request(f"{API_URL}/{resource}?{urlencode(params)}", headers={"X-Goog-Api-Key": key})
    with urlopen(request, timeout=10) as response:
        items: list[dict[str, Any]] = json.load(response).get("items", [])
    return items


def _first_video(query: str, key: str) -> tuple[str, str] | None:
    """(URL, título) del primer video, o None si no hay ninguno."""
    items = _get("search", key, part="snippet", type="video", maxResults=1, q=query)
    if not items:
        return None
    url = f"https://www.youtube.com/watch?v={items[0]['id']['videoId']}"
    return url, html.unescape(items[0]["snippet"]["title"])


def _artist_mix(artist: str, key: str) -> tuple[str, str] | None:
    """(URL, título) del mix de YouTube a partir de una canción del artista."""
    items = _get(
        "search",
        key,
        part="snippet",
        type="video",
        videoCategoryId="10",  # Música
        maxResults=5,
        q=_song_query(artist),
    )
    if not items:
        return None
    # La canción inicial se elige al azar para variar el mix
    seed = random.choice(items)
    video_id = seed["id"]["videoId"]
    # El enlace del mix no está documentado por Google: podría dejar de funcionar
    url = f"https://www.youtube.com/watch?v={video_id}&list=RD{video_id}&start_radio=1"
    return url, f"Mix a partir de {html.unescape(seed['snippet']['title'])}"


def _playlist(query: str, key: str) -> tuple[str, str] | None:
    """(URL, título) de la primera lista que tenga un video disponible."""
    for playlist in _get("search", key, part="snippet", type="playlist", maxResults=3, q=query):
        playlist_id = playlist["id"]["playlistId"]
        try:
            videos = _get(
                "playlistItems", key, part="snippet,status", maxResults=5, playlistId=playlist_id
            )
        except HTTPError as error:
            if error.code != 404:
                raise
            continue
        for video in videos:
            # Las listas pueden traer videos privados o borrados
            if video["status"]["privacyStatus"] in ("public", "unlisted"):
                video_id = video["snippet"]["resourceId"]["videoId"]
                url = f"https://www.youtube.com/watch?v={video_id}&list={playlist_id}"
                return url, html.unescape(playlist["snippet"]["title"])
    return None


def _open(query: str, find: Callable[[str, str], tuple[str, str] | None]) -> str:
    """Busca con «find» y abre el resultado en el navegador."""
    key = os.getenv("YOUTUBE_API_KEY")
    if not key:
        return "Falta YOUTUBE_API_KEY en el archivo .env."
    try:
        found = find(query, key)
    except HTTPError as error:
        print(f"[youtube] HTTP {error.code}: {error.read().decode(errors='replace')}")
        return "YouTube rechazó la búsqueda. Revisa la clave o el límite diario."
    except (OSError, ValueError) as error:
        print(f"[youtube] {error}")
        return "No pude conectarme con YouTube."
    if found is None:
        return f"No encontré «{query}» en YouTube."
    url, title = found
    webbrowser.open(url)
    return f"Abrí «{title}» en YouTube."


def play_youtube(query: str) -> str:
    """Pone una canción o un álbum en YouTube. Solo música; lo demás va con search_youtube.

    query: título y artista; si es un álbum, incluye «álbum».
    Conserva «video oficial» o «en vivo» si el usuario lo pide.
    """
    if not query.strip():
        return "Dime qué quieres escuchar."
    if ALBUM.search(query):
        return _open(query.strip(), _playlist)
    return _open(_song_query(query.strip()), _first_video)


def play_artist(artist: str) -> str:
    """Pone un mix a partir de un artista o banda, cuando no piden canción ni álbum."""
    if not artist.strip():
        return "Dime de qué artista quieres escuchar música."
    find = _playlist if ALBUM.search(artist) else _artist_mix
    return _open(artist.strip(), find)
