"""Videos sintéticos pequeños, creados una sola vez por sesión, y utilidades de lectura."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from recortador.core.media import NO_WINDOW, find_tool

FPS = 30
DURATION = 12
GOP = 60  # un fotograma clave cada 2 s
W, H = 320, 180

H264 = ["-c:v", "libx264", "-preset", "veryfast", "-bf", "2", "-g", str(GOP),
        "-keyint_min", str(GOP), "-sc_threshold", "0", "-pix_fmt", "yuv420p"]
VP8 = ["-c:v", "libvpx", "-deadline", "realtime", "-cpu-used", "8", "-b:v", "800k", "-g", str(GOP),
       "-keyint_min", str(GOP)]
AAC = ["-c:a", "aac", "-b:a", "64k"]


def run(tool: str, *args) -> bytes:
    result = subprocess.run([find_tool(tool), "-v", "error", *map(str, args)], capture_output=True,
                            stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
    assert result.returncode == 0, result.stderr.decode("utf-8", "replace")
    return result.stdout


def make_video(path: Path, *codecs: str, audio: bool = True) -> Path:
    args = ["-y", "-f", "lavfi", "-i", f"testsrc2=size={W}x{H}:rate={FPS}:duration={DURATION}"]
    if audio:
        args += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={DURATION}"]
    run("ffmpeg", *args, *codecs, path)
    return path


def stream_info(path: Path) -> dict:
    """Datos del archivo y número real de fotogramas de video decodificables."""
    data = json.loads(run("ffprobe", "-count_frames", "-show_streams", "-show_format", "-of", "json", path))
    video = next(s for s in data["streams"] if s["codec_type"] == "video")
    return {
        "duration": float(data["format"]["duration"]),
        "frames": int(video["nb_read_frames"]),
        "video_codec": video["codec_name"],
        "audio_codecs": [s["codec_name"] for s in data["streams"] if s["codec_type"] == "audio"],
    }


def gray_frames(path: Path, limit: int | None = None) -> list[bytes]:
    """Fotogramas tal como los vería un reproductor, en gris y tamaño reducido."""
    args = ["-i", path, "-map", "0:v:0", "-fps_mode", "passthrough"]
    if limit:
        args += ["-frames:v", limit]
    raw = run("ffmpeg", *args, "-vf", "scale=160:90,format=gray", "-f", "rawvideo", "-")
    size = 160 * 90
    return [raw[i:i + size] for i in range(0, len(raw), size)]


def frame_index(frame: bytes, reference: list[bytes]) -> int:
    """Índice del fotograma de referencia más parecido."""
    return min(range(len(reference)),
               key=lambda i: sum(abs(a - b) for a, b in zip(frame[::7], reference[i][::7])))


@pytest.fixture(scope="session")
def videos(tmp_path_factory) -> dict[str, Path]:
    folder = tmp_path_factory.mktemp("videos")
    mp4 = make_video(folder / "base.mp4", *H264, *AAC)
    mkv = folder / "base.mkv"
    run("ffmpeg", "-i", mp4, "-c", "copy", mkv)
    # Video 150 ms después del audio, y carátula como primera pista de video.
    offset, cover, art = folder / "desfase.mkv", folder / "caratula.mp4", folder / "arte.png"
    run("ffmpeg", "-itsoffset", "0.15", "-i", mp4, "-i", mp4, "-map", "0:v", "-map", "1:a", "-c", "copy", offset)
    run("ffmpeg", "-i", mp4, "-frames:v", "1", art)
    run("ffmpeg", "-i", art, "-i", mp4, "-map", "0:v", "-map", "1:v", "-map", "1:a", "-c", "copy",
        "-disposition:v:0", "attached_pic", cover)
    return {
        "desfase": offset,
        "caratula": cover,
        "mp4": mp4,
        "mkv": mkv,
        "webm": make_video(folder / "base.webm", *VP8, "-c:a", "libopus", "-b:a", "64k"),
        "mudo": make_video(folder / "mudo.mp4", *H264, audio=False),
    }


@pytest.fixture(scope="session")
def references(videos) -> dict[str, list[bytes]]:
    return {name: gray_frames(path) for name, path in videos.items()}
