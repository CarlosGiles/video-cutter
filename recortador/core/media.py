"""Localización de FFmpeg y lectura de los datos de un video."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

# Evita que cada proceso de FFmpeg abra una ventana de consola en Windows.
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

VIDEO_EXTENSIONS = (
    ".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi", ".wmv", ".flv", ".ts", ".mts", ".mpg", ".mpeg",
)


class VideoError(Exception):
    """Fallo con un mensaje apto para mostrar al usuario; ``detail`` guarda lo técnico."""

    def __init__(self, message: str, detail: str = ""):
        super().__init__(message)
        self.detail = detail


@dataclass(frozen=True)
class MediaInfo:
    path: Path
    duration: float
    size: int
    width: int
    height: int
    video_codec: str
    has_audio: bool
    start_time: float = 0.0
    video_index: int = 0  # pista de video real, no una carátula incrustada


def find_tool(name: str) -> str:
    """Busca ``ffmpeg``/``ffprobe`` en RECORTADOR_FFMPEG, junto a la app o en el PATH."""
    exe = name + (".exe" if sys.platform == "win32" else "")
    folders = [os.environ.get("RECORTADOR_FFMPEG"), Path(__file__).parents[2] / "ffmpeg"]
    for folder in filter(None, folders):
        candidate = Path(folder) / exe
        if candidate.is_file():
            return str(candidate)
    found = shutil.which(name)
    if not found:
        raise VideoError(
            "No se encontró FFmpeg. Instálalo y vuelve a abrir la aplicación.", f"Falta {exe}"
        )
    return found


def probe(path: str | Path) -> MediaInfo:
    """Lee duración, tamaño y formato. Lanza ``VideoError`` si no es un video utilizable."""
    path = Path(path).resolve()
    if not path.is_file():
        raise VideoError("El archivo ya no existe o no se puede abrir.", str(path))
    result = subprocess.run(
        [find_tool("ffprobe"), "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        stdin=subprocess.DEVNULL, creationflags=NO_WINDOW,
    )
    try:
        data = json.loads(result.stdout or "{}")
    except ValueError:
        data = {}
    streams = data.get("streams", [])
    video = next(
        (s for s in streams if s.get("codec_type") == "video"
         and not s.get("disposition", {}).get("attached_pic")),
        None,
    )
    if result.returncode or video is None:
        raise VideoError("Este archivo no contiene un video que se pueda abrir.", result.stderr.strip())
    fmt = data.get("format", {})
    try:
        duration = float(fmt.get("duration") or video.get("duration") or 0)
    except ValueError:
        duration = 0.0
    if duration <= 0:
        raise VideoError("No se pudo leer la duración de este video. Puede estar dañado.")
    return MediaInfo(
        path=path,
        duration=duration,
        size=path.stat().st_size,
        width=int(video.get("width") or 0),
        height=int(video.get("height") or 0),
        video_codec=video.get("codec_name", ""),
        has_audio=any(s.get("codec_type") == "audio" for s in streams),
        start_time=float(fmt.get("start_time") or 0),
        video_index=int(video.get("index") or 0),
    )
