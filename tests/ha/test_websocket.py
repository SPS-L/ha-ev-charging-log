import csv
from types import SimpleNamespace
from datetime import timedelta
import io

import pytest

from custom_components.ev_charging_log import const
from custom_components.ev_charging_log.core.models import MISSING_EXTERNAL
from custom_components.ev_charging_log.core.stats import period
from homeassistant.components.recorder.models import StatisticMeanType
from homeassistant.components.recorder.statistics import async_import_statistics
from homeassistant.util import dt as dt_util
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    MockModule,
    mock_integration,
    mock_platform,
)
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)

from ..core.samples import PRICES, A, B, C, home
from .conftest import CAR, CONNECTED, COUNTER, GRID, INTENSITY, PV
from .helpers import set_number


def fill(coordinator, *records):
    for r in records:
        coordinator.store.put(type(r).from_json(r.to_json()))
    coordinator.changed()


@pytest.fixture
async def call(hass, setup, hass_ws_client, freezer):
    """Send a command and return its whole answer."""
    # Connect first: the login token expires when the clock jumps ahead.
    client = await hass_ws_client(hass)
    freezer.move_to("2027-01-15 12:00:00+00:00")

    async def send(command, **data):
        await client.send_json_auto_id({"type": f"ev_charging_log/{command}", **data})
        return await client.receive_json()

    send.client = client
    return send


@pytest.fixture
async def coordinator(setup):
    await setup.runtime_data.store.async_set_prices(PRICES)
    return setup.runtime_data


async def test_overview_month(call, coordinator):
    fill(coordinator, A, B, C)
    result = (await call("overview", view="month", anchor="2027-01-20"))["result"]
    expected = period(
        coordinator.store.records, coordinator.store.prices, coordinator.analysis,
        "month", dt_util.now().date(), dt_util.get_default_time_zone(),
    )
    figures = result["period"]
    assert figures["kwh_per_100km"] == pytest.approx(10.5)
    assert figures["co2_per_100km"] == pytest.approx(expected.co2_per_100km)
    assert len(figures["bars"]) == 3
    assert [r["id"] for r in result["records"]] == ["C", "B", "A"]
    first = result["records"][-1]
    assert first["cost"] == pytest.approx(36 * 0.3)
    assert first["co2_per_kwh"] == pytest.approx(1000)
    assert result["missing"] == [
        {"id": "C", "start": C.start.isoformat(), "kind": "home", "fields": ["end_pct"]}
    ]
    assert result["health"]["qualifying"] == 2


async def test_overview_steps_between_periods(call, coordinator):
    fill(coordinator, A, B, C)
    result = (await call("overview", view="month"))["result"]
    assert (result["anchor"], result["earlier"], result["later"]) == ("2027-01-01", None, None)
    result = (await call("overview", view="month", anchor="2026-12-31"))["result"]
    assert (result["earlier"], result["later"]) == (None, "2027-01-01")
    result = (await call("overview", view="month", anchor="2027-02-10"))["result"]
    assert result["earlier"] == "2027-01-01"
    assert result["previous"]["kwh_per_100km"] == pytest.approx(10.5)
    result = (await call("overview", view="year", anchor="2028-02-10"))["result"]
    assert (result["anchor"], result["earlier"]) == ("2028-01-01", "2027-01-01")
    result = (await call("overview", view="lifetime"))["result"]
    assert result["earlier"] is result["later"] is result["previous"] is None


@pytest.mark.parametrize("view", ["month", "year", "lifetime"])
async def test_overview_with_empty_log(call, view):
    answer = await call("overview", view=view)
    assert answer["success"]
    result = answer["result"]
    assert result["period"]["kwh_per_100km"] is None
    assert result["records"] == result["missing"] == []
    assert result["now"] == {
        "connected": False, "id": None, "since": None, "energy_kwh": None,
        "solar_share": None, "power_entity": CAR,
        "watts_per_unit": 1, "battery": None,
    }


