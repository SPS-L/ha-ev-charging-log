"""Converting sensor readings to the units used by the log."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from math import isfinite
import re
from typing import Any

from homeassistant.core import State
from homeassistant.util.unit_conversion import EnergyConverter, PowerConverter

from .const import (
    CONF_CAR_POWER,
    CONF_COUNTER,
    CONF_GRID,
    CONF_GRID_PRICE_SENSOR,
    CONF_INTENSITY,
    CONF_PV,
    CONF_SOLAR_PRICE_SENSOR,
    unit_key,
)

_PRICE = {
    "€/kWh": 1,
    "EUR/kWh": 1,
    "cent/kWh": 0.01,
    "ct/kWh": 0.01,
    "c/kWh": 0.01,
    "€/MWh": 0.001,
    "EUR/MWh": 0.001,
}
_INTENSITY = re.compile(r"(k?g)\s*(?:CO2\s*-?(?:eq?)?)?\s*/\s*([kM]Wh)", re.IGNORECASE)


def _power(unit: str) -> float | None:
    valid = unit in PowerConverter.VALID_UNITS
    return PowerConverter.convert(1, unit, "W") if valid else None


def _energy(unit: str) -> float | None:
    valid = unit in EnergyConverter.VALID_UNITS
    return EnergyConverter.convert(1, unit, "kWh") if valid else None


def _intensity(unit: str) -> float | None:
    match = _INTENSITY.fullmatch(unit.replace("₂", "2"))
    if not match:
        return None
    mass, energy = match[1].lower(), match[2].lower()
    return (1000 if mass == "kg" else 1) / (1000 if energy == "mwh" else 1)


# Per field: the unit of the log, the units offered in the settings, and the
# function that returns what one unit is worth in the unit of the log.
_POWER_FIELD = ("W", ["W", "kW", "MW"], _power)
_PRICE_FIELD = ("€/kWh", ["€/kWh", "cent/kWh", "€/MWh"], _PRICE.get)
FIELDS: dict[str, tuple[str, list[str], Callable[[str], float | None]]] = {
    CONF_CAR_POWER: _POWER_FIELD,
    CONF_COUNTER: ("kWh", ["Wh", "kWh", "MWh"], _energy),
    CONF_PV: _POWER_FIELD,
    CONF_GRID: _POWER_FIELD,
    CONF_INTENSITY: ("g/kWh", ["g/kWh", "kg/kWh", "kg/MWh"], _intensity),
    CONF_GRID_PRICE_SENSOR: _PRICE_FIELD,
    CONF_SOLAR_PRICE_SENSOR: _PRICE_FIELD,
}


def factor(field: str, unit: str | None) -> float | None:
    """Return what one unit is worth in the unit of the log, if it is known."""
    return FIELDS[field][2](unit) if unit else None


def measures_something_else(field: str, unit: str | None) -> bool:
    """Return whether a unit is known, but belongs to another kind of sensor."""
    return factor(field, unit) is None and any(factor(f, unit) for f in FIELDS)


def unit_in_use(options: Mapping[str, Any], field: str, state: State | None) -> str | None:
    """Return the unit chosen in the settings, or else the reported one."""
    reported = state.attributes.get("unit_of_measurement") if state else None
    return options.get(unit_key(field)) or reported


def number(state: State | None) -> float | None:
    """Return the state as a finite number, without conversion."""
    try:
        value = float(state.state) if state else None
    except ValueError:
        return None
    return value if value is not None and isfinite(value) else None


def _text(value: float) -> str:
    return f"{round(value, 5):.12g}"


def describe(options: Mapping[str, Any], field: str, state: State | None) -> str:
    """Return the present reading and how it is understood, for the settings."""
    value = number(state)
    if value is None:
        return "not available now"
    unit = unit_in_use(options, field, state)
    if not unit:
        return f"{_text(value)} without a unit"
    text, scale, base = f"{_text(value)} {unit}", factor(field, unit), FIELDS[field][0]
    if scale is None:
        return f"{text}, which is not a known unit"
    if scale != 1:
        text += f", read as {_text(value * scale)} {base}"
    if field == CONF_GRID and value:
        text += " (taking from the grid)" if value > 0 else " (giving to the grid)"
    return text
