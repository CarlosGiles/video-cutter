"""Ventana principal."""

from __future__ import annotations

import math
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (
    QAbstractButton, QApplication, QButtonGroup, QCheckBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QMainWindow,
    QMessageBox, QProgressBar, QPushButton, QRadioButton, QSizePolicy, QStackedWidget, QVBoxLayout,
    QWidget,
)

from ..core.cutter import exact_suffix, requires_exact
from ..core.media import VIDEO_EXTENSIONS, MediaInfo, VideoError, probe
from ..core.planner import (
    PlanError, Segment, plan_custom_parts, plan_equal_parts, plan_from_start, plan_range,
)
from ..core.timecode import TimeError, format_size, format_time, parse_time, parse_time_list
from .timeline import Timeline
from .worker import ExportWorker

FROM_START, RANGE, SPLIT = range(3)
EQUAL, CUSTOM, SIZE = range(3)


def _label(text: str = "", name: str = "", wrap: bool = False) -> QLabel:
    label = QLabel(text)
    label.setObjectName(name)
    label.setWordWrap(wrap)
    label.setTextFormat(Qt.TextFormat.PlainText)
    return label


def _button(text: str, action, name: str = "") -> QPushButton:
    button = QPushButton(text)
    button.setObjectName(name)
    button.setAutoDefault(False)
    button.clicked.connect(lambda: action())
    return button


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.media: MediaInfo | None = None
        self.folder = Path.home()
        self.segments: list[Segment] = []
        self.max_bytes = 0
        self.worker: ExportWorker | None = None
        self.saved: list[Path] = []

        self.setWindowTitle("Recortador")
        self.setMinimumSize(900, 620)
        self.resize(1120, 720)
        self.setAcceptDrops(True)

        self.pages = QStackedWidget()
        self.pages.addWidget(self._build_welcome())
        self.pages.addWidget(self._build_editor())
        self.setCentralWidget(self.pages)
        self._build_player()
        self._build_shortcuts()

    # -- Construcción ---------------------------------------------------------

    def _build_welcome(self) -> QWidget:
        page = QWidget(objectName="page")
        layout = QVBoxLayout(page)
        layout.setSpacing(12)
        layout.addStretch()
        layout.addWidget(_label("Arrastra un video aquí", "hero"), alignment=Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(
            _label("Recórtalo o divídelo en partes. El original no se modifica.", "muted"),
            alignment=Qt.AlignmentFlag.AlignHCenter,
        )
        layout.addSpacing(8)
        self.choose_button = _button("Elegir video", self.choose_video, "primary")
        layout.addWidget(self.choose_button, alignment=Qt.AlignmentFlag.AlignHCenter)
        layout.addStretch()
        return page

    def _build_editor(self) -> QWidget:
        page = QWidget(objectName="page")
        layout = QHBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addLayout(self._build_preview(), 1)
        layout.addWidget(self._build_panel())
        return page

    def _build_preview(self) -> QVBoxLayout:
        self.name_label = _label("", "title")
        self.name_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.meta_label = _label("", "muted")
        self.change_button = _button("Cambiar video", self.choose_video)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        titles.addWidget(self.name_label)
        titles.addWidget(self.meta_label)
        header = QHBoxLayout()
        header.setSpacing(16)
        header.addLayout(titles, 1)
        header.addWidget(self.change_button)

        self.video = QVideoWidget(objectName="video")
        self.video.setMinimumSize(320, 200)
        self.no_preview = _label(
            "La vista previa no está disponible.\nPuedes recortar el video igualmente.", "muted"
        )
        self.no_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview = QStackedWidget()
        self.preview.addWidget(self.video)
        self.preview.addWidget(self.no_preview)
        self.timeline = Timeline()
        self.timeline.seek_requested.connect(self.seek)
        self.timeline.range_changed.connect(self._range_dragged)

        self.play_button = _button("Reproducir", self.toggle_play)
        self.play_button.setFixedWidth(110)
        self.play_button.setToolTip("Barra espaciadora")
        self.time_label = _label("0:00")
        self.mute_box = QCheckBox("Silenciar")
        controls = QHBoxLayout()
        controls.setSpacing(12)
        controls.addWidget(self.play_button)
        controls.addWidget(self.time_label)
        controls.addStretch()
        controls.addWidget(self.mute_box)

        layout = QVBoxLayout()
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(10)
        layout.addLayout(header)
        layout.addWidget(self.preview, 1)
        layout.addWidget(self.timeline)
        layout.addLayout(controls)
        return layout

    def _build_panel(self) -> QWidget:
        panel = QWidget(objectName="panel")
        panel.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        panel.setFixedWidth(350)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)

        # Opciones: se bloquean en conjunto durante la exportación.
        self.options = QWidget()
        options = QVBoxLayout(self.options)
        options.setContentsMargins(0, 0, 0, 0)
        options.setSpacing(10)

        self.modes = QButtonGroup(self)
        row = QHBoxLayout()
        row.setSpacing(6)
        for index, text in enumerate(("Desde el inicio", "Rango", "Dividir")):
            button = _button(text, self._mode_changed, "mode")
            button.setCheckable(True)
            self.modes.addButton(button, index)
            row.addWidget(button, 4 if index == 0 else 3)
        self.modes.button(FROM_START).setChecked(True)
        options.addLayout(row)
        options.addSpacing(8)

        self.forms = QStackedWidget()
        self.forms.addWidget(self._build_from_start())
        self.forms.addWidget(self._build_range())
        self.forms.addWidget(self._build_split())
        options.addWidget(self.forms)

        self.message = _label("", "muted", wrap=True)
        self.message.setMinimumHeight(40)
        self.message.setAlignment(Qt.AlignmentFlag.AlignTop)
        options.addWidget(self.message)
        options.addStretch()

        self.exact_box = QCheckBox("Corte exacto (más lento)")
        self.exact_hint = _label("", "muted", wrap=True)
        options.addWidget(self.exact_box)
        options.addWidget(self.exact_hint)
        options.addSpacing(6)

        options.addWidget(_label("Guardar en", "label"))
        self.folder_label = _label("", "muted")
        self.folder_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        folder_row = QHBoxLayout()
        folder_row.addWidget(self.folder_label, 1)
        folder_row.addWidget(_button("Cambiar", self.choose_folder))
        options.addLayout(folder_row)
        layout.addWidget(self.options, 1)

        # Acción: botón, progreso o resultado.
        self.status = _label("", "", wrap=True)
        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        self.progress.setTextVisible(False)
        self.open_button = _button("Abrir carpeta", self.open_folder)
        self.cancel_button = _button("Cancelar", self.cancel_export)
        self.export_button = _button("Recortar video", self.export, "primary")
        for widget in (self.status, self.progress, self.open_button, self.cancel_button, self.export_button):
            layout.addWidget(widget)
        for widget in (self.status, self.progress, self.open_button, self.cancel_button):
            widget.hide()
        return panel

    def _field(self, layout: QVBoxLayout, title: str) -> QLineEdit:
        label = _label(title, "label")
        field = QLineEdit()
        label.setBuddy(field)
        field.setAccessibleName(title)
        field.textChanged.connect(self.refresh)
        field.returnPressed.connect(self.export)
        layout.addWidget(label)
        layout.addWidget(field)
        return field

    @staticmethod
    def _form() -> tuple[QWidget, QVBoxLayout]:
        form = QWidget()
        layout = QVBoxLayout(form)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        return form, layout

    def _build_from_start(self) -> QWidget:
        form, layout = self._form()
        self.length_field = self._field(layout, "Duración (min:s)")
        layout.addStretch()
        return form

    def _build_range(self) -> QWidget:
        form, layout = self._form()
        self.start_field = self._field(layout, "Inicio (min:s)")
        start = _button("Usar la posición actual", lambda: self._use_position(self.start_field))
        start.setToolTip("Tecla I")
        layout.addWidget(start)
        layout.addSpacing(10)
        self.end_field = self._field(layout, "Final (min:s)")
        end = _button("Usar la posición actual", lambda: self._use_position(self.end_field))
        end.setToolTip("Tecla O")
        layout.addWidget(end)
        layout.addStretch()
        return form

    def _build_split(self) -> QWidget:
        form, layout = self._form()
        self.split_types = QButtonGroup(self)
        for index, text in enumerate(("Partes de igual duración", "Partes de distinta duración",
                                      "Tamaño máximo por parte")):
            radio = QRadioButton(text)
            self.split_types.addButton(radio, index)
            layout.addWidget(radio)
        self.split_types.button(EQUAL).setChecked(True)
        self.split_types.idToggled.connect(lambda _, on: on and self._mode_changed())
        layout.addSpacing(8)
        self.split_forms = QStackedWidget()
        for title, name in (("Duración de cada parte (min:s)", "part_field"),
                            ("Duraciones, separadas por comas", "parts_field"),
                            ("Tamaño máximo (MB)", "size_field")):
            inner, inner_layout = self._form()
            setattr(self, name, self._field(inner_layout, title))
            inner_layout.addStretch()
            self.split_forms.addWidget(inner)
        self.parts_field.setPlaceholderText("10:00, 5:30, 20:00")
        layout.addWidget(self.split_forms)
        return form

    def _build_player(self) -> None:
        self.audio = QAudioOutput(self)
        self.player = QMediaPlayer(self)
        self.player.setAudioOutput(self.audio)
        self.player.setVideoOutput(self.video)
        self.player.positionChanged.connect(self._position_changed)
        self.player.playbackStateChanged.connect(self._playback_changed)
        self.player.errorOccurred.connect(lambda *_: self._show_preview(False))
        self.mute_box.toggled.connect(self.audio.setMuted)

    def _build_shortcuts(self) -> None:
        def add(key, action):
            QShortcut(QKeySequence(key), self, activated=action)

        def in_editor(action):
            # Con un campo de texto activo, las teclas escriben en él.
            return lambda: action() if self.media and not self.worker else None

        def space():
            # El atajo tiene prioridad sobre los botones: se respeta el que tenga el foco.
            focused = QApplication.focusWidget()
            if isinstance(focused, QAbstractButton):
                focused.click()
            elif self.media and not self.worker:
                self.toggle_play()

        add(QKeySequence.StandardKey.Open, self.choose_video)
        add("Space", space)
        add("Left", in_editor(lambda: self.seek(self.timeline.position - 5)))
        add("Right", in_editor(lambda: self.seek(self.timeline.position + 5)))
        add("I", in_editor(lambda: self._mark(self.start_field)))
        add("O", in_editor(lambda: self._mark(self.end_field)))

    # -- Abrir video ----------------------------------------------------------

    def choose_video(self) -> None:
        if self.worker:
            return
        patterns = " ".join(f"*{e}" for e in VIDEO_EXTENSIONS)
        folder = str(self.media.path.parent if self.media else Path.home())
        path, _ = QFileDialog.getOpenFileName(
            self, "Elegir video", folder, f"Videos ({patterns});;Todos los archivos (*)"
        )
        if path:
            self.open_video(path)

    def open_video(self, path: str | Path) -> None:
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            media = probe(path)
        except VideoError as error:
            QApplication.restoreOverrideCursor()
            self._show_error(str(error), error.detail)
            return
        QApplication.restoreOverrideCursor()

        self.media = media
        self.folder = media.path.parent
        self._clear_result()
        self.setWindowTitle(f"{media.path.name} – Recortador")
        self.meta_label.setText(
            f"{format_time(media.duration)}  ·  {format_size(media.size)}  ·  {media.width} × {media.height}"
        )
        self.timeline.set_duration(media.duration)
        self._fill_defaults(media)
        self.pages.setCurrentIndex(1)
        self._update_elided()
        self._show_preview(self.player.isAvailable())
        self.player.setSource(QUrl.fromLocalFile(str(media.path)))
        self.player.pause()  # muestra el primer fotograma
        self._position_changed(0)
        self._mode_changed()
        self.play_button.setFocus()

    def _fill_defaults(self, media: MediaInfo) -> None:
        half = max(1, int(media.duration / 2))
        self.length_field.setText(format_time(min(60, half)))
        self.start_field.setText("0:00")
        self.end_field.setText(self._exact_text(media.duration))
        self.part_field.setText(format_time(min(600, half)))
        self.parts_field.clear()
        options = (5, 10, 25, 50, 100, 250, 500, 1000, 2000, 4000, 8000)
        self.size_field.setText(str(next((o for o in options if media.size / (o * 1e6) <= 10), 16000)))

    @staticmethod
    def _exact_text(seconds: float) -> str:
        return format_time(seconds, decimals=True)

    # -- Reproducción ---------------------------------------------------------

    def _show_preview(self, available: bool) -> None:
        self.preview.setCurrentIndex(0 if available else 1)
        self.play_button.setEnabled(available)

    def toggle_play(self) -> None:
        if not self.play_button.isEnabled():
            return
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def seek(self, seconds: float) -> None:
        if self.media:
            seconds = min(max(0.0, seconds), self.media.duration)
            self.player.setPosition(round(seconds * 1000))
            self._position_changed(round(seconds * 1000))

    def _position_changed(self, ms: int) -> None:
        if self.media:
            self.timeline.set_position(ms / 1000)
            self.time_label.setText(f"{format_time(ms / 1000)} / {format_time(self.media.duration)}")

    def _playback_changed(self, state) -> None:
        playing = state == QMediaPlayer.PlaybackState.PlayingState
        self.play_button.setText("Pausar" if playing else "Reproducir")

    # -- Opciones y validación ------------------------------------------------

    @property
    def mode(self) -> int:
        return self.modes.checkedId()

    @property
    def split_type(self) -> int:
        return self.split_types.checkedId()

    def _mode_changed(self) -> None:
        self.forms.setCurrentIndex(self.mode)
        self.split_forms.setCurrentIndex(self.split_type)
        for stack in (self.split_forms, self.forms):
            # QStackedWidget reserva el alto de su página mayor; aquí se ajusta a la visible.
            page = stack.currentWidget()
            page.layout().invalidate()
            stack.setFixedHeight(page.sizeHint().height())
        self.refresh()

    def _active_fields(self) -> list[QLineEdit]:
        if self.mode == FROM_START:
            return [self.length_field]
        if self.mode == RANGE:
            return [self.start_field, self.end_field]
        return [(self.part_field, self.parts_field, self.size_field)[self.split_type]]

    def refresh(self) -> None:
        """Valida los campos visibles y actualiza resumen, línea de tiempo y botón."""
        if not self.media or self.worker:
            return
        self._clear_result()
        self.segments, self.max_bytes = [], 0
        fields = self._active_fields()
        empty = not all(f.text().strip() for f in fields)
        action, error = "Recortar video" if self.mode != SPLIT else "Dividir video", ""
        try:
            summary, action = self._plan()
        except (TimeError, PlanError) as problem:
            summary, error = str(problem), str(problem)
            if self.mode == SPLIT:
                self.timeline.show_cuts([])
        for field in fields:
            self._set_property(field, "invalid", bool(error) and not empty)
        self.message.setText(summary)
        self._set_name(self.message, "error" if error and not empty else "muted")
        self.export_button.setText(action)
        self.export_button.setEnabled(not error)
        self._update_exact_option()

    def _update_exact_option(self) -> None:
        by_size = self.mode == SPLIT and self.split_type == SIZE
        forced = requires_exact(self.media, self.segments)
        self.exact_box.setVisible(not by_size and not forced)
        self.exact_hint.setVisible(not by_size)
        if forced:
            kind = self.media.path.suffix[1:].upper()
            text = f"Los videos {kind} se recodifican para cortar en el punto indicado. Tardará más."
            if exact_suffix(self.media) != self.media.path.suffix.lower():
                text += " Se guardará como MP4."
        else:
            text = "Sin esta opción, el corte es casi inmediato, pero el final puede variar unas décimas."
        self.exact_hint.setText(text)

    def _plan(self) -> tuple[str, str]:
        duration = self.media.duration
        if self.mode == SPLIT:
            return self._plan_split(duration)
        if self.mode == FROM_START:
            segment = plan_from_start(parse_time(self.length_field.text()), duration)
            handles = ("end",)
            summary = f"Se guardará de 0:00 a {self._exact_text(segment.end)}."
        else:
            start, end = parse_time(self.start_field.text()), parse_time(self.end_field.text())
            segment = plan_range(start, end, duration)
            handles = ("start", "end")
            summary = f"El recorte durará {self._exact_text(segment.length)}."
        self.segments = [segment]
        self.timeline.show_range(segment.start, segment.end, handles)
        return summary, "Recortar video"

    def _plan_split(self, duration: float) -> tuple[str, str]:
        if self.split_type == SIZE:
            text = self.size_field.text().strip().replace(",", ".")
            try:
                megabytes = float(text)
            except ValueError:
                raise PlanError("Escribe el tamaño en megabytes, por ejemplo 500.") from None
            if not math.isfinite(megabytes) or megabytes < 1:
                raise PlanError("El tamaño debe ser de al menos 1 MB.")
            max_bytes = int(megabytes * 1e6)
            if max_bytes >= self.media.size:
                raise PlanError(f"El video ya pesa menos ({format_size(self.media.size)}).")
            self.max_bytes = max_bytes
            self.timeline.show_cuts([])
            count = math.ceil(self.media.size / (max_bytes * 0.99))
            return f"Saldrán unas {count} partes. Ninguna superará ese tamaño.", "Dividir video"
        if self.split_type == EQUAL:
            segments = plan_equal_parts(parse_time(self.part_field.text()), duration)
        else:
            segments = plan_custom_parts(parse_time_list(self.parts_field.text()), duration)
        self.segments = segments
        self.timeline.show_cuts([s.start for s in segments[1:]])
        if len(segments) == 1:
            return "Con esa duración sale una sola parte.", "Guardar 1 parte"
        last = format_time(segments[-1].length)
        return (f"Saldrán {len(segments)} partes. La última durará {last}.",
                f"Dividir en {len(segments)} partes")

    def _range_dragged(self, start: float, end: float) -> None:
        if self.mode == FROM_START:
            self.length_field.setText(self._exact_text(end))
        elif self.mode == RANGE:
            # Solo cambia el campo del tirador movido, para no redondear el otro.
            for field, value in ((self.start_field, start), (self.end_field, end)):
                if field.text() != self._exact_text(value):
                    field.setText(self._exact_text(value))

    def _use_position(self, field: QLineEdit) -> None:
        field.setText(self._exact_text(self.timeline.position))

    def _mark(self, field: QLineEdit) -> None:
        if self.mode == RANGE:
            self._use_position(field)

    def choose_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Guardar en", str(self.folder))
        if folder:
            self.folder = Path(folder)
            self._update_elided()

    # -- Exportación ----------------------------------------------------------

    def export(self) -> None:
        if self.worker or not self.media or not self.export_button.isEnabled():
            return
        self.player.pause()
        exact, segments, max_bytes = self.exact_box.isChecked(), list(self.segments), self.max_bytes
        if max_bytes:
            job = lambda exporter: exporter.split_by_size(max_bytes)
        elif self.mode == SPLIT:
            job = lambda exporter: exporter.split(segments, exact)
        else:
            job = lambda exporter: exporter.cut(segments[0], exact)
        self._clear_result()
        self.worker = ExportWorker(self.media, self.folder, job)
        self.worker.progressed.connect(self._export_progress)
        self.worker.succeeded.connect(self._export_done)
        self.worker.failed.connect(self._export_failed)
        self.worker.cancelled.connect(self._export_cancelled)
        self._set_busy(True)
        self._export_progress(0.0, "Preparando…")
        self.worker.start()

    def cancel_export(self) -> None:
        if self.worker:
            self.cancel_button.setEnabled(False)
            self.status.setText("Cancelando…")
            self.worker.cancel()

    def _set_busy(self, busy: bool) -> None:
        self.options.setEnabled(not busy)
        self.timeline.setEnabled(not busy)
        self.change_button.setEnabled(not busy)
        self.play_button.setEnabled(not busy and self.preview.currentIndex() == 0)
        self.cancel_button.setEnabled(True)
        self.export_button.setVisible(not busy)
        for widget in (self.status, self.progress, self.cancel_button):
            widget.setVisible(busy)
        if busy:
            self.cancel_button.setFocus()

    def _export_progress(self, fraction: float, text: str) -> None:
        if self.worker and self.cancel_button.isEnabled():
            self.progress.setValue(round(fraction * 1000))
            self.status.setText(f"{text} {fraction:.0%}" if fraction else text)

    def _finish(self) -> None:
        self.worker = None
        self._set_busy(False)

    def _export_done(self, files: list[Path]) -> None:
        self._finish()
        self.saved = files
        size = format_size(sum(f.stat().st_size for f in files if f.exists()))
        self.status.setText(
            f"Listo. Se guardó {files[0].name} ({size})." if len(files) == 1
            else f"Listo. Se guardaron {len(files)} partes ({size} en total)."
        )
        self.status.show()
        self.open_button.show()
        self.open_button.setFocus()
        QApplication.alert(self)

    def _export_failed(self, message: str, detail: str) -> None:
        self._finish()
        self._show_error(message, detail)

    def _export_cancelled(self) -> None:
        self._finish()
        self.status.setText("Cancelado. No se guardó ningún archivo.")
        self.status.show()

    def _clear_result(self) -> None:
        self.saved = []
        self.status.hide()
        self.open_button.hide()

    def open_folder(self) -> None:
        if self.saved and self.saved[0].exists() and sys.platform == "win32":
            subprocess.Popen(f'explorer /select,"{self.saved[0]}"')
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.folder)))

    # -- Utilidades y eventos -------------------------------------------------

    def _show_error(self, message: str, detail: str = "") -> None:
        box = QMessageBox(QMessageBox.Icon.Warning, "Recortador", message, parent=self)
        if detail:
            box.setDetailedText(detail)
        box.exec()

    @staticmethod
    def _set_property(widget: QWidget, name: str, value) -> None:
        if widget.property(name) != value:
            widget.setProperty(name, value)
            widget.style().unpolish(widget)
            widget.style().polish(widget)

    @staticmethod
    def _set_name(widget: QWidget, name: str) -> None:
        if widget.objectName() != name:
            widget.setObjectName(name)
            widget.style().unpolish(widget)
            widget.style().polish(widget)

    def _update_elided(self) -> None:
        """Acorta nombres largos con «…» y deja el texto completo en el tooltip."""
        if not self.media:
            return
        for label, text in ((self.name_label, self.media.path.name), (self.folder_label, str(self.folder))):
            width = max(40, label.width())
            label.setText(label.fontMetrics().elidedText(text, Qt.TextElideMode.ElideMiddle, width))
            label.setToolTip(text)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._update_elided()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._update_elided()

    @staticmethod
    def _dropped_file(event) -> str:
        urls = event.mimeData().urls()
        return urls[0].toLocalFile() if len(urls) == 1 else ""

    def dragEnterEvent(self, event) -> None:
        if not self.worker and self._dropped_file(event):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        self.open_video(self._dropped_file(event))

    def closeEvent(self, event) -> None:
        if self.worker:
            box = QMessageBox(QMessageBox.Icon.Question, "Recortador",
                              "Hay una exportación en curso. ¿Quieres cancelarla y salir?", parent=self)
            leave = box.addButton("Cancelar y salir", QMessageBox.ButtonRole.DestructiveRole)
            stay = box.addButton("Seguir exportando", QMessageBox.ButtonRole.RejectRole)
            box.setDefaultButton(stay)
            box.exec()
            if box.clickedButton() is not leave:
                event.ignore()
                return
            if self.worker:  # pudo terminar mientras se mostraba la pregunta
                self.worker.cancel()
                self.worker.wait(10)
        self.player.stop()
        event.accept()
