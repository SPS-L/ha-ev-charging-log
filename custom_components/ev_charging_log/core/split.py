"""Sharing the metered charging energy between solar and grid."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

# Below this the car is connected but not charging.
CHARGING_THRESHOLD_W = 100
# Shorter times without power readings are ignored.
GAP_TOLERANCE = timedelta(minutes=1)


def grid_power(policy: str, car_w: float, grid_w: float, pv_w: float) -> float:
    """Return how much of the car's power comes from the grid.

    grid_w is positive for import. Negative PV readings are inverter standby
    noise and count as zero.
    """
    imported = max(0.0, grid_w)
    solar = max(0.0, pv_w)
    if policy == "house_first":
        return min(car_w, imported)
    if policy == "car_first":
        return car_w - min(car_w, solar)
    if policy == "proportional":
        supply = imported + solar
        return car_w * imported / supply if supply else car_w
    raise ValueError(f"Unknown split policy {policy}")


class SplitAccumulator:
    """Accumulates one session.

    Power readings only set the shares. The energy comes from the charger's
    counter, so solar and grid always add up to the metered energy.
    """

    def __init__(
        self,
        policy: str,
        solar_co2: float,
        state: dict[str, Any] | None = None,
        since: datetime | None = None,
    ) -> None:
        """Start empty or continue from to_json() output.

        A continued session keeps the settings it was started with. since is
        the time of the last counter value, if it was before the first reading.
        """
        state = state or {}
        self.policy: str = state.get("policy", policy)
        self.solar_co2: float = state.get("solar_co2", solar_co2)
        self.solar_kwh: float = state.get("solar_kwh", 0.0)
        self.grid_kwh: float = state.get("grid_kwh", 0.0)
        self.charging_hours: float = state.get("charging_hours", 0.0)
        self.gap_kwh: float = state.get("gap_kwh", 0.0)
        self._co2_g: float = state.get("co2_g", 0.0)
        self._cost: float = state.get("cost", 0.0)
        # Grid energy metered before any CO2 intensity was known.
        self._unrated_kwh: float = state.get("unrated_kwh", 0.0)
        # Averages of the latest stretch, reused when readings are missing.
        self._share: float = state.get("share", 1.0)
        self._intensity: float | None = state.get("intensity")
        self._grid_price: float | None = state.get("grid_price")
        self._solar_price: float | None = state.get("solar_price")
        # Time of the last counter value.
        self._since: datetime | None = since
        if state.get("since"):
            self._since = datetime.fromisoformat(state["since"])
        self._when: datetime | None = None
        self._car_w: float | None = None
        self._grid_w: float | None = None
        self._pv_w: float = 0.0
        self._clear()

    def _clear(self) -> None:
        self._car_wh = 0.0
        self._grid_wh = 0.0
        self._co2_weight = 0.0
        self._covered = timedelta()

    @property
    def co2_g(self) -> float | None:
        """Emissions so far, or None while no intensity has been seen."""
        return None if self._unrated_kwh else self._co2_g

    @property
    def sensor_cost_eur(self) -> float | None:
        """Cost from the price sensor, or None without one."""
        return None if self._grid_price is None else self._cost

    def _integrate(self, when: datetime) -> None:
        """Add the stretch since the last reading, holding its values."""
        known = self._car_w is not None and self._grid_w is not None
        if self._when is not None and known:
            stretch = max(timedelta(), when - self._when)
            self._covered += stretch
            hours = stretch.total_seconds() / 3600
            if self._car_w > CHARGING_THRESHOLD_W:
                self.charging_hours += hours
            grid_wh = hours * grid_power(
                self.policy, self._car_w, self._grid_w, self._pv_w
            )
            self._car_wh += hours * self._car_w
            self._grid_wh += grid_wh
            self._co2_weight += grid_wh * (self._intensity or 0.0)
        self._when = when

    def power(
        self,
        when: datetime,
        car_w: float | None,
        grid_w: float | None,
        pv_w: float | None,
        intensity: float | None,
        grid_price: float | None = None,
        solar_price: float | None = None,
    ) -> None:
        """Take new readings. Missing ones are None."""
        self._integrate(when)
        self._since = self._since or when
        self._car_w = None if car_w is None else max(0.0, car_w)
        self._grid_w = grid_w
        self._pv_w = pv_w or 0.0
        if intensity is not None:
            if self._intensity is None:
                # Rate the stretch already integrated with the first value seen.
                self._co2_weight = self._grid_wh * intensity
            self._intensity = intensity
            self._co2_g += self._unrated_kwh * intensity
            self._unrated_kwh = 0.0
        # The first price seen also applies to the energy before it.
        if grid_price is not None:
            if self._grid_price is None:
                self._cost += self.grid_kwh * grid_price
            self._grid_price = grid_price
        if solar_price is not None:
            if self._solar_price is None:
                self._cost += self.solar_kwh * solar_price
            self._solar_price = solar_price

    def energy(self, when: datetime, delta_kwh: float) -> None:
        """Share out energy the counter has added since the last call."""
        if delta_kwh <= 0:
            return
        self._integrate(when)
        intensity = self._intensity
        last_share = self._share
        gap = delta_kwh
        if self._car_wh > 0:
            # The counter and the power readings differ a little, so energy is
            # missing from the readings only if time is missing as well.
            since = self._since or when
            complete = when - since - self._covered <= GAP_TOLERANCE
            gap = 0.0 if complete else max(0.0, delta_kwh - self._car_wh / 1000)
            self._share = self._grid_wh / self._car_wh
            if self._grid_wh > 0 and intensity is not None:
                intensity = self._co2_weight / self._grid_wh
        self.gap_kwh += gap
        grid = (delta_kwh - gap) * self._share + gap * last_share
        solar = delta_kwh - grid
        self.grid_kwh += grid
        self.solar_kwh += solar
        self._co2_g += solar * self.solar_co2
        if intensity is None:
            self._unrated_kwh += grid
        else:
            self._co2_g += grid * intensity
        self._cost += grid * (self._grid_price or 0.0)
        self._cost += solar * (self._solar_price or 0.0)
        self._since = when
        self._clear()

    def to_json(self) -> dict[str, Any]:
        """Return what is needed to continue after a restart."""
        return {
            "policy": self.policy,
            "solar_co2": self.solar_co2,
            "solar_kwh": self.solar_kwh,
            "grid_kwh": self.grid_kwh,
            "charging_hours": self.charging_hours,
            "gap_kwh": self.gap_kwh,
            "co2_g": self._co2_g,
            "cost": self._cost,
            "unrated_kwh": self._unrated_kwh,
            "share": self._share,
            "intensity": self._intensity,
            "grid_price": self._grid_price,
            "solar_price": self._solar_price,
            "since": self._since.isoformat() if self._since else None,
        }
