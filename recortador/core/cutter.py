"""Exportación con FFmpeg: progreso, cancelación y archivos siempre completos."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Callable, Iterator

from .media import NO_WINDOW, MediaInfo, VideoError, find_tool, probe
from .planner import Packet, Segment, plan_by_size

Progress = Callable[[float, str], None]  # fracción 0..1 y texto de estado

# Contenedores que admiten H.264 + AAC; el resto se exporta a MP4 en modo exacto.
_H264_CONTAINERS = {".mp4", ".mov", ".m4v", ".mkv"}
_MOV_FAMILY = {".mp4", ".mov", ".m4v"}


def requires_exact(media: MediaInfo, segments: list[Segment]) -> bool:
    """Indica si el corte rápido no puede respetar el inicio pedido.

    Al copiar, FFmpeg arranca en el fotograma clave anterior. MP4 y MOV ocultan ese
    sobrante con su lista de edición; los demás contenedores lo mostrarían.
    """
    return media.path.suffix.lower() not in _MOV_FAMILY and any(s.start > 0 for s in segments)


def exact_suffix(media: MediaInfo) -> str:
    """Extensión del resultado cuando se recodifica."""
    suffix = media.path.suffix.lower()
    return suffix if suffix in _H264_CONTAINERS else ".mp4"


class Cancelled(Exception):
    """El usuario canceló la exportación."""


class Exporter:
    """Una exportación. ``cancel()`` puede llamarse desde otro hilo."""

    def __init__(self, media: MediaInfo, output_dir: str | Path, progress: Progress | None = None):
        self.media = media
        self.output_dir = Path(output_dir).resolve()
        self._progress = progress or (lambda fraction, text: None)
        self._cancelled = threading.Event()
        self._process: subprocess.Popen | None = None
        self._lock = threading.Lock()
        self._keyframes: dict[float, int] = {}  # instante del fotograma clave -> su número

    def cancel(self) -> None:
        self._cancelled.set()
        with self._lock:
            if self._process and self._process.poll() is None:
                self._process.kill()

    # -- Operaciones públicas -------------------------------------------------

    def cut(self, segment: Segment, exact: bool = False) -> list[Path]:
        """Exporta un único tramo."""
        return self._export([segment], exact, single=True)

    def split(self, segments: list[Segment], exact: bool = False) -> list[Path]:
        """Exporta varios tramos como partes numeradas."""
        return self._export(segments, exact, single=False)

    def split_by_size(self, max_bytes: int) -> list[Path]:
        """Divide sin recodificar, garantizando que ninguna parte supere ``max_bytes``."""
        self._check_space(self.media.size)
        self._progress(0.0, "Analizando el video…")
        packets = list(self._read_packets())
        limit = max_bytes
        with self._workspace() as name:
            folder = Path(name)
            for _ in range(4):
                segments = plan_by_size(packets, limit, self.media.duration)
                files = self._segment_files(folder, segments)
                biggest = max(f.stat().st_size for f in files)
                if biggest <= max_bytes:
                    return self._deliver(files, single=False)
                # El contenedor ocupó más de lo previsto: se repite con menos margen.
                for file in files:
                    file.unlink()
                limit = int(limit * max_bytes / biggest * 0.99)
        raise VideoError("No se pudo respetar el tamaño máximo. Prueba con un tamaño mayor.")

    # -- Exportación ----------------------------------------------------------

    def _export(self, segments: list[Segment], exact: bool, single: bool) -> list[Path]:
        total = sum(s.length for s in segments)
        self._check_space(self.media.size * total / self.media.duration)
        suffix = self.media.path.suffix.lower()
        exact = exact or requires_exact(self.media, segments)
        if exact:
            suffix = exact_suffix(self.media)
        done = 0.0
        files = []
        with self._workspace() as name:
            folder = Path(name)
            for index, segment in enumerate(segments, 1):
                text = "Exportando…" if single else f"Exportando parte {index} de {len(segments)}…"
                target = folder / f"{index:03d}{suffix}"
                self._run_ffmpeg(
                    ["-ss", f"{segment.start:.6f}", "-i", str(self.media.path),
                     "-t", f"{segment.length:.6f}",
                     *self._codec_args(exact, suffix), *self._container_args(suffix), str(target)],
                    lambda t, d=done, s=segment, x=text: self._progress((d + min(t, s.length)) / total, x),
                )
                self._require_output(target)
                files.append(target)
                done += segment.length
            return self._deliver(files, single)

    def _segment_files(self, folder: Path, segments: list[Segment]) -> list[Path]:
        """Divide en una sola pasada, justo en los fotogramas clave planificados."""
        suffix = self.media.path.suffix.lower()
        args = ["-i", str(self.media.path), *self._codec_args(False, suffix)]
        if len(segments) > 1:
            # Por número de fotograma y no por tiempo: así no influye que las pistas del
            # original empiecen en instantes distintos.
            frames = ",".join(str(self._keyframes[s.start]) for s in segments[1:])
            args += ["-f", "segment", "-segment_frames", frames, "-reset_timestamps", "1",
                     "-segment_start_number", "1"]
            if suffix in _MOV_FAMILY:
                args += ["-segment_format_options", "movflags=+faststart"]
        else:
            args += self._container_args(suffix)
        # Nombre relativo: un "%" en la ruta de salida rompería el patrón de FFmpeg.
        args.append(f"%03d{suffix}" if len(segments) > 1 else f"001{suffix}")
        self._run_ffmpeg(
            args,
            lambda t: self._progress(min(t / self.media.duration, 1.0), "Dividiendo el video…"),
            cwd=folder,
        )
        files = sorted(folder.glob(f"*{suffix}"))
        if not files:
            raise VideoError("FFmpeg no generó ningún archivo.")
        for file in files:
            self._require_output(file)
        return files

    def _codec_args(self, exact: bool, suffix: str) -> list[str]:
        args = ["-map", "0:V:0", "-map", "0:a?"]
        if suffix == self.media.path.suffix.lower():
            args += ["-map", "0:s?", "-c:s", "copy"]
        if exact:
            return args + ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
                           "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k"]
        return args + ["-c:v", "copy", "-c:a", "copy"]

    @staticmethod
    def _container_args(suffix: str) -> list[str]:
        return ["-movflags", "+faststart"] if suffix in _MOV_FAMILY else []

    # -- Procesos -------------------------------------------------------------

    def _start(self, command: list[str], cwd: Path | None, stderr) -> subprocess.Popen:
        with self._lock:
            if self._cancelled.is_set():
                raise Cancelled
            self._process = subprocess.Popen(
                command, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=stderr,
                text=True, encoding="utf-8", errors="replace", creationflags=NO_WINDOW,
            )
            return self._process

    def _lines(self, command: list[str], cwd: Path | None = None) -> Iterator[str]:
        """Ejecuta un comando y entrega su salida; lanza un error si falla o se cancela."""
        # stderr va a un archivo: una tubería sin leer podría llenarse y bloquear FFmpeg.
        with tempfile.TemporaryFile() as errors:
            process = self._start(command, cwd, errors)
            try:
                yield from process.stdout
                code = process.wait()
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()
                process.stdout.close()
            if self._cancelled.is_set():
                raise Cancelled
            if code:
                errors.seek(0)
                detail = errors.read().decode("utf-8", "replace").strip()[-3000:]
                message = "FFmpeg no pudo completar la operación."
                if "No space left" in detail:
                    message = "No queda espacio en el disco."
                raise VideoError(message, detail)

    def _run_ffmpeg(self, args: list[str], on_time: Callable[[float], None], cwd: Path | None = None) -> None:
        command = [find_tool("ffmpeg"), "-hide_banner", "-v", "error", "-nostats",
                   "-progress", "pipe:1", "-y", *args]
        for line in self._lines(command, cwd):
            key, _, value = line.strip().partition("=")
            if key == "out_time_us" and value.lstrip("-").isdigit():
                on_time(max(0, int(value)) / 1e6)

    def _read_packets(self) -> Iterator[Packet]:
        """Tamaño y tiempo de cada paquete de las pistas que se exportan."""
        command = [find_tool("ffprobe"), "-v", "error", "-show_entries",
                   "packet=codec_type,stream_index,pts_time,dts_time,size,flags",
                   "-of", "compact=p=0", str(self.media.path)]
        video_index = str(self.media.video_index)
        frame = 0
        for line in self._lines(command):
            fields = dict(f.split("=", 1) for f in line.strip().split("|") if "=" in f)
            size = fields.get("size", "")
            if not size.isdigit():
                continue
            is_video = fields.get("stream_index") == video_index
            if not is_video and fields.get("codec_type") not in ("audio", "subtitle"):
                continue
            stamp = fields.get("pts_time", "N/A")
            if stamp == "N/A":
                stamp = fields.get("dts_time", "N/A")
            keyframe = is_video and fields.get("flags", "").startswith("K") and stamp != "N/A"
            time = float(stamp) - self.media.start_time if stamp != "N/A" else 0.0
            if keyframe:
                self._keyframes[time] = frame
            frame += is_video
            yield Packet(time, int(size), keyframe)

    # -- Archivos -------------------------------------------------------------

    def _workspace(self):
        """Carpeta temporal junto al destino: mover el resultado final es instantáneo."""
        try:
            self.output_dir.mkdir(parents=True, exist_ok=True)
            return tempfile.TemporaryDirectory(
                prefix=".recortador-", dir=self.output_dir, ignore_cleanup_errors=True
            )
        except OSError as error:
            raise VideoError("No se puede escribir en la carpeta de destino.", str(error)) from error

    def _check_space(self, needed: float) -> None:
        folder = self.output_dir
        while not folder.exists() and folder != folder.parent:
            folder = folder.parent
        try:
            free = shutil.disk_usage(folder).free
        except OSError as error:
            raise VideoError("No se puede acceder a la carpeta de destino.", str(error)) from error
        if free < needed * 1.05:
            raise VideoError("No hay espacio suficiente en el disco de destino.")

    @staticmethod
    def _require_output(path: Path) -> None:
        if not path.is_file() or path.stat().st_size == 0:
            raise VideoError("FFmpeg no generó ningún archivo.")
        probe(path)  # un archivo sin fotogramas no supera esta lectura

    def _deliver(self, files: list[Path], single: bool) -> list[Path]:
        """Mueve los archivos terminados sin sobrescribir nunca los existentes."""
        if self._cancelled.is_set():
            raise Cancelled
        stem = self.media.path.stem
        digits = max(2, len(str(len(files))))
        attempt = 1
        while True:
            extra = "" if attempt == 1 else f" ({attempt})"
            if single:
                names = [f"{stem}_recorte{extra}{files[0].suffix}"]
            else:
                names = [f"{stem}_parte_{i:0{digits}d}{extra}{f.suffix}" for i, f in enumerate(files, 1)]
            targets = [self.output_dir / name for name in names]
            if not any(t.exists() for t in targets):
                break
            attempt += 1
        moved = []
        try:
            for file, target in zip(files, targets):
                file.rename(target)
                moved.append(target)
        except OSError as error:
            for target in moved:  # o se entregan todas las partes o ninguna
                target.unlink(missing_ok=True)
            raise VideoError("No se pudieron guardar los archivos en la carpeta de destino.", str(error)) from error
        self._progress(1.0, "Listo")
        return targets
