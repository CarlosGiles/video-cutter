import math

import pytest

from recortador.core.planner import (
    FILE_OVERHEAD, MAX_PARTS, MIN_LENGTH, PACKET_OVERHEAD, SIZE_MARGIN, Packet, PlanError, Segment,
    plan_by_size, plan_custom_parts, plan_equal_parts, plan_from_start, plan_range,
)


def assert_covers(parts, duration):
    assert parts[0].start == 0
    assert parts[-1].end == duration
    assert all(a.end == b.start for a, b in zip(parts, parts[1:]))
    assert all(p.length >= MIN_LENGTH - 1e-9 for p in parts)


def test_range():
    assert plan_range(10, 20, 60) == Segment(10, 20)
    assert plan_range(0, 60, 60) == Segment(0, 60)
    assert plan_range(5, 5 + MIN_LENGTH, 60).length == pytest.approx(MIN_LENGTH)


def test_range_clamps_rounded_end():
    assert plan_range(10, 60.04, 60) == Segment(10, 60)


@pytest.mark.parametrize("start, end", [
    (-1, 10), (60, 61), (70, 80), (10, 60.2), (20, 10), (10, 10), (10, 10.05), (59.95, 60),
])
def test_range_rejects(start, end):
    with pytest.raises(PlanError) as error:
        plan_range(start, end, 60)
    assert str(error.value)


def test_from_start():
    assert plan_from_start(30, 60) == Segment(0, 30)
    assert plan_from_start(60, 60) == Segment(0, 60)
    assert plan_from_start(60.04, 60) == Segment(0, 60)


@pytest.mark.parametrize("length", [0, -5, 0.05, 60.2, 1000])
def test_from_start_rejects(length):
    with pytest.raises(PlanError):
        plan_from_start(length, 60)


@pytest.mark.parametrize("length, duration, count", [
    (10, 60, 6), (25, 60, 3), (1, 12, 12), (4, 12.021, 3), (7.3, 100, 14), (30, 60.5, 3), (0.1 * 11, 11, 10),
])
def test_equal_parts(length, duration, count):
    parts = plan_equal_parts(length, duration)
    assert len(parts) == count
    assert_covers(parts, duration)
    assert all(p.length == pytest.approx(length) for p in parts[:-1])


def test_equal_parts_tiny_remainder_joins_last():
    parts = plan_equal_parts(10, 30.05)
    assert_covers(parts, 30.05)
    assert [round(p.length, 2) for p in parts] == [10, 10, 10.05]


@pytest.mark.parametrize("length, duration", [(0, 60), (-1, 60), (0.5, 60), (60, 60), (59.97, 60), (90, 60)])
def test_equal_parts_rejects(length, duration):
    with pytest.raises(PlanError):
        plan_equal_parts(length, duration)


def test_equal_parts_limit():
    assert len(plan_equal_parts(1, MAX_PARTS)) == MAX_PARTS
    with pytest.raises(PlanError, match=str(MAX_PARTS + 1)):
        plan_equal_parts(1, MAX_PARTS + 1)


def test_custom_parts_add_remainder():
    parts = plan_custom_parts([10, 20], 60)
    assert_covers(parts, 60)
    assert parts == [Segment(0, 10), Segment(10, 30), Segment(30, 60)]


@pytest.mark.parametrize("lengths, duration", [([10, 50], 60), ([10, 49.95], 60), ([10, 50.04], 60)])
def test_custom_parts_adjust_to_end(lengths, duration):
    parts = plan_custom_parts(lengths, duration)
    assert len(parts) == 2
    assert_covers(parts, duration)


@pytest.mark.parametrize("lengths", [[], [0], [10, -1], [10, 0.5], [30, 31], [60.2]])
def test_custom_parts_rejects(lengths):
    with pytest.raises(PlanError):
        plan_custom_parts(lengths, 60)


def test_custom_parts_limit():
    with pytest.raises(PlanError):
        plan_custom_parts([1] * (MAX_PARTS + 1), 10_000)


def test_custom_parts_limit_counts_remainder():
    """El tope se aplica a los archivos que se crean, incluido el del tiempo sobrante."""
    with pytest.raises(PlanError):
        plan_custom_parts([1] * MAX_PARTS, 10_000)


def packets(sizes, seconds=2.0):
    """Un bloque por elemento: un fotograma clave, uno normal y audio, que suman ``size``."""
    for i, size in enumerate(sizes):
        t = i * seconds
        yield Packet(t, size // 2, True)
        yield Packet(t + 0.1, size - size // 2 - 100, False)
        yield Packet(t + 0.1, 100, False)


def test_by_size_respects_budget_and_keyframes():
    sizes = [300_000, 500_000, 200_000, 900_000, 100_000, 100_000, 100_000]
    limit = 1_100_000
    parts = plan_by_size(packets(sizes), limit, 14)
    assert_covers(parts, 14)
    for part in parts:
        assert part.start % 2 == 0
        inside = [s for i, s in enumerate(sizes) if part.start <= i * 2 < part.end]
        assert sum(s + 3 * PACKET_OVERHEAD for s in inside) + FILE_OVERHEAD <= limit
    assert [p.start for p in parts] == [0, 6, 10]


def test_by_size_exact_fit():
    block = 100_000 + 3 * PACKET_OVERHEAD
    limit = math.ceil((2 * block + FILE_OVERHEAD) / SIZE_MARGIN)
    assert len(plan_by_size(packets([100_000] * 4), limit, 8)) == 2
    assert len(plan_by_size(packets([100_000] * 4), limit - 10, 8)) == 4


def test_by_size_everything_fits():
    assert plan_by_size(packets([1000] * 3), 10_000_000, 6) == [Segment(0, 6)]


def test_by_size_counts_packets_before_first_keyframe():
    stream = [Packet(0, 400_000, False), *packets([400_000, 400_000])]
    parts = plan_by_size(stream, 900_000, 4)
    assert_covers(parts, 4)
    assert len(parts) == 2


def test_by_size_too_small_suggests_a_size_that_works():
    with pytest.raises(PlanError, match=r"al menos 1,1 MB"):
        plan_by_size(packets([1_000_000, 10_000]), 500_000, 4)
    assert plan_by_size(packets([1_000_000, 10_000]), 1_100_000, 4)


def test_by_size_no_packets():
    with pytest.raises(PlanError):
        plan_by_size([], 1_000_000, 10)


def test_by_size_limit():
    with pytest.raises(PlanError, match=str(MAX_PARTS)):
        plan_by_size(packets([100_000] * (MAX_PARTS + 1)), 200_000, 2 * (MAX_PARTS + 1))