async def test_overview_while_charging(hass, call, coordinator):
    hass.states.async_set(CONNECTED, "on")
    await hass.async_block_till_done()
    result = (await call("overview", view="month"))["result"]
    [record] = coordinator.store.records
    assert result["now"]["connected"] and result["now"]["id"] == record.id
    assert result["missing"][0]["fields"] == ["km", "start_pct"]
    assert result["records"][0]["open"]


async def test_update_returns_problems_then_forces(call, coordinator):
    fill(coordinator, A, B)
    answer = await call("update", record_id="B", changes={"km": 44000})
    assert answer["result"]["problems"] == [
        {"field": "km", "message": "km 44000 is below the previous 45000"}
    ]
    assert coordinator.store.get("B").km == 45200
    answer = await call("update", record_id="B", changes={"km": 44000}, force=True)
    assert answer["result"]["problems"] == []
    assert coordinator.store.get("B").km == 44000
    record = (await call("overview", view="month"))["result"]["records"][0]
    assert record["original"] == {"km": 45200}
    await call("undo", record_id="B")
    assert coordinator.store.get("B").km == 45200


@pytest.mark.parametrize("command", ["update", "undo", "delete", "dismiss"])
async def test_unknown_id(call, command):
    extra = {"update": {"changes": {}}, "dismiss": {"flag": MISSING_EXTERNAL}}
    answer = await call(command, record_id="nope", **extra.get(command, {}))
    assert answer["error"]["code"] == "not_found"


@pytest.mark.parametrize(
    "changes", [{"end_pct": 134}, {"km": "abc"}, {"energy_kwh": 5}, {"id": "x"}, {"cost_eur": -1}]
)
async def test_bad_changes_are_refused(call, coordinator, changes):
    fill(coordinator, A)
    answer = await call("update", record_id="A", changes=changes, force=True)
    assert not answer["success"]
    assert coordinator.store.get("A") == A


async def test_dismiss_and_delete(call, coordinator):
    fill(coordinator, A, home("B", 3, 45200, 85, 90))
    record = (await call("overview", view="month"))["result"]["records"][0]
    assert record["flags"] == [MISSING_EXTERNAL]
    await call("dismiss", record_id="B", flag=MISSING_EXTERNAL)
    record = (await call("overview", view="month"))["result"]["records"][0]
    assert record["flags"] == []
    await call("delete", record_id="B")
    assert [r.id for r in coordinator.store.records] == ["A"]


async def test_add_external(call, coordinator):
    fill(coordinator, A, B)
    data = {"start": "2027-01-06T10:00", "start_pct": 30, "end_pct": 70, "cost_eur": 12}
    answer = await call("add_external", data=data)
    assert answer["result"]["problems"] == []
    e = coordinator.store.records[1]
    assert (e.kind, e.cost_eur, e.energy_kwh) == ("external", 12, pytest.approx(24))
    assert dt_util.as_local(e.start).hour == 10
    assert not (await call("add_external", data={"start_pct": 30}))["success"]
    answer = await call("update", record_id=e.id, changes={"start_pct": None}, force=True)
    assert not answer["success"]


async def test_prices(call, coordinator):
    fill(coordinator, A)
    prices = (await call("prices_get"))["result"]["prices"]
    assert prices == [{"valid_from": "2026-01-01", "grid_eur": 0.3, "solar_eur": 0.0}]
    newer = {"valid_from": "2027-01-01", "grid_eur": 0.5, "solar_eur": 0}
    await call("prices_set", prices=[*prices, newer])
    record = (await call("overview", view="month"))["result"]["records"][0]
    assert record["cost"] == pytest.approx(18)
    assert not (await call("prices_set", prices=[newer, newer]))["success"]


async def test_csv_has_header_and_all_records(call, coordinator):
    notes = 'Rain, "cold"\nheating on'
    fill(coordinator, home("A", 0, 45000, 20, 80, notes=notes), home("B", 3, 45200, 40, 80, notes="=1+1"))
    result = (await call("export_csv"))["result"]
    assert result["filename"] == "ev-charging-2027-01-15.csv"
    rows = list(csv.DictReader(io.StringIO(result["content"])))
    assert [r["km"] for r in rows] == ["45000", "45200"]
    assert [r["notes"] for r in rows] == [notes, "'=1+1"]
    assert float(rows[0]["cost_eur"]) == pytest.approx(36 * 0.3, abs=0.001)


