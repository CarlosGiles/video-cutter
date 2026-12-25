from pathlib import Path
import shutil
import threading

import pytest

from recortador.core.cutter import Cancelled, Exporter
from recortador.core.media import VideoError, probe
from recortador.core.planner import PlanError, Segment, plan_custom_parts, plan_equal_parts, plan_from_start

from conftest import DURATION, FPS, frame_index, gray_frames, stream_info

TOLERANCE = 0.1
# Límite conocido del modo rápido: con b-frames, FFmpeg copia unos fotogramas de más al final.
FAST_TOLERANCE = 0.2
MODES = pytest.mark.parametrize("exact", [False, True], ids=["rapido", "exacto"])


def assert_starts_at(output, second, reference):
    index = frame_index(gray_frames(output, 1)[0], reference)
    assert index / FPS == pytest.approx(second, abs=1.5 / FPS), (
        f"el video empieza en {index / FPS:.3f} s y se pidió {second} s")


# -- Lectura ------------------------------------------------------------------

def test_probe(videos):
    info = probe(videos["mp4"])
    assert info.duration == pytest.approx(DURATION, abs=TOLERANCE)
    assert (info.width, info.height, info.video_codec) == (320, 180, "h264")
    assert info.has_audio and info.size == videos["mp4"].stat().st_size
    assert not probe(videos["mudo"]).has_audio


@pytest.mark.parametrize("content", [b"", b"esto no es un video" * 50])
def test_probe_not_a_video(tmp_path, content):
    file = tmp_path / "falso.mp4"
    file.write_bytes(content)
    with pytest.raises(VideoError):
        probe(file)


def test_probe_missing_or_folder(tmp_path):
    for path in (tmp_path / "nada.mp4", tmp_path):
        with pytest.raises(VideoError):
            probe(path)


# -- Recorte ------------------------------------------------------------------

@MODES
@pytest.mark.parametrize("name", ["mp4", "mudo", "mkv", "webm"])
def test_cut_from_start(videos, references, tmp_path, name, exact):
    info = probe(videos[name])
    files = Exporter(info, tmp_path).cut(plan_from_start(5, info.duration), exact)
    assert [f.parent for f in files] == [tmp_path] and list(tmp_path.iterdir()) == files
    result = stream_info(files[0])
    assert result["duration"] == pytest.approx(5, abs=TOLERANCE)
    assert len(result["audio_codecs"]) == (0 if name == "mudo" else 1)
    assert_starts_at(files[0], 0, references[name])


@MODES
@pytest.mark.parametrize("name", ["mp4", "mudo", "mkv", "webm"])
def test_cut_range_between_keyframes(videos, references, tmp_path, name, exact):
    """3,5 s no coincide con un fotograma clave (cada 2 s)."""
    file, = Exporter(probe(videos[name]), tmp_path).cut(Segment(3.5, 8.2), exact)
    assert_starts_at(file, 3.5, references[name])
    assert stream_info(file)["duration"] == pytest.approx(4.7, abs=TOLERANCE if exact else FAST_TOLERANCE)


@MODES
def test_cut_range_on_keyframe(videos, references, tmp_path, exact):
    file, = Exporter(probe(videos["mp4"]), tmp_path).cut(Segment(4, 7), exact)
    assert stream_info(file)["duration"] == pytest.approx(3, abs=TOLERANCE)
    assert_starts_at(file, 4, references["mp4"])


@pytest.mark.parametrize("name, exact, suffix, codec", [
    ("mkv", False, ".mkv", "h264"), ("mkv", True, ".mkv", "h264"),
    ("webm", False, ".webm", "vp8"), ("webm", True, ".mp4", "h264"),
])
def test_output_format(videos, tmp_path, name, exact, suffix, codec):
    file, = Exporter(probe(videos[name]), tmp_path).cut(Segment(0, 2), exact)
    assert file.suffix == suffix
    assert stream_info(file)["video_codec"] == codec


# -- División por tiempo ------------------------------------------------------

