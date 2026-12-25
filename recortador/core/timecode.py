"""Conversión entre texto escrito por el usuario y segundos."""

from __future__ import annotations

import re

_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")


class TimeError(ValueError):
    """El texto no representa un tiempo válido. El mensaje es apto para la interfaz."""


def parse_time(text: str) -> float:
    """Interpreta ``segundos``, ``mm:ss`` o ``h:mm:ss`` (decimales con punto o coma)."""
    parts = text.strip().split(":")
    if parts == [""]:
        raise TimeError("Escribe un tiempo, por ejemplo 1:30.")
    if (
        len(parts) > 3
        or not all(p.isascii() and p.isdigit() for p in parts[:-1])
        or not (parts[-1].isascii() and _NUMBER.fullmatch(parts[-1]))
    ):
        raise TimeError("Usa el formato minutos:segundos, por ejemplo 1:30.")
    values = [float(p.replace(",", ".")) for p in parts]
    if len(values) > 1 and values[-1] >= 60:
        raise TimeError("Los segundos deben ser menores que 60.")
    if len(values) == 3 and values[1] >= 60:
        raise TimeError("Los minutos deben ser menores que 60 cuando indicas horas.")
    total = 0.0
    for value in values:
        total = total * 60 + value
    return round(total, 3)


def parse_time_list(text: str) -> list[float]:
    """Interpreta varios tiempos separados por comas, espacios, ``;`` o saltos de línea.

    La coma siempre separa: en una lista los decimales van con punto.
    """
    items = [item for item in re.split(r"[,;\s]+", text) if item]
    if not items:
        raise TimeError("Escribe la duración de cada parte, por ejemplo 10:00, 5:00.")
    return [parse_time(item) for item in items]


def format_time(seconds: float, decimals: bool = False) -> str:
    """``m:ss`` o ``h:mm:ss``; con ``decimals`` añade milésimas si no son cero."""
    ms = max(0, round(seconds * 1000)) if decimals else max(0, int(seconds + 1e-6)) * 1000
    whole, ms = divmod(ms, 1000)
    minutes, sec = divmod(whole, 60)
    hours, minutes = divmod(minutes, 60)
    text = f"{hours}:{minutes:02d}:{sec:02d}" if hours else f"{minutes}:{sec:02d}"
    return f"{text}.{ms:03d}".rstrip("0") if ms else text


def format_size(size: float) -> str:
    """Tamaño decimal (1 MB = 1 000 000 bytes)."""
    if size >= 1e9:
        return f"{size / 1e9:.2f} GB".replace(".", ",")
    if size >= 1e6:
        return f"{size / 1e6:.1f} MB".replace(".", ",")
    return f"{max(0, size) / 1e3:.0f} KB"