async def test_subscribe_fires_after_edit(call, coordinator):
    fill(coordinator, A)
    assert (await call("subscribe"))["success"]
    await coordinator.async_edit("A", {"notes": "x"}, force=False)
    assert (await call.client.receive_json())["type"] == "event"


async def test_ordinary_user_can_enter_values(hass, setup, hass_ws_client, hass_read_only_access_token):
    fill(setup.runtime_data, A)
    client = await hass_ws_client(hass, hass_read_only_access_token)
    await client.send_json_auto_id(
        {"type": "ev_charging_log/update", "record_id": "A", "changes": {"notes": "x"}}
    )
    assert (await client.receive_json())["success"]


async def test_commands_after_unload(hass, call, setup):
    await hass.config_entries.async_unload(setup.entry_id)
    assert (await call("overview", view="month"))["error"]["code"] == "not_loaded"


async def test_subscription_survives_reload(hass, call, setup):
    fill(setup.runtime_data, A)
    await setup.runtime_data.store.async_save()
    assert (await call("subscribe"))["success"]
    await hass.config_entries.async_reload(setup.entry_id)
    await hass.async_block_till_done()
    assert (await call.client.receive_json())["type"] == "event"
    await setup.runtime_data.async_edit("A", {"notes": "x"}, force=False)
    assert (await call.client.receive_json())["type"] == "event"


async def test_overview_says_how_to_rate_the_electricity(hass, call, coordinator):
    hass.states.async_set(GRID, "0.5", {"unit_of_measurement": "kW"})
    supply = (await call("overview", view="month"))["result"]["supply"]
    assert supply == {
        "car": {"entity": CAR, "factor": 1},
        "grid": {"entity": GRID, "factor": 1000},
        "solar": {"entity": PV, "factor": 1},
        "co2": {"entity": INTENSITY, "factor": 1},
        "policy": "house_first",
        "solar_co2": 0,
        "typical_w": None,
        "typical_kwh": None,
        "forecast": None,
        "powers": [],
        "recent": {"solar_w": 0, "house_w": 500},
        "prices": {"grid": {"eur": 0.3}, "solar": {"eur": 0.0}},
        "high": None,
        "hours": None,
    }
    fill(coordinator, A)
    supply = (await call("overview", view="month"))["result"]["supply"]
    assert supply["typical_w"] == pytest.approx(6000)


async def test_overview_estimates_the_battery_level(hass, call, coordinator):
    fill(coordinator, A)
    assert (await call("overview", view="month"))["result"]["now"]["battery"] is None
    hass.states.async_set(CONNECTED, "on")
    await hass.async_block_till_done()
    await coordinator.async_edit(coordinator.current.id, {"start_pct": 30}, True)
    set_number(hass, COUNTER, 5006)
    await hass.async_block_till_done()
    battery = (await call("overview", view="month"))["result"]["now"]["battery"]
    assert battery == {"percent": pytest.approx(40), "added": pytest.approx(10), "learned": True, "typed": False}


async def test_overview_has_the_grid_of_the_last_days(hass, call, coordinator):
    first = dt_util.start_of_local_day(dt_util.now() - timedelta(days=4))
    async_import_statistics(
        hass,
        {
            "has_sum": False, "mean_type": StatisticMeanType.ARITHMETIC, "name": None,
            "source": "recorder", "statistic_id": INTENSITY,
            "unit_class": None, "unit_of_measurement": "gCO2eq/kWh",
        },
        [
            {"start": first + timedelta(hours=h), "mean": 500.0 + h % 24, "min": 400.0, "max": 900.0 + h}
            for h in range(96)
        ],
    )
    await async_wait_recording_done(hass)
    supply = (await call("overview", view="month"))["result"]["supply"]
    assert supply["high"] == 995
    assert supply["hours"] == [pytest.approx(500 + h) for h in range(24)]


async def test_recent_power(hass, call):
    assert (await call("recent"))["result"] == {"solar_w": 0, "house_w": 500}


