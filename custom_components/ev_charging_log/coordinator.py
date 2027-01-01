"""Connects the sensors, the session tracker and the log."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import date, datetime, timedelta
from functools import partial
import logging
from typing import Any
import uuid

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.statistics import statistics_during_period
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_change,
)
from homeassistant.util import dt as dt_util

from .const import (
    CONF_CAPACITY,
    CONF_CAR_POWER,
    CONF_CONNECTED,
    CONF_COUNTER,
    CONF_GRID,
    CONF_GRID_PRICE_SENSOR,
    CONF_INTENSITY,
    CONF_MAX_POWER,
    CONF_MIN_POWER,
    CONF_POLICY,
    CONF_PV,
    CONF_SOLAR_CO2,
    CONF_SOLAR_PRICE_SENSOR,
    SIGNAL_CHANGED,
    unit_key,
)
from .core.models import Record
from .core.outlook import (
    BatteryLevel,
    ForecastHour,
    GridDays,
    RecentPower,
    battery_level,
    forecast_hours,
    grid_days,
    house_hours,
    typical_energy,
    typical_power,
)
from .core.stats import (
    Analysis,
    Period,
    analyse,
    estimate_external_kwh,
    period,
    price_on,
)
from .core.tracker import SessionTracker, TrackerEvent
from .core.validation import Problem
from .forecast import async_solar_forecasts
from .prices import PriceUpdater
from .prompts import Prompts
from .store import LogStore
from .units import factor, number, unit_in_use

_LOGGER = logging.getLogger(__name__)

type EvConfigEntry = ConfigEntry[Coordinator]

# Order of the arguments of SessionTracker.power().
POWER_INPUTS = (
    CONF_CAR_POWER,
    CONF_GRID,
    CONF_PV,
    CONF_INTENSITY,
    CONF_GRID_PRICE_SENSOR,
    CONF_SOLAR_PRICE_SENSOR,
)
GRID_HISTORY = timedelta(days=30)
# Fields the tracker owns. Everything else in a record is typed by the owner.
MEASURED = (
    "end",
    "energy_kwh",
    "solar_kwh",
    "grid_kwh",
    "co2_g",
    "sensor_cost_eur",
    "charging_hours",
    "gap_kwh",
    "flags",
)


class Coordinator:
    """Runs the log for one config entry."""

    def __init__(self, hass: HomeAssistant, entry: EvConfigEntry) -> None:
        """Prepare; nothing happens before async_start."""
        self.hass = hass
        self.entry = entry
        self.options = entry.options
        self.store = LogStore(hass)
        self.prompts = Prompts(self)
        self._price_updater = PriceUpdater(self)
        self.tracker: SessionTracker
        self._listeners: list[Callable[[], None]] = []
        self._unsubscribe: list[Callable[[], None]] = []
        self._analysis: Analysis | None = None
        self._periods: dict[tuple[str, date], Period] = {}
        self._without_unit: set[str] = set()
        self._recent = RecentPower()
        # Hour in which the history of the grid was read, and the result.
        self._grid_days: tuple[datetime, GridDays] | None = None
        # The same for the usual power of the house.
        self._house: tuple[datetime, list[float] | None] | None = None

    async def async_start(self) -> None:
        """Load the log and follow the sensors."""
        await self.store.async_load()
        self.tracker = SessionTracker(
            self.options[CONF_POLICY],
            self.options[CONF_SOLAR_CO2],
            self.store.tracker_state,
            # Another unit makes the values as different as another counter.
            " ".join(
                filter(
                    None,
                    map(self.options.get, (CONF_COUNTER, unit_key(CONF_COUNTER))),
                )
            ),
        )
        opened = self.tracker.open_record
        if opened and not self.store.find(opened.id):
            self.tracker.forget(opened.id)
        self.store.tracker_source = self.tracker.to_json
        entities = {self.options[CONF_CONNECTED], self.options[CONF_COUNTER]}
        entities.update(e for name in POWER_INPUTS if (e := self.options.get(name)))
        self._unsubscribe.append(
            async_track_state_change_event(self.hass, list(entities), self._changed)
        )
        # "This month" becomes another month without any change of the log.
        self._unsubscribe.append(
            async_track_time_change(
                self.hass, self._midnight, hour=0, minute=0, second=5
            )
        )
        await self.prompts.async_start()
        now = dt_util.utcnow()
        self._read_power(now)
        self._read_connected(now)
        self._read_counter(now)
        self.changed()
        self._price_updater.async_start()

    async def async_stop(self) -> None:
        """Stop listening and asking, then write everything to disk."""
        # A change after the last write would schedule another one, which could
        # replace the log of the next run.
        while self._unsubscribe:
            self._unsubscribe.pop()()
        self._price_updater.async_stop()
        await self.prompts.async_stop()
        await self.store.async_save()

    @property
    def price_problem(self) -> str | None:
        """Why the electricity price could not be updated, if it could not."""
        return self._price_updater.problem

    @property
    def analysis(self) -> Analysis:
        """Intervals and flags of the current log."""
        if self._analysis is None:
            self._analysis = analyse(
                self.store.records,
                self.store.prices,
                self.options.get(CONF_CAPACITY),
                dt_util.get_default_time_zone(),
            )
        return self._analysis

    def period(self, view: str, anchor: date) -> Period:
        """Figures of the month or year that contains a day, or of the whole log."""
        key = (view, anchor)
        if key not in self._periods:
            self._periods[key] = period(
                self.store.records,
                self.store.prices,
                self.analysis,
                view,
                anchor,
                dt_util.get_default_time_zone(),
            )
        return self._periods[key]

    @property
    def current(self) -> Record | None:
        """The session in progress."""
        record = self.tracker.open_record
        return self.store.find(record.id) if record else None

    @property
    def battery(self) -> BatteryLevel | None:
        """Estimated battery level of the session in progress."""
        if not (current := self.current):
            return None
        capacity = self.options.get(CONF_CAPACITY)
        per_pct = self.analysis.kwh_per_pct
        if capacity and self.analysis.provisional:
            per_pct = None
        return battery_level(current, per_pct, capacity)

    @property
    def typical_w(self) -> float | None:
        """Usual charging power."""
        power = typical_power(self.store.records)
        return None if power is None else power * 1000

    @property
    def typical_kwh(self) -> float | None:
        """Average energy of the latest home charges."""
        return typical_energy(self.store.records)

    @property
    def powers(self) -> list[float]:
        """Lowest and highest power of the charger in W, as far as they are known."""
        limits = {self.options.get(name) for name in (CONF_MIN_POWER, CONF_MAX_POWER)}
        return [kw * 1000 for kw in sorted(filter(None, limits))]

    @property
    def recent(self) -> dict[str, float] | None:
        """Average power of the panels and of the house without the car, in W."""
        if (average := self._recent.average(dt_util.utcnow())) is None:
            return None
        solar, house = average
        return {"solar_w": solar, "house_w": max(0.0, house)}

    @property
    def price_sources(self) -> dict[str, dict[str, Any]]:
        """Return the present prices per kWh, or the sensors that give them.

        A solar price counts only together with the grid price from the same
        source, as in the cost of a charge.
        """
        if not self.options.get(CONF_GRID_PRICE_SENSOR):
            price = price_on(self.store.prices, dt_util.now().date())
            return {
                "grid": {"eur": price.grid_eur if price else None},
                "solar": {"eur": price.solar_eur if price else None},
            }

        def sensor(field: str) -> dict[str, Any]:
            return {"entity": self.options[field], "factor": self.scale(field)}

        solar = self.options.get(CONF_SOLAR_PRICE_SENSOR)
        return {
            "grid": sensor(CONF_GRID_PRICE_SENSOR),
            "solar": sensor(CONF_SOLAR_PRICE_SENSOR) if solar else {"eur": 0},
        }

    async def async_grid_days(self) -> GridDays:
        """Return the CO2 intensity of the grid over the last days."""
        hour = dt_util.utcnow().replace(minute=0, second=0, microsecond=0)
        if self._grid_days is None or self._grid_days[0] != hour:
            rows = await self._async_hourly(
                CONF_INTENSITY, hour - GRID_HISTORY, None, {"mean", "max"}
            )
            scale = self.scale(CONF_INTENSITY)
            if scale is None:
                return GridDays()
            self._grid_days = hour, grid_days(
                (
                    dt_util.as_local(dt_util.utc_from_timestamp(r["start"])).hour,
                    r["mean"] * scale,
                    r["max"] * scale,
                )
                for r in rows
                if r["mean"] is not None and r["max"] is not None
            )
        return self._grid_days[1]

    async def _async_house(self) -> list[float] | None:
        """Return the usual power of the house by local hour, without the car."""
        hour = dt_util.utcnow().replace(minute=0, second=0, microsecond=0)
        if self._house is None or self._house[0] != hour:
            sensors = []
            for field in (CONF_CAR_POWER, CONF_GRID, CONF_PV):
                if (scale := self.scale(field)) is None:
                    return None
                rows = await self._async_hourly(field, hour - GRID_HISTORY, None, {"mean"})
                sensors.append(
                    {r["start"]: r["mean"] * scale for r in rows if r["mean"] is not None}
                )
            shared = set.intersection(*map(set, sensors))
            self._house = hour, house_hours(
                (
                    dt_util.as_local(dt_util.utc_from_timestamp(start)).hour,
                    *(values[start] for values in sensors),
                )
                for start in shared
            )
        return self._house[1]

    async def async_forecast(self) -> list[ForecastHour] | None:
        """Return the expected solar and house power until tomorrow night."""
        if not (sources := await async_solar_forecasts(self.hass)):
            return None
        house = await self._async_house()
        try:
            return forecast_hours(
                sources, house, dt_util.now(), dt_util.get_default_time_zone()
            )
        except (TypeError, ValueError):
            _LOGGER.debug("The solar forecast is not usable", exc_info=True)
            return None

    @property
    def missing(self) -> list[tuple[Record, list[str]]]:
        """Home sessions the owner has not completed, with the empty fields."""
        result = []
        for r in self.store.records:
            needed = ["km", "start_pct"] + (["end_pct"] if r.end else [])
            empty = [name for name in needed if getattr(r, name) is None]
            if r.kind == "home" and empty:
                result.append((r, empty))
        return result

    @callback
    def add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Call a function after every change of the log."""
        self._listeners.append(listener)
        return partial(self._listeners.remove, listener)

    @callback
    def changed(self) -> None:
        """Bring derived values up to date and tell the listeners."""
        self._refresh_estimates()
        self._analysis = None
        self._periods = {}
        for listener in list(self._listeners):
            listener()
        # Reaches open pages also when they subscribed before a reload.
        async_dispatcher_send(self.hass, SIGNAL_CHANGED)

    # Sensors

    @callback
    def _midnight(self, now: datetime) -> None:
        self.changed()

    @callback
    def _changed(self, event: Event[EventStateChangedData]) -> None:
        entity = event.data["entity_id"]
        when = event.time_fired
        if entity == self.options[CONF_CONNECTED]:
            self._read_connected(when)
        elif entity == self.options[CONF_COUNTER]:
            self._read_counter(when)
        else:
            self._read_power(when)

    def scale(self, field: str) -> float | None:
        """Return the factor from the unit of a sensor to the unit of the log."""
        state = self.hass.states.get(self.options[field])
        return factor(field, unit_in_use(self.options, field, state))

    def _read(self, field: str) -> float | None:
        """Return the present value of a sensor in the unit of the log."""
        if not (entity := self.options.get(field)):
            return None
        value = number(self.hass.states.get(entity))
        if value is None:
            return None
        if (scale := self.scale(field)) is not None:
            return value * scale
        if field not in self._without_unit:
            self._without_unit.add(field)
            _LOGGER.warning(
                "%s has no usable unit, so its values are ignored. Choose the unit"
                " in the settings of EV Charging Log",
                entity,
            )
        return None

    def _read_connected(self, when: datetime) -> None:
        state = self.hass.states.get(self.options[CONF_CONNECTED])
        value = {"on": True, "off": False}.get(state.state) if state else None
        for event in self.tracker.connected(when, value):
            self._handle(event)

    def _read_counter(self, when: datetime) -> None:
        kwh = self._read(CONF_COUNTER)
        for event in self.tracker.counter(when, kwh):
            self._handle(event)
        record = self.tracker.open_record or self.tracker.last_closed
        if record and self._merge(record):
            self.store.schedule_save()
            self.changed()

    def _read_power(self, when: datetime) -> None:
        values = [self._read(name) for name in POWER_INPUTS]
        car, grid, solar = (values[POWER_INPUTS.index(f)] for f in (CONF_CAR_POWER, CONF_GRID, CONF_PV))
        # Panels and a charger that do not answer are taken as off.
        solar = solar or 0
        self._recent.add(when, None if grid is None else (solar, grid + solar - (car or 0)))
        for event in self.tracker.power(when, *values):
            self._handle(event)

    def _merge(self, measured: Record) -> bool:
        """Copy measured values to the log. Return whether anything changed."""
        record = self.store.find(measured.id)
        if record is None:
            # The owner has deleted it.
            return False
        updated = replace(record, **{name: getattr(measured, name) for name in MEASURED})
        updated.flags = set(measured.flags)
        self.store.put(updated)
        return updated != record

    def _handle(self, event: TrackerEvent) -> None:
        record = event.record
        if event.kind == "started":
            self.store.put(Record.from_json(record.to_json()))
            self._price_updater.async_check(record.start)
        elif event.kind == "discarded":
            self.store.remove(record.id)
        else:
            self._merge(record)
            stored = self.store.find(record.id)
            if event.kind == "ended" and stored is None:
                self.tracker.forget(record.id)
            if event.kind == "resumed" and stored:
                # The battery level read at the earlier unplug no longer
                # describes the end of this charge.
                self.store.put(replace(stored, end_pct=None))
        self.changed()
        self.entry.async_create_task(self.hass, self._async_after(event))

    async def _async_after(self, event: TrackerEvent) -> None:
        """Save a session event and ask for the values it needs."""
        await self.store.async_save()
        record = self.store.find(event.record.id)
        if record is None:
            return
        if event.kind == "started":
            await self.prompts.async_ask(record, "start")
        elif event.kind == "ended":
            await self.prompts.async_ask(record, "end")
        elif event.kind == "resumed":
            await self.prompts.async_withdraw(record.id, "end")

    # Changes by the owner

    async def async_edit(
        self, record_id: str, changes: dict[str, Any], force: bool
    ) -> list[Problem]:
        """Change a record and everything that depends on it."""
        record = self.store.get(record_id)
        if record.kind == "external":
            changes = await self._external_changes(record, changes)
        problems = await self.store.async_update(record_id, changes, force)
        if not problems:
            await self._async_changed()
        return problems

    async def async_add_external(
        self, data: dict[str, Any], force: bool
    ) -> list[Problem]:
        """Add a charge away from home."""
        record = Record(id=uuid.uuid4().hex, kind="external", start=data["start"])
        record = replace(record, **await self._external_changes(record, data))
        problems = self.store.problems(record)
        if problems and not force:
            return problems
        self.store.put(record)
        await self._async_changed()
        return []

    async def async_undo(self, record_id: str) -> None:
        """Undo all edits of a record."""
        await self.store.async_undo(record_id)
        await self._async_changed()

    async def async_delete(self, record_id: str) -> None:
        """Delete a record."""
        await self.store.async_delete(record_id)
        self.tracker.forget(record_id)
        await self._async_changed()

    async def async_dismiss(self, record_id: str, flag: str) -> None:
        """Accept a flagged record as it is."""
        await self.store.async_dismiss(record_id, flag)
        await self._async_changed()

    async def async_set_prices(self, prices: list) -> None:
        """Replace the price list."""
        await self.store.async_set_prices(prices)
        await self._async_changed()

    async def _async_changed(self) -> None:
        self.changed()
        await self.store.async_save()

    async def _external_changes(
        self, record: Record, changes: dict[str, Any]
    ) -> dict[str, Any]:
        """Add estimates for the energy and CO2 intensity left empty."""
        changes = dict(changes)
        estimated = set(record.estimated)
        if "energy_kwh" in changes or record.energy_kwh is None:
            if changes.get("energy_kwh") is None:
                estimated.add("energy_kwh")
            else:
                estimated.discard("energy_kwh")
        typed = changes.get("co2_intensity") is not None
        moved = "start" in changes and "co2_g" in estimated
        if typed:
            estimated.discard("co2_g")
        elif "co2_intensity" in changes or record.co2_intensity is None or moved:
            estimated.add("co2_g")
            changes["co2_intensity"] = await self._async_intensity(
                changes.get("start", record.start)
            )
        if estimated != record.estimated:
            changes["estimated"] = estimated
        return changes

    async def _async_intensity(self, when: datetime) -> float | None:
        """Return the grid's recorded average of a day, or its latest value."""
        start = dt_util.start_of_local_day(dt_util.as_local(when))
        end = dt_util.start_of_local_day(start + timedelta(days=1, hours=2))
        rows = await self._async_hourly(CONF_INTENSITY, start, end, {"mean"})
        means = [r["mean"] for r in rows if r["mean"] is not None]
        scale = self.scale(CONF_INTENSITY)
        if means and scale is not None:
            return sum(means) / len(means) * scale
        return self._read(CONF_INTENSITY)

    async def _async_hourly(
        self, field: str, start: datetime, end: datetime | None, types: set[str]
    ) -> list[dict[str, Any]]:
        """Return the recorded hourly values of a sensor, in its own unit."""
        entity = self.options[field]
        rows = await get_instance(self.hass).async_add_executor_job(
            statistics_during_period, self.hass, start, end, {entity}, "hour", None, types
        )
        return rows.get(entity, [])

    def _refresh_estimates(self) -> None:
        """Recalculate external charges from the home sessions before them."""
        records = self.store.records
        for r in records:
            if r.kind != "external":
                continue
            r.end = r.start
            if "energy_kwh" in r.estimated:
                r.energy_kwh = estimate_external_kwh(r, records)
            known = r.energy_kwh is not None and r.co2_intensity is not None
            r.co2_g = r.energy_kwh * r.co2_intensity if known else None
