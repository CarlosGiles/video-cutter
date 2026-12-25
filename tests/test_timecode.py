import pytest

from recortador.core.timecode import TimeError, format_size, format_time, parse_time, parse_time_list


@pytest.mark.parametrize("text, expected", [
    ("0", 0), ("90", 90), ("12.5", 12.5), ("12,5", 12.5), ("1:30", 90), ("01:05", 65), ("1:5", 65),
    ("90:00", 5400), ("1:02:03", 3723), ("1:02:03,25", 3723.25), ("  2:00 \n", 120), ("0:00.001", 0.001),
    ("0:59.999", 59.999),
])
def test_parse_valid(text, expected):
    assert parse_time(text) == pytest.approx(expected, abs=1e-9)


@pytest.mark.parametrize("text", [
    "", "   ", "abc", "1m", "-5", "-1:30", "1:-30", "+5", "1:75", "1:60", "1:60:00", "1:75:00", "1:2:3:4",
    ":", "1:", ":30", "1::30", "1.5:30", ".5", "5.", "1.2.3", "1e3", "nan", "inf", "1 30", "1_000",
    "١٢", "1:٣٠", "٣:30", "１２", "²", "1:²",
])
def test_parse_invalid(text):
    with pytest.raises(TimeError) as error:
        parse_time(text)
    assert str(error.value)


@pytest.mark.parametrize("text, expected", [
    ("10:00, 5:00", [600, 300]),
    ("10:00 5:00", [600, 300]),
    ("10:00\n5:00\r\n1:00", [600, 300, 60]),
    ("10:00; 5:00;1:00", [600, 300, 60]),
    ("  10 ,  20  ,\n 30 ", [10, 20, 30]),
    ("10:00,5:00", [600, 300]),
    ("10,5", [10, 5]),
    ("1:10.5 0:20", [70.5, 20]),
    ("10, 20,", [10, 20]),
])
def test_parse_list(text, expected):
    assert parse_time_list(text) == pytest.approx(expected)


@pytest.mark.parametrize("text", ["", "  \n ", ",", " , ; ", "10, abc", "10, -5", "1:00, 1:75"])
def test_parse_list_invalid(text):
    with pytest.raises(TimeError):
        parse_time_list(text)


@pytest.mark.parametrize("seconds, decimals, expected", [
    (0, False, "0:00"), (59.99, False, "0:59"), (60, False, "1:00"), (3599.9, False, "59:59"),
    (3600, False, "1:00:00"), (3723.25, False, "1:02:03"), (-3, False, "0:00"), (-3, True, "0:00"),
    (3723.25, True, "1:02:03.25"), (59.9996, True, "1:00"), (100, True, "1:40"), (0.001, True, "0:00.001"),
])
def test_format(seconds, decimals, expected):
    assert format_time(seconds, decimals) == expected


@pytest.mark.parametrize("seconds", [0, 0.001, 0.1, 0.25, 9.999, 59.999, 60, 600, 3599.999, 3600, 3661.05, 86399.5])
def test_round_trip(seconds):
    assert parse_time(format_time(seconds, decimals=True)) == pytest.approx(seconds, abs=1e-9)


@pytest.mark.parametrize("size, expected", [
    (0, "0 KB"), (-1, "0 KB"), (1500, "2 KB"), (25_000_000, "25,0 MB"), (1_500_000_000, "1,50 GB"),
])
def test_format_size(size, expected):
    assert format_size(size) == expected
