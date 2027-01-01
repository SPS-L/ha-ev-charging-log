"""Data model of the charging log."""

from __future__ import annotations

from dataclasses import dataclass, field, fields
from datetime import date, datetime
from typing import Any, Literal

START_UNCERTAIN = "start_uncertain"
END_UNCERTAIN = "end_uncertain"
LARGE_GAP = "large_gap"
COUNTER_RESET = "counter_reset"
MISSING_EXTERNAL = "missing_external"
LOW_USAGE = "low_usage"

_SETS = ("flags", "dismissed", "estimated")
_TIMES = ("start", "end")


@dataclass
class Record:
    """One charge, at home or elsewhere. Unknown values are None."""

    id: str
    kind: Literal["home", "external"]
    start: datetime
    end: datetime | None = None
    energy_kwh: float | None = None
    solar_kwh: float | None = None
    grid_kwh: float | None = None
    co2_g: float | None = None
    # Grid intensity in g/kWh of an external charge.
    co2_intensity: float | None = None
    charging_hours: float = 0
    gap_kwh: float = 0
    km: int | None = None
    start_pct: float | None = None
    end_pct: float | None = None
    # Typed by the owner; takes precedence over any calculated cost.
    cost_eur: float | None = None
    # Accumulated from a price sensor while charging.
    sensor_cost_eur: float | None = None
    # Averages shown by the car for a trip, used as a health cross-check.
    trip_kwh_per_100km: float | None = None
    trip_km: float | None = None
    trip_pct_used: float | None = None
    notes: str = ""
    flags: set[str] = field(default_factory=set)
    dismissed: set[str] = field(default_factory=set)
    # Names of the fields that hold an estimate.
    estimated: set[str] = field(default_factory=set)
    # First value of every field the owner has edited.
    original: dict[str, Any] = field(default_factory=dict)

    @property
    def pct_gained(self) -> float | None:
        """Battery percentage points added, if both readings are known."""
        if self.start_pct is None or self.end_pct is None:
            return None
        return self.end_pct - self.start_pct

    def to_json(self) -> dict[str, Any]:
        """Return a JSON-compatible dict."""
        data = {f.name: getattr(self, f.name) for f in fields(self)}
        for name in _SETS:
            data[name] = sorted(data[name])
        for name in _TIMES:
            data[name] = data[name].isoformat() if data[name] else None
        data["original"] = dict(self.original)
        return data

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Record:
        """Rebuild a record from to_json() output, ignoring unknown keys."""
        known = {f.name for f in fields(cls)}
        values = {k: v for k, v in data.items() if k in known}
        for name in _SETS:
            values[name] = set(values.get(name, ()))
        for name in _TIMES:
            if values.get(name):
                values[name] = datetime.fromisoformat(values[name])
        values["original"] = dict(values.get("original", {}))
        return cls(**values)


@dataclass
class Price:
    """Electricity prices from a given date onward, in EUR/kWh."""

    valid_from: date
    grid_eur: float
    solar_eur: float

    def to_json(self) -> dict[str, Any]:
        """Return a JSON-compatible dict."""
        return {
            "valid_from": self.valid_from.isoformat(),
            "grid_eur": self.grid_eur,
            "solar_eur": self.solar_eur,
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Price:
        """Rebuild a price from to_json() output."""
        return cls(
            date.fromisoformat(data["valid_from"]),
            float(data["grid_eur"]),
            float(data["solar_eur"]),
        )
