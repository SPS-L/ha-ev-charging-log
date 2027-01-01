"""What the page needs to show the present: battery level, power and grid."""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, tzinfo
from statistics import mean

from .models import Record

# Share of the metered energy taken to reach the battery until the log has
# enough charges with both % values to tell.
ASSUMED_EFFICIENCY = 0.9
TYPICAL_SESSIONS = 5
MIN_DAYS = 3
# Long enough to even out a passing cloud.
RECENT = timedelta(minutes=15)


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


@dataclass
class ForecastHour:
    """Average power expected in one hour, in W."""

    start: datetime
    solar_w: float
    # Without the car.
    house_w: float


class RecentPower:
    """Average power of the panels and the house over the last minutes, in W."""

    def __init__(self) -> None:
        """Start without readings."""
        # Time from which the values hold, and the solar and house power.
        self._readings: deque[tuple[datetime, tuple[float, float] | None]] = deque()

    def add(self, when: datetime, values: tuple[float, float] | None) -> None:
        """Take the present solar and house power, or None if they are not known."""
        self._readings.append((when, values))
        self._forget(when)

    def average(self, now: datetime) -> tuple[float, float] | None:
        """Return the solar and house power over the time in which they were known."""
        self._forget(now)
        ends = [when for when, _ in self._readings][1:] + [now]
        known = [
            (values, max(0.0, (end - max(when, now - RECENT)).total_seconds()))
            for (when, values), end in zip(self._readings, ends)
            if values
        ]
        if not (total := sum(seconds for _, seconds in known)):
            return known[-1][0] if known else None
        solar, house = (sum(v[i] * s for v, s in known) / total for i in (0, 1))
        return solar, house

    def _forget(self, now: datetime) -> None:
        # The first reading still holds at the start of the time averaged.
        while len(self._readings) > 1 and self._readings[1][0] <= now - RECENT:
            self._readings.popleft()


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


def _latest_charges(records: list[Record]) -> list[Record]:
    charged = [r for r in records if r.kind == "home" and r.energy_kwh and r.charging_hours]
    return sorted(charged, key=lambda r: r.start)[-TYPICAL_SESSIONS:]


def typical_energy(records: list[Record]) -> float | None:
    """Return the average energy of the latest home charges, in kWh."""
    latest = _latest_charges(records)
    return mean(r.energy_kwh for r in latest) if latest else None


def typical_power(records: list[Record]) -> float | None:
    """Return the average charging power of the latest home charges, in kW."""
    latest = _latest_charges(records)
    if not latest:
        return None
    return sum(r.energy_kwh for r in latest) / sum(r.charging_hours for r in latest)


def _by_hour(rows: Iterable[tuple[int, float]]) -> list[float] | None:
    """Average values by hour of the day, if every hour has enough of them."""
    by_hour: list[list[float]] = [[] for _ in range(24)]
    for hour, value in rows:
        by_hour[hour].append(value)
    enough = all(len(values) >= MIN_DAYS for values in by_hour)
    return [mean(values) for values in by_hour] if enough else None


def house_hours(rows: Iterable[tuple[int, float, float, float]]) -> list[float] | None:
    """Return the usual power of the house without the car, by local hour.

    The rows give the local hour and the power of the car, the grid (import
    positive) and the panels.
    """
    return _by_hour((hour, max(0.0, solar + grid - car)) for hour, car, grid, solar in rows)


def forecast_hours(
    sources: list[dict[str, float]], house: list[float] | None, now: datetime, zone: tzinfo
) -> list[ForecastHour] | None:
    """Combine solar forecasts, in Wh by ISO time, with the usual house power.

    Starts with the present hour and ends with the last full day, tomorrow at
    the latest, that every source covers.
    """
    if not sources or not house:
        return None
    energy: dict[datetime, float] = {}
    days = []
    for source in sources:
        covered = set()
        for text, wh in source.items():
            local = datetime.fromisoformat(text).astimezone(zone)
            covered.add(local.date())
            start = local.replace(minute=0, second=0, microsecond=0).astimezone(UTC)
            energy[start] = energy.get(start, 0) + max(0, wh)
        days.append(covered)
    shared = set.intersection(*days)
    today = now.astimezone(zone).date()
    result = []
    start = now.astimezone(zone).replace(minute=0, second=0, microsecond=0).astimezone(UTC)
    while (local := start.astimezone(zone)).date() in shared and local.date() <= today + timedelta(days=1):
        # Sources may leave out the hours without sun.
        result.append(ForecastHour(start, energy.get(start, 0), house[local.hour]))
        start += timedelta(hours=1)
    return result or None


def grid_days(rows: Iterable[tuple[int, float, float]]) -> GridDays:
    """Summarise hourly values, given as local hour, mean and highest."""
    rows = list(rows)
    return GridDays(
        max((high for _, _, high in rows), default=None),
        _by_hour((hour, average) for hour, average, _ in rows),
    )