@MODES
@pytest.mark.parametrize("plan", [
    lambda d: plan_equal_parts(5, d), lambda d: plan_custom_parts([2.5, 4], d),
], ids=["igual", "personalizada"])
def test_split_by_time(videos, references, tmp_path, plan, exact):
    info = probe(videos["mp4"])
    segments = plan(info.duration)
    files = Exporter(info, tmp_path).split(segments, exact)
    assert [f.name for f in files] == [f"base_parte_{i:02d}.mp4" for i in range(1, len(segments) + 1)]
    for file, segment in zip(files, segments):
        assert_starts_at(file, segment.start, references["mp4"])
        assert stream_info(file)["duration"] == pytest.approx(segment.length, abs=TOLERANCE if exact else FAST_TOLERANCE)


# -- División por tamaño ------------------------------------------------------

@pytest.mark.parametrize("name", ["mp4", "mudo", "mkv", "webm"])
def test_split_by_size(videos, references, tmp_path, name):
    info = probe(videos[name])
    limit = 64_000 + int(info.size * 0.45)
    files = Exporter(info, tmp_path).split_by_size(limit)
    assert len(files) >= 3
    assert all(f.stat().st_size <= limit for f in files)
    # Cada fotograma del original aparece una vez y en su orden.
    decoded = [frame for f in files for frame in gray_frames(f)]
    assert len(decoded) == len(references[name]) == DURATION * FPS
    position = 0
    for file in files:
        assert_starts_at(file, position / FPS, references[name])
        position += stream_info(file)["frames"]


@pytest.mark.parametrize("name", ["desfase", "caratula"])
def test_split_by_size_unusual_tracks(videos, tmp_path, name):
    info = probe(videos[name])
    limit = 64_000 + int(probe(videos["mp4"]).size * 0.45)
    files = Exporter(info, tmp_path).split_by_size(limit)
    assert len(files) >= 3
    assert all(f.stat().st_size <= limit for f in files)
    assert sum(stream_info(f)["frames"] for f in files) == DURATION * FPS


def test_failed_delivery_leaves_no_parts(videos, tmp_path, monkeypatch):
    original = Path.rename

    def rename(self, target):
        if "parte_02" in str(target):
            raise OSError("fallo simulado")
        return original(self, target)

    monkeypatch.setattr(Path, "rename", rename)
    info = probe(videos["mp4"])
    with pytest.raises(VideoError):
        Exporter(info, tmp_path).split(plan_equal_parts(5, info.duration))
    assert not list(tmp_path.iterdir())


def test_split_by_size_single_part(videos, tmp_path):
    files = Exporter(probe(videos["mp4"]), tmp_path).split_by_size(50_000_000)
    assert len(files) == 1
    assert stream_info(files[0])["frames"] == DURATION * FPS


def test_split_by_size_impossible(videos, tmp_path):
    with pytest.raises(PlanError):
        Exporter(probe(videos["mp4"]), tmp_path).split_by_size(70_000)
    assert list(tmp_path.iterdir()) == []


# -- Progreso y cancelación ---------------------------------------------------

@pytest.mark.parametrize("operation", [
    lambda e: e.cut(Segment(1, 9), True),
    lambda e: e.split([Segment(0, 4), Segment(4, 8), Segment(8, 12)], False),
    lambda e: e.split_by_size(400_000),
], ids=["recorte", "partes", "tamano"])
def test_progress(videos, tmp_path, operation):
    seen = []
    operation(Exporter(probe(videos["mp4"]), tmp_path, lambda f, text: seen.append((f, text))))
    values = [f for f, _ in seen]
    assert len(values) >= 2
    assert values == sorted(values)
    assert 0 <= values[0] and values[-1] == 1.0
    assert all(text for _, text in seen)


