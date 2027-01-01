"""Relative battery health from the energy needed per % of charge.

The charger measures at the wall, so the result includes the losses of the
car's onboard charger and is only meaningful relative to the first sessions.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from math import sqrt
from statistics import mean, stdev

from .models import COUNTER_RESET, END_UNCERTAIN, START_UNCERTAIN, Record

MIN_POINTS = 40
WINDOW = 10
MAX_OVERHEAD_KW = 0.6
MIN_SPREAD = 1.5
MIN_PER_GROUP = 3


@dataclass
class HealthPoint:
    """Health over the ten sessions ending at one of them."""

    when: datetime
    km: int | None
    percent: float
    band: float


@dataclass
class Health:
    """Battery health relative to the first ten qualifying sessions."""

    qualifying: int
    needed: int = WINDOW
    overhead_kw: float | None = None
    corrected: bool = False
    percent: float | None = None
    # Uncertainty, plus or minus, in percentage points.
    band: float | None = None
    points: list[HealthPoint] = field(default_factory=list)
    # Usable capacity from the car's own trip figures, in kWh.
    trip_capacities: list[tuple[datetime, float]] = field(default_factory=list)


def _qualifies(r: Record) -> bool:
    return (
        r.kind == "home"
        and bool(r.energy_kwh)
        and (r.pct_gained or 0) >= MIN_POINTS
        and not r.flags & {START_UNCERTAIN, END_UNCERTAIN, COUNTER_RESET}
    )


def _enough_spread(sessions: list[Record]) -> bool:
    """Tell if charging speeds differ enough to separate the overhead."""
    hours = [r.charging_hours / r.pct_gained for r in sessions]
    low, high = min(hours), max(hours)
    if low <= 0 or high / low < MIN_SPREAD:
        return False
    slow = sum(h > sqrt(low * high) for h in hours)
    return min(slow, len(hours) - slow) >= MIN_PER_GROUP


def _solve(matrix: list[list[float]], values: list[float]) -> list[float] | None:
    """Solve a small linear system, or return None if it is singular."""
    rows = [[*row, v] for row, v in zip(matrix, values, strict=True)]
    n = len(rows)
    for i in range(n):
        pivot = max(range(i, n), key=lambda k: abs(rows[k][i]))
        if abs(rows[pivot][i]) < 1e-9:
            return None
        rows[i], rows[pivot] = rows[pivot], rows[i]
        for k in range(n):
            if k != i:
                factor = rows[k][i] / rows[i][i]
                rows[k] = [x - factor * y for x, y in zip(rows[k], rows[i], strict=True)]
    return [rows[i][n] / rows[i][i] for i in range(n)]


def _fit_overhead(sessions: list[Record]) -> float | None:
    """Fit the car's steady power draw while charging, in kW.

    Least squares on kWh = (a0 + a1 k) x gained + P0 x hours, with k the
    position in the log from 0 to 1. The a1 term takes up ageing, which would
    otherwise be mistaken for overhead when charging habits change over time.
    """
    if not _enough_spread(sessions):
        return None
    last = len(sessions) - 1
    rows = [
        (r.pct_gained, r.pct_gained * i / last, r.charging_hours)
        for i, r in enumerate(sessions)
    ]
    matrix = [[sum(row[i] * row[j] for row in rows) for j in range(3)] for i in range(3)]
    values = [
        sum(row[i] * r.energy_kwh for row, r in zip(rows, sessions, strict=True))
        for i in range(3)
    ]
    solution = _solve(matrix, values)
    return None if solution is None else min(MAX_OVERHEAD_KW, max(0.0, solution[2]))


def health(records: list[Record]) -> Health:
    """Work out battery health from the whole log."""
    ordered = sorted(records, key=lambda r: r.start)
    sessions = [r for r in ordered if _qualifies(r)]
    result = Health(len(sessions))
    result.trip_capacities = [
        (r.start, r.trip_kwh_per_100km * r.trip_km / r.trip_pct_used)
        for r in ordered
        if r.trip_kwh_per_100km and r.trip_km and r.trip_pct_used
    ]
    if len(sessions) < WINDOW:
        return result

    result.overhead_kw = _fit_overhead(sessions)
    result.corrected = result.overhead_kw is not None
    overhead = result.overhead_kw or 0.0
    per_pct = [
        (r.energy_kwh - overhead * r.charging_hours) / r.pct_gained for r in sessions
    ]

    def relative_error(values: list[float]) -> float:
        return stdev(values) / sqrt(len(values)) / mean(values)

    first = per_pct[:WINDOW]
    for end in range(WINDOW, len(sessions) + 1):
        latest = per_pct[end - WINDOW : end]
        percent = 100 * mean(latest) / mean(first)
        band = 2 * percent * sqrt(relative_error(first) ** 2 + relative_error(latest) ** 2)
        session = sessions[end - 1]
        result.points.append(HealthPoint(session.start, session.km, percent, band))
    result.percent = result.points[-1].percent
    result.band = result.points[-1].band
    return result
