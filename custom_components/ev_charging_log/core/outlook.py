"""What the page needs to show the present: battery level, power and grid."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from statistics import mean

from .models import Record

# Share of the metered energy taken to reach the battery until the log has
# enough charges with both % values to tell.
ASSUMED_EFFICIENCY = 0.9
TYPICAL_SESSIONS = 5
MIN_DAYS = 3


@dataclass
class BatteryLevel:
    """Estimated state of the battery during a charge, in %."""

    # None without the % at the start.
    percent: float | None
    # None if nothing tells the kWh per %.
    added: float | None
    # Whether earlier charges set the kWh per %, not the data sheet.
    learned: bool
    # Whether percent is the end % that was typed, not an estimate.
    typed: bool = False


@dataclass
class GridDays:
    """CO2 intensity of the grid over the last days, in g/kWh."""

    high: float | None = None
    # Average of each local hour of the day, from 0 to 23.
    hours: list[float] | None = None


def battery_level(
    record: Record, kwh_per_pct: float | None, capacity_kwh: float | None
) -> BatteryLevel | None:
    """Estimate the level from the metered energy, if anything allows it."""
    learned = bool(kwh_per_pct)
    if record.end_pct is not None:
        return BatteryLevel(record.end_pct, None, learned, typed=True)
    if not learned:
        if not capacity_kwh:
            return None
        kwh_per_pct = capacity_kwh / 100 / ASSUMED_EFFICIENCY
    added = (record.energy_kwh or 0) / kwh_per_pct
    percent = None if record.start_pct is None else min(100.0, record.start_pct + added)
    return BatteryLevel(percent, added, learned)


def typical_power(records: list[Record]) -> float | None:
    """Return the average charging power of the latest home charges, in kW."""
    charged = [r for r in records if r.kind == "home" and r.energy_kwh and r.charging_hours]
    latest = sorted(charged, key=lambda r: r.start)[-TYPICAL_SESSIONS:]
    if not latest:
        return None
    return sum(r.energy_kwh for r in latest) / sum(r.charging_hours for r in latest)


def grid_days(rows: Iterable[tuple[int, float, float]]) -> GridDays:
    """Summarise hourly values, given as local hour, mean and highest."""
    by_hour: list[list[float]] = [[] for _ in range(24)]
    highest = []
    for hour, average, high in rows:
        by_hour[hour].append(average)
        highest.append(high)
    enough = all(len(values) >= MIN_DAYS for values in by_hour)
    return GridDays(
        max(highest, default=None),
        [mean(values) for values in by_hour] if enough else None,
    )
