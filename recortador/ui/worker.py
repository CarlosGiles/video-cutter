"""Ejecuta una exportación fuera del hilo de la interfaz."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, Signal

from ..core.cutter import Cancelled, Exporter
from ..core.media import MediaInfo, VideoError
from ..core.planner import PlanError


class ExportWorker(QObject):
    progressed = Signal(float, str)
    succeeded = Signal(list)
    failed = Signal(str, str)
    cancelled = Signal()

    def __init__(self, media: MediaInfo, folder: Path, job: Callable[[Exporter], list[Path]]):
        super().__init__()
        self._job = job
        self._exporter = Exporter(media, folder, self.progressed.emit)
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def cancel(self) -> None:
        self._exporter.cancel()

    def wait(self, seconds: float) -> None:
        self._thread.join(seconds)

    def _run(self) -> None:
        try:
            files = self._job(self._exporter)
        except Cancelled:
            self.cancelled.emit()
        except VideoError as error:
            self.failed.emit(str(error), error.detail)
        except PlanError as error:
            self.failed.emit(str(error), "")
        except Exception as error:  # la interfaz nunca debe quedarse esperando
            self.failed.emit("Ocurrió un error inesperado.", repr(error))
        else:
            self.succeeded.emit(files)
