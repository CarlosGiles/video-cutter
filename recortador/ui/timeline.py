"""Línea de tiempo: posición, tramo elegido con tiradores y marcas de división."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from . import theme

MARGIN = 12
HANDLE = 10


class Timeline(QWidget):
    seek_requested = Signal(float)
    range_changed = Signal(float, float)  # solo por acción del usuario

    def __init__(self):
        super().__init__()
        self.duration = 1.0
        self.position = 0.0
        self.start = 0.0
        self.end = 1.0
        self.handles: tuple[str, ...] = ()
        self.cuts: list[float] = []
        self._drag = ""
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAccessibleName("Línea de tiempo")

    def sizeHint(self) -> QSize:
        return QSize(400, 44)

    def set_duration(self, duration: float) -> None:
        self.duration = max(duration, 0.001)
        self.position = 0.0
        self.update()

    def set_position(self, seconds: float) -> None:
        self.position = min(max(seconds, 0.0), self.duration)
        self.update()

    def show_range(self, start: float, end: float, handles: tuple[str, ...]) -> None:
        self.start, self.end, self.handles, self.cuts = start, end, handles, []
        self.update()

    def show_cuts(self, cuts: list[float]) -> None:
        self.start, self.end, self.handles, self.cuts = 0.0, self.duration, (), cuts
        self.update()

    def _x(self, seconds: float) -> float:
        return MARGIN + seconds / self.duration * (self.width() - 2 * MARGIN)

    def _seconds(self, x: float) -> float:
        ratio = (x - MARGIN) / max(1, self.width() - 2 * MARGIN)
        return min(max(ratio, 0.0), 1.0) * self.duration

    def _snap(self, seconds: float) -> float:
        """Redondea a segundos (o décimas en videos cortos), conservando el final exacto."""
        if seconds >= self.duration:
            return self.duration
        return float(round(seconds)) if self.duration > 600 else round(seconds, 1)

    def _handle_at(self, x: float) -> str:
        near = [(abs(self._x(getattr(self, h)) - x), h) for h in self.handles]
        near = [item for item in near if item[0] <= HANDLE + 2]
        if not near:
            return ""
        if len(near) == 2 and near[0][0] == near[1][0]:
            return "end" if x >= self._x(self.end) else "start"
        return min(near)[1]

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        self._drag = self._handle_at(event.position().x()) or "seek"
        if self._drag == "seek":
            self.seek_requested.emit(self._seconds(event.position().x()))

    def mouseMoveEvent(self, event) -> None:
        x = event.position().x()
        if not self._drag:
            over = bool(self._handle_at(x))
            self.setCursor(Qt.CursorShape.SizeHorCursor if over else Qt.CursorShape.PointingHandCursor)
            return
        seconds = self._seconds(x)
        if self._drag != "seek":
            gap = min(1.0 if self.duration > 600 else 0.1, self.duration)
            if self._drag == "start":
                self.start = seconds = max(0.0, min(self._snap(seconds), self.end - gap))
            else:
                self.end = seconds = min(self.duration, max(self._snap(seconds), self.start + gap))
            self.range_changed.emit(self.start, self.end)
            self.update()
        self.seek_requested.emit(seconds)

    def mouseReleaseEvent(self, event) -> None:
        self._drag = ""

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        middle = self.height() / 2
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.BORDER))
        painter.drawRoundedRect(QRectF(MARGIN, middle - 4, self.width() - 2 * MARGIN, 8), 3, 3)
        accent = QColor(theme.ACCENT if self.isEnabled() else "#92928c")
        painter.setBrush(accent)
        left, right = self._x(self.start), self._x(self.end)
        painter.drawRoundedRect(QRectF(left, middle - 4, max(2.0, right - left), 8), 3, 3)

        painter.setPen(QPen(QColor(theme.BACKGROUND), 3))
        for cut in self.cuts:
            painter.drawLine(QPointF(self._x(cut), middle - 6), QPointF(self._x(cut), middle + 6))

        x = self._x(self.position)
        painter.setPen(QPen(QColor(theme.TEXT), 2))
        painter.drawLine(QPointF(x, middle - 17), QPointF(x, middle + 17))

        painter.setPen(QPen(accent, 2))
        painter.setBrush(QColor(theme.SURFACE))
        for name in self.handles:
            x = self._x(getattr(self, name))
            painter.drawRoundedRect(QRectF(x - HANDLE / 2, middle - 11, HANDLE, 22), 3, 3)