async def test_overview_without_a_price(call):
    prices = (await call("overview", view="month"))["result"]["supply"]["prices"]
    assert prices == {"grid": {"eur": None}, "solar": {"eur": None}}


async def test_overview_follows_price_sensors(hass, call, coordinator):
    hass.states.async_set("sensor.price", "30", {"unit_of_measurement": "cent/kWh"})
    coordinator.options = {**coordinator.options, const.CONF_GRID_PRICE_SENSOR: "sensor.price"}
    prices = (await call("overview", view="month"))["result"]["supply"]["prices"]
    assert prices == {
        "grid": {"entity": "sensor.price", "factor": pytest.approx(0.01)}, "solar": {"eur": 0},
    }


@pytest.mark.parametrize(
    ("limits", "expected"),
    [((3.6, 10.7), [3600, 10700]), ((3.6, None), [3600]), ((7, 7), [7000])],
)
async def test_overview_has_the_powers_of_the_charger(call, coordinator, limits, expected):
    names = (const.CONF_MIN_POWER, const.CONF_MAX_POWER)
    chosen = {n: v for n, v in zip(names, limits, strict=True) if v}
    coordinator.options = {**coordinator.options, **chosen}
    supply = (await call("overview", view="month"))["result"]["supply"]
    assert supply["powers"] == [pytest.approx(w) for w in expected]


@pytest.fixture
async def roof(hass, hass_storage):
    """Add a forecast integration to the Energy dashboard. Returns its answers by entry."""
    answers = {"roof": {"wh_hours": {"2027-01-15T14:00:00+02:00": 900, "2027-01-15T14:30:00+02:00": 600}}}

    async def forecast(hass, entry_id):
        answer = answers[entry_id]
        if isinstance(answer, Exception):
            raise answer
        return answer

    mock_integration(hass, MockModule("sunny"))
    mock_platform(hass, "sunny.energy", SimpleNamespace(async_get_solar_forecast=forecast))
    hass.config.components.add("sunny")
    MockConfigEntry(domain="sunny", entry_id="roof").add_to_hass(hass)
    assert await async_setup_component(hass, "energy", {})
    from homeassistant.components.energy.data import async_get_manager

    manager = await async_get_manager(hass)
    await manager.async_update({"energy_sources": [
        # An entry that was removed can stay behind in the dashboard.
        {"type": "solar", "stat_energy_from": "sensor.pv_energy", "config_entry_solar_forecast": ["gone", "roof"]},
        {"type": "solar", "stat_energy_from": "sensor.pv_2", "config_entry_solar_forecast": None},
    ]})
    return answers


async def add_history(hass):
    first = dt_util.start_of_local_day(dt_util.now() - timedelta(days=4))
    for entity, value in ((CAR, 1000.0), (GRID, 1300.0), (PV, 200.0)):
        async_import_statistics(
            hass,
            {
                "has_sum": False, "mean_type": StatisticMeanType.ARITHMETIC, "name": None,
                "source": "recorder", "statistic_id": entity,
                "unit_class": "power", "unit_of_measurement": "W",
            },
            [{"start": first + timedelta(hours=h), "mean": value, "min": value, "max": value} for h in range(96)],
        )
    await async_wait_recording_done(hass)


async def forecast_of(call):
    return (await call("overview", view="month"))["result"]["supply"]["forecast"]


async def test_overview_has_the_solar_forecast(hass, roof, call):
    await hass.config.async_set_time_zone("Europe/Athens")
    await add_history(hass)
    hours = await forecast_of(call)
    assert len(hours) == 10
    assert hours[0] == {"start": "2027-01-15T12:00:00+00:00", "solar_w": 1500, "house_w": pytest.approx(500)}
    roof["roof"] = {"wh_hours": {"2027-01-15T14:00:00+02:00": 70}}
    assert (await forecast_of(call))[0]["solar_w"] == 70


async def test_no_forecast_without_history(roof, call):
    assert await forecast_of(call) is None


@pytest.mark.parametrize("answer", [None, ValueError("broken")])
async def test_forecast_that_fails_leaves_the_page_working(hass, roof, call, answer):
    await add_history(hass)
    roof["roof"] = answer
    assert await forecast_of(call) is None
