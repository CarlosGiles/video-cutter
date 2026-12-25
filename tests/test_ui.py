"""Flujos de la ventana principal, sin pantalla real."""

import os
import shutil

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QEventLoop, QPoint, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from recortador.core.media import probe
from recortador.ui.window import CUSTOM, EQUAL, FROM_START, RANGE, SIZE, SPLIT, MainWindow


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def open_window(app, videos, tmp_path):
    windows = []

    def factory(name="mp4"):
        source = tmp_path / f"clase{videos[name].suffix}"
        shutil.copy(videos[name], source)
        window = MainWindow()
        window.audio.setMuted(True)
        window.show()
        window.open_video(source)
        windows.append(window)
        return window

    yield factory
    for window in windows:
        if window.worker:
            window.worker.cancel()
            window.worker.wait(10)
            window.worker = None
        window.close()


def set_mode(window, mode, split_type=EQUAL):
    window.modes.button(mode).click()
    window.split_types.button(split_type).setChecked(True)


def finish(window):
    # Bucle de eventos real: QTest.qWait retiene el GIL y frena el hilo de exportación.
    loop = QEventLoop()
    poll = QTimer()
    poll.timeout.connect(lambda: window.worker or loop.quit())
    poll.start(20)
    QTimer.singleShot(30_000, loop, loop.quit)
    loop.exec()
    poll.stop()
    assert window.worker is None


def test_from_start(open_window):
    window = open_window()
    window.length_field.setText("0:04")
    QTest.mouseClick(window.export_button, Qt.MouseButton.LeftButton)
    finish(window)
    assert [f.name for f in window.saved] == ["clase_recorte.mp4"]
    assert probe(window.saved[0]).duration == pytest.approx(4, abs=0.2)
    assert window.open_button.isVisible() and window.export_button.isVisible()


def test_range(open_window):
    window = open_window()
    set_mode(window, RANGE)
    window.start_field.setText("0:03")
    window.end_field.setText("0:08")
    assert window.message.text() == "El recorte durará 0:05."
    window.export()
    finish(window)
    assert probe(window.saved[0]).duration == pytest.approx(5, abs=0.2)


@pytest.mark.parametrize("split_type, field, text, count", [
    (EQUAL, "part_field", "0:05", 3), (CUSTOM, "parts_field", "0:02, 0:03", 3),
])
def test_split_by_time(open_window, split_type, field, text, count):
    window = open_window()
    set_mode(window, SPLIT, split_type)
    getattr(window, field).setText(text)
    assert window.export_button.text() == f"Dividir en {count} partes"
    assert len(window.timeline.cuts) == count - 1
    window.export()
    finish(window)
    assert len(window.saved) == count


def test_size_form(open_window):
    window = open_window()
    set_mode(window, SPLIT, SIZE)
    assert not window.exact_box.isVisible()
    window.size_field.setText("abc")
    assert not window.export_button.isEnabled()
    window.size_field.setText("99999")
    assert "ya pesa menos" in window.message.text()


@pytest.mark.parametrize("start, end", [("0:08", "0:03"), ("0:00", "9:00"), ("x", "0:03"), ("", "0:03")])
def test_invalid_range_blocks_export(open_window, start, end):
    window = open_window()
    set_mode(window, RANGE)
    window.start_field.setText(start)
    window.end_field.setText(end)
    assert not window.export_button.isEnabled()
    window.export()
    assert window.worker is None


def test_drag_handle_updates_field(open_window):
    window = open_window()
    set_mode(window, RANGE)
    line = window.timeline
    y = line.height() // 2
    QTest.mousePress(line, Qt.MouseButton.LeftButton, pos=QPoint(round(line._x(0)), y))
    QTest.mouseMove(line, QPoint(round(line._x(5)), y))
    QTest.mouseRelease(line, Qt.MouseButton.LeftButton, pos=QPoint(round(line._x(5)), y))
    assert window.segments[0].start == pytest.approx(5, abs=0.15)
    assert window.start_field.text() == window._exact_text(window.segments[0].start)


def test_cancel(open_window, tmp_path):
    window = open_window()
    window.exact_box.setChecked(True)
    window.length_field.setText("0:12")
    window.export()
    window.cancel_export()
    finish(window)
    assert "Cancelado" in window.status.text()
    assert [p.name for p in tmp_path.iterdir()] == ["clase.mp4"]


def test_reencode_notice(open_window):
    window = open_window("webm")
    set_mode(window, RANGE)
    window.start_field.setText("0:03")
    assert "MP4" in window.exact_hint.text() and not window.exact_box.isVisible()
    window.start_field.setText("0:00")
    assert window.exact_box.isVisible()


def test_space_respects_focused_button(open_window):
    window = open_window()
    window.activateWindow()
    window.mute_box.setFocus()
    before = window.mute_box.isChecked()
    QTest.keyClick(window.mute_box, Qt.Key.Key_Space)
    assert window.mute_box.isChecked() != before
