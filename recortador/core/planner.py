"""Cálculo de los tramos a exportar. Funciones puras, sin FFmpeg ni interfaz."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, NamedTuple

MIN_LENGTH = 0.1      # tramo mínimo, en segundos
MAX_PARTS = 500       # protege de escribir "1" queriendo decir 1 minuto
END_TOLERANCE = 0.05  # margen de redondeo al comparar con el final del video

# Coste del contenedor: índice por paquete y cabeceras, estimados al alza.
PACKET_OVERHEAD = 24
FILE_OVERHEAD = 64_000
SIZE_MARGIN = 0.995


class PlanError(ValueError):
    """Los valores pedidos no son posibles. El mensaje es apto para la interfaz."""


@dataclass(frozen=True)
class Segment:
    start: float
    end: float

    @property
    def length(self) -> float:
        return self.end - self.start


class Packet(NamedTuple):
    time: float
    size: int
    keyframe: bool  # solo True en fotogramas clave de la pista de video


def plan_range(start: float, end: float, duration: float) -> Segment:
    if start < 0 or start >= duration:
        raise PlanError("El inicio está fuera del video.")
    if end > duration + END_TOLERANCE:
        raise PlanError("El final supera la duración del video.")
    if end <= start:
        raise PlanError("El final debe ser posterior al inicio.")
    segment = Segment(start, min(end, duration))
    if segment.length < MIN_LENGTH - 1e-9:
        raise PlanError("El recorte es demasiado corto.")
    return segment


def plan_from_start(length: float, duration: float) -> Segment:
    if length <= 0:
        raise PlanError("La duración debe ser mayor que cero.")
    if length > duration + END_TOLERANCE:
        raise PlanError("La duración supera la del video.")
    return plan_range(0.0, length, duration)


def plan_equal_parts(part_length: float, duration: float) -> list[Segment]:
    if part_length < 1:
        raise PlanError("Cada parte debe durar al menos 1 segundo.")
    if part_length >= duration - END_TOLERANCE:
        raise PlanError("Cada parte debe durar menos que el video completo.")
    # Un resto inferior a MIN_LENGTH se une a la última parte.
    count = math.ceil((duration - MIN_LENGTH) / part_length)
    if count > MAX_PARTS:
        raise PlanError(f"Saldrían {count} partes. El máximo es {MAX_PARTS}; usa partes más largas.")
    cuts = [i * part_length for i in range(count)] + [duration]
    return [Segment(a, b) for a, b in zip(cuts, cuts[1:])]


def plan_custom_parts(lengths: list[float], duration: float) -> list[Segment]:
    """Partes consecutivas de las duraciones dadas; lo que sobre forma una parte final."""
    if not lengths:
        raise PlanError("Escribe la duración de al menos una parte.")
    if len(lengths) > MAX_PARTS:
        raise PlanError(f"El máximo es {MAX_PARTS} partes.")
    if any(length < 1 for length in lengths):
        raise PlanError("Cada parte debe durar al menos 1 segundo.")
    if sum(lengths) > duration + END_TOLERANCE:
        raise PlanError("La suma de las partes supera la duración del video.")
    cuts = [0.0]
    for length in lengths:
        cuts.append(cuts[-1] + length)
    if duration - cuts[-1] >= MIN_LENGTH:
        cuts.append(duration)
    else:
        cuts[-1] = duration
    if len(cuts) - 1 > MAX_PARTS:
        raise PlanError(f"El máximo es {MAX_PARTS} partes, contando la parte final sobrante.")
    return [Segment(a, b) for a, b in zip(cuts, cuts[1:])]


def plan_by_size(packets: Iterable[Packet], max_bytes: int, duration: float) -> list[Segment]:
    """Agrupa bloques entre fotogramas clave sin pasar de ``max_bytes`` por parte.

    ``packets`` debe venir en el orden del archivo e incluir todas las pistas.
    """
    budget = max_bytes * SIZE_MARGIN - FILE_OVERHEAD
    blocks: list[list[float]] = []  # [inicio, bytes]
    for packet in packets:
        if packet.keyframe or not blocks:
            blocks.append([packet.time if blocks else 0.0, 0])
        blocks[-1][1] += packet.size + PACKET_OVERHEAD
    if not blocks:
        raise PlanError("No se pudo analizar el contenido del video.")
    biggest = max(size for _, size in blocks)
    if biggest > budget:
        needed = math.ceil((biggest + FILE_OVERHEAD) / SIZE_MARGIN / 1e5) / 10
        needed_text = f"{needed:g}".replace(".", ",")
        raise PlanError(
            f"Ese tamaño es demasiado pequeño para este video. Usa al menos {needed_text} MB."
        )
    cuts = [0.0]
    used = 0.0
    for start, size in blocks:
        if used + size > budget:
            cuts.append(start)
            used = 0.0
        used += size
    if len(cuts) > MAX_PARTS:
        raise PlanError(f"Saldrían {len(cuts)} partes. El máximo es {MAX_PARTS}; usa un tamaño mayor.")
    cuts.append(duration)
    return [Segment(a, b) for a, b in zip(cuts, cuts[1:])]