@pytest.mark.parametrize("operation", [
    lambda e: e.cut(Segment(0, 12), True),
    lambda e: e.split([Segment(0, 4), Segment(4, 8), Segment(8, 12)], True),
    lambda e: e.split_by_size(400_000),
], ids=["recorte", "partes", "tamano"])
@pytest.mark.parametrize("when", [0.0, 0.5])
def test_cancel_leaves_nothing(videos, tmp_path, operation, when):
    def progress(fraction, text):
        if fraction >= when:
            exporter.cancel()
    exporter = Exporter(probe(videos["mp4"]), tmp_path, progress)
    with pytest.raises(Cancelled):
        operation(exporter)
    assert list(tmp_path.iterdir()) == []


def test_cancel_from_another_thread(videos, tmp_path):
    exporter = Exporter(probe(videos["mp4"]), tmp_path)
    running = threading.Event()
    exporter._progress = lambda fraction, text: running.set()
    outcome = []

    def work():
        try:
            outcome.append(exporter.split([Segment(0, 12)] * 20, True))
        except Cancelled as error:
            outcome.append(error)
    thread = threading.Thread(target=work)
    thread.start()
    assert running.wait(10)
    exporter.cancel()
    thread.join(10)
    assert not thread.is_alive()
    assert isinstance(outcome[0], Cancelled)
    assert list(tmp_path.iterdir()) == []


def test_cancel_before_start(videos, tmp_path):
    exporter = Exporter(probe(videos["mp4"]), tmp_path)
    exporter.cancel()
    with pytest.raises(Cancelled):
        exporter.cut(Segment(0, 5))
    assert list(tmp_path.iterdir()) == []


# -- Archivos -----------------------------------------------------------------

def test_never_overwrites(videos, tmp_path):
    source = shutil.copy(videos["mp4"], tmp_path / "clase.mp4")
    before = source.read_bytes()
    info = probe(source)
    first, = Exporter(info, tmp_path).cut(Segment(0, 3))
    content = first.read_bytes()
    second, = Exporter(info, tmp_path).cut(Segment(0, 6))
    assert (first.name, second.name) == ("clase_recorte.mp4", "clase_recorte (2).mp4")
    assert first.read_bytes() == content and source.read_bytes() == before


def test_parts_never_overwrite_and_keep_one_suffix(videos, tmp_path):
    existing = tmp_path / "base_parte_02.mp4"
    existing.write_bytes(b"importante")
    files = Exporter(probe(videos["mp4"]), tmp_path).split([Segment(0, 4), Segment(4, 8)])
    assert [f.name for f in files] == ["base_parte_01 (2).mp4", "base_parte_02 (2).mp4"]
    assert existing.read_bytes() == b"importante"


@pytest.mark.parametrize("operation", [
    lambda e: e.cut(Segment(1, 4)), lambda e: e.cut(Segment(1, 4), True),
    lambda e: e.split([Segment(0, 2), Segment(2, 4)]), lambda e: e.split_by_size(400_000),
], ids=["rapido", "exacto", "partes", "tamano"])
def test_special_characters_in_paths(videos, tmp_path, operation):
    folder = tmp_path / "Año 100% %03d d'été"
    folder.mkdir()
    source = shutil.copy(videos["mp4"], folder / "1. Lección %d ñandú.MP4")
    output = folder / "salida %05d nueva"
    files = operation(Exporter(probe(source), output))
    assert sorted(output.iterdir()) == sorted(files)
    for file in files:
        assert file.name.startswith("1. Lección %d ñandú_")
        assert probe(file).duration > 0


def test_source_removed(videos, tmp_path):
    source = shutil.copy(videos["mp4"], tmp_path / "temporal.mp4")
    info = probe(source)
    source.unlink()
    with pytest.raises(VideoError) as error:
        Exporter(info, tmp_path).cut(Segment(0, 2))
    assert str(error.value)
    assert list(tmp_path.iterdir()) == []


def test_output_folder_not_writable(videos, tmp_path):
    blocked = tmp_path / "archivo"
    blocked.write_text("x")
    with pytest.raises(VideoError):
        Exporter(probe(videos["mp4"]), blocked).cut(Segment(0, 2))
