"""Commands used by the dashboard page."""

from __future__ import annotations

from collections.abc import Callable, Coroutine
import csv
from dataclasses import asdict
from datetime import date, datetime, timedelta
from functools import wraps
import io
from typing import Any

import probatio

from homeassistant.components import websocket_api
from homeassistant.components.websocket_api import ActiveConnection
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.util import dt as dt_util

from .const import (
    CONF_CAR_POWER,
    CONF_CONNECTED,
    CONF_GRID,
    CONF_INTENSITY,
    CONF_POLICY,
    CONF_PV,
    CONF_SOLAR_CO2,
    DOMAIN,
    SIGNAL_CHANGED,
)
from .coordinator import Coordinator
from .core.health import health
from .core.models import LOW_USAGE, MISSING_EXTERNAL, Price, Record
from .core.stats import record_cost


def _start(value: Any) -> datetime:
    """Take a time without offset as local time."""
    parsed = cv.datetime(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt_util.get_default_time_zone())
    return dt_util.as_utc(parsed)


_POSITIVE = probatio.All(probatio.Coerce(float), probatio.Range(min=0))
_PERCENT = probatio.All(probatio.Coerce(float), probatio.Range(min=0, max=100))
_VALUES = {
    "start": _start,
    "km": probatio.Any(None, probatio.All(probatio.Coerce(int), probatio.Range(min=0))),
    "start_pct": probatio.Any(None, _PERCENT),
    "end_pct": probatio.Any(None, _PERCENT),
    "energy_kwh": probatio.Any(None, _POSITIVE),
    "co2_intensity": probatio.Any(None, _POSITIVE),
    "cost_eur": probatio.Any(None, _POSITIVE),
    "trip_kwh_per_100km": probatio.Any(None, _POSITIVE),
    "trip_km": probatio.Any(None, _POSITIVE),
    "trip_pct_used": probatio.Any(None, _PERCENT),
    "notes": str,
}
_CHANGES = {probatio.Optional(name): check for name, check in _VALUES.items()}
_EXTERNAL = {
    **_CHANGES,
    probatio.Required("start"): _start,
    probatio.Required("start_pct"): _PERCENT,
    probatio.Required("end_pct"): _PERCENT,
}
_PRICE = {
    probatio.Required("valid_from"): cv.date,
    probatio.Required("grid_eur"): _POSITIVE,
    probatio.Required("solar_eur"): _POSITIVE,
}

SUPPLY = {
    "car": CONF_CAR_POWER,
    "grid": CONF_GRID,
    "solar": CONF_PV,
    "co2": CONF_INTENSITY,
}

CSV_COLUMNS = (
    "kind", "start", "end", "km", "start_pct", "end_pct", "energy_kwh", "solar_kwh",
    "grid_kwh", "co2_g", "cost_eur", "charging_hours", "flags", "estimated", "notes",
    "trip_kwh_per_100km", "trip_km", "trip_pct_used",
)  # fmt: skip


type _Handler = Callable[
    [HomeAssistant, ActiveConnection, dict[str, Any], Coordinator],
    Coroutine[Any, Any, dict[str, Any] | None],
]


def _command(name: str, schema: dict | None = None) -> Callable[[_Handler], Any]:
    """Register a handler that gets the coordinator and returns its result."""

    def decorate(handler: _Handler) -> Any:
        @wraps(handler)
        async def run(
            hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
        ) -> None:
            entries = hass.config_entries.async_loaded_entries(DOMAIN)
            if not entries:
                connection.send_error(msg["id"], "not_loaded", "EV Charging Log is not running")
                return
            try:
                result = await handler(hass, connection, msg, entries[0].runtime_data)
            except KeyError:
                connection.send_error(
                    msg["id"], websocket_api.ERR_NOT_FOUND, "This record does not exist"
                )
            except ValueError as err:
                connection.send_error(msg["id"], websocket_api.ERR_INVALID_FORMAT, str(err))
            else:
                connection.send_result(msg["id"], result)

        full = {probatio.Required("type"): f"{DOMAIN}/{name}", **(schema or {})}
        return websocket_api.websocket_command(full)(websocket_api.async_response(run))

    return decorate


def _plain(value: Any) -> Any:
    """Turn dataclass output into plain JSON types."""
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if isinstance(value, set):
        return sorted(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return value


def _period_start(view: str, day: date) -> date:
    return day.replace(month=1, day=1) if view == "year" else day.replace(day=1)


def _neighbours(view: str, start: date, records: list[Record]) -> tuple[str | None, str | None]:
    """Return the anchors of the periods before and after, where there are any."""
    if view == "lifetime":
        return None, None
    before = _period_start(view, start - timedelta(days=1))
    after = _period_start(view, start + timedelta(days=366 if view == "year" else 31))
    days = [dt_util.as_local(r.start).date() for r in records]
    last = max([*days, dt_util.now().date()])
    return (
        before.isoformat() if days and days[0] < start else None,
        after.isoformat() if after <= last else None,
    )


def _record(r: Record, coordinator: Coordinator) -> dict[str, Any]:
    interval = next(
        (i for i in coordinator.analysis.intervals if i.end_id == r.id), None
    )
    consumption = None
    if interval and interval.valid and interval.km:
        consumption = interval.wall_kwh / interval.km * 100
    flags = (r.flags | coordinator.analysis.flags.get(r.id, set())) - r.dismissed
    return {
        **r.to_json(),
        "flags": sorted(flags),
        "open": r.end is None,
        "cost": record_cost(r, coordinator.store.prices, dt_util.get_default_time_zone()),
        "co2_per_kwh": r.co2_g / r.energy_kwh if r.energy_kwh and r.co2_g is not None else None,
        "kwh_per_100km": consumption,
        "interval_note": interval.reason if interval else "",
    }


@_command("recent")
async def _recent(hass, connection, msg, coordinator) -> dict[str, Any] | None:
    return coordinator.recent


@_command(
    "overview",
    {
        probatio.Required("view"): probatio.In(["month", "year", "lifetime"]),
        probatio.Optional("anchor"): cv.date,
    },
)
async def _overview(hass, connection, msg, coordinator) -> dict[str, Any]:
    grid = await coordinator.async_grid_days()
    forecast = await coordinator.async_forecast()
    view = msg["view"]
    records = coordinator.store.records
    anchor = _period_start(view, msg.get("anchor") or dt_util.now().date())
    earlier, later = _neighbours(view, anchor, records)

    def inside(r: Record) -> bool:
        day = dt_util.as_local(r.start).date()
        return view == "lifetime" or _period_start(view, day) == anchor

    previous = None
    if earlier:
        previous = coordinator.period(view, date.fromisoformat(earlier))
    state = hass.states.get(coordinator.options[CONF_CONNECTED])
    current = coordinator.current
    charged = current and current.energy_kwh
    battery = coordinator.battery
    return {
        "view": view,
        "anchor": anchor.isoformat(),
        "earlier": earlier,
        "later": later,
        "now": {
            "connected": {"on": True, "off": False}.get(state.state) if state else None,
            "id": current.id if current else None,
            "since": current.start.isoformat() if current else None,
            "energy_kwh": current.energy_kwh if current else None,
            "solar_share": current.solar_kwh / charged if charged else None,
            "power_entity": coordinator.options[CONF_CAR_POWER],
            "watts_per_unit": coordinator.scale(CONF_CAR_POWER),
            "battery": asdict(battery) if battery else None,
        },
        # What the page needs to rate the electricity at any moment.
        "supply": {
            **{
                name: {
                    "entity": coordinator.options[field],
                    "factor": coordinator.scale(field),
                }
                for name, field in SUPPLY.items()
            },
            "policy": coordinator.options[CONF_POLICY],
            "solar_co2": coordinator.options[CONF_SOLAR_CO2],
            "typical_w": coordinator.typical_w,
            "typical_kwh": coordinator.typical_kwh,
            "powers": coordinator.powers,
            "recent": coordinator.recent,
            "forecast": forecast
            and [{**asdict(f), "start": f.start.isoformat()} for f in forecast],
            "prices": coordinator.price_sources,
            **asdict(grid),
        },
        "missing": [
            {"id": r.id, "start": r.start.isoformat(), "kind": r.kind, "fields": fields}
            for r, fields in reversed(coordinator.missing)
        ],
        "period": _plain(asdict(coordinator.period(view, anchor))),
        "previous": _plain(asdict(previous)) if previous else None,
        "health": _plain(asdict(health(records))),
        "price_problem": coordinator.price_problem,
        "records": [_record(r, coordinator) for r in reversed(records) if inside(r)],
    }


@_command(
    "update",
    {
        probatio.Required("record_id"): str,
        probatio.Required("changes"): _CHANGES,
        probatio.Optional("force", default=False): bool,
    },
)
async def _update(hass, connection, msg, coordinator) -> dict[str, Any]:
    problems = await coordinator.async_edit(msg["record_id"], msg["changes"], msg["force"])
    return {"problems": [{"field": p.field, "message": p.message} for p in problems]}


@_command("undo", {probatio.Required("record_id"): str})
async def _undo(hass, connection, msg, coordinator) -> None:
    await coordinator.async_undo(msg["record_id"])


@_command("delete", {probatio.Required("record_id"): str})
async def _delete(hass, connection, msg, coordinator) -> None:
    await coordinator.async_delete(msg["record_id"])


@_command(
    "dismiss",
    {
        probatio.Required("record_id"): str,
        probatio.Required("flag"): probatio.In([MISSING_EXTERNAL, LOW_USAGE]),
    },
)
async def _dismiss(hass, connection, msg, coordinator) -> None:
    await coordinator.async_dismiss(msg["record_id"], msg["flag"])


@_command(
    "add_external",
    {
        probatio.Required("data"): _EXTERNAL,
        probatio.Optional("force", default=False): bool,
    },
)
async def _add_external(hass, connection, msg, coordinator) -> dict[str, Any]:
    problems = await coordinator.async_add_external(msg["data"], msg["force"])
    return {"problems": [{"field": p.field, "message": p.message} for p in problems]}


@_command("prices_get")
async def _prices_get(hass, connection, msg, coordinator) -> dict[str, Any]:
    return {"prices": [p.to_json() for p in coordinator.store.prices]}


@_command("prices_set", {probatio.Required("prices"): [_PRICE]})
async def _prices_set(hass, connection, msg, coordinator) -> dict[str, Any]:
    prices = [Price(**p) for p in msg["prices"]]
    if len({p.valid_from for p in prices}) != len(prices):
        raise ValueError("Two prices start on the same day")
    await coordinator.async_set_prices(prices)
    return {"prices": [p.to_json() for p in coordinator.store.prices]}


def _cell(name: str, value: Any) -> Any:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return dt_util.as_local(value).isoformat(timespec="seconds")
    if isinstance(value, set):
        return " ".join(sorted(value))
    if isinstance(value, float):
        return round(value, 4)
    if name == "notes" and value[:1] in tuple("=+-@\t\r"):
        # Spreadsheets would run such a text as a formula.
        return f"'{value}"
    return value


@_command("export_csv")
async def _export_csv(hass, connection, msg, coordinator) -> dict[str, Any]:
    text = io.StringIO()
    writer = csv.writer(text, lineterminator="\r\n")
    writer.writerow(CSV_COLUMNS)
    tz = dt_util.get_default_time_zone()
    for r in coordinator.store.records:
        values = {name: getattr(r, name) for name in CSV_COLUMNS}
        values["cost_eur"] = record_cost(r, coordinator.store.prices, tz)
        writer.writerow(_cell(name, value) for name, value in values.items())
    return {
        "filename": f"ev-charging-{dt_util.now().date().isoformat()}.csv",
        "content": text.getvalue(),
    }


@_command("subscribe")
async def _subscribe(hass, connection, msg, coordinator) -> None:
    @callback
    def changed() -> None:
        connection.send_message(websocket_api.event_message(msg["id"], {}))

    connection.subscriptions[msg["id"]] = async_dispatcher_connect(
        hass, SIGNAL_CHANGED, changed
    )


@callback
def async_register(hass: HomeAssistant) -> None:
    """Register all commands."""
    for command in (
        _overview, _recent, _update, _undo, _delete, _dismiss, _add_external,
        _prices_get, _prices_set, _export_csv, _subscribe,
    ):  # fmt: skip
        websocket_api.async_register_command(hass, command)
