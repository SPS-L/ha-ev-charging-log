import asyncio
from datetime import timedelta
from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
import pytest

from custom_components.ev_charging_log import const
from homeassistant.components.recorder.models import StatisticMeanType
from homeassistant.components.recorder.statistics import async_import_statistics
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)

from .conftest import CAR, CONNECTED, COUNTER, GRID, INTENSITY, PV
from .helpers import charge, set_number, unplug


async def reload(hass, entry):
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_session_from_state_changes(hass, setup, freezer):
    await charge(hass, freezer, kwh=10, grid=2000, pv=4000)
    [r] = setup.runtime_data.store.records
    assert r.energy_kwh == pytest.approx(10)
    # Car 4 kW, import 2 kW: half from the grid at 1000 g/kWh.
    assert (r.grid_kwh, r.co2_g) == pytest.approx((5, 5000))
    assert r.charging_hours == pytest.approx(1)
    assert r.end is not None and r.flags == set()


async def test_restart_mid_session(hass, setup, freezer):
    hass.states.async_set(CONNECTED, "on")
    set_number(hass, CAR, 4000)
    set_number(hass, COUNTER, 5001)
    await hass.async_block_till_done()
    [before] = setup.runtime_data.store.records
    await reload(hass, setup)
    freezer.tick(1800)
    set_number(hass, COUNTER, 5003)
    await hass.async_block_till_done()
    [after] = setup.runtime_data.store.records
    assert (after.id, after.energy_kwh) == (before.id, pytest.approx(3))
    assert after.end is None


async def test_nightly_dropout_mid_session(hass, setup, freezer):
    hass.states.async_set(CONNECTED, "on")
    for entity in (CONNECTED, COUNTER, CAR):
        hass.states.async_set(entity, "unavailable")
    freezer.tick(1800)
    hass.states.async_set(CONNECTED, "on")
    hass.states.async_set(COUNTER, "5002", {"unit_of_measurement": "kWh"})
    await hass.async_block_till_done()
    [r] = setup.runtime_data.store.records
    assert r.energy_kwh == pytest.approx(2) and r.end is None


async def test_typed_values_survive_measurements_and_restart(hass, setup, freezer):
    hass.states.async_set(CONNECTED, "on")
    await hass.async_block_till_done()
    store = setup.runtime_data.store
    await store.async_update(store.records[0].id, {"km": 45000, "start_pct": 20})
    await reload(hass, setup)
    freezer.tick(3600)
    set_number(hass, COUNTER, 5010)
    await hass.async_block_till_done()
    await unplug(hass, freezer)
    [r] = setup.runtime_data.store.records
    assert (r.km, r.start_pct, r.energy_kwh) == (45000, 20, pytest.approx(10))


async def test_open_session_is_saved_within_a_minute(hass, setup, freezer, hass_storage):
    hass.states.async_set(CONNECTED, "on")
    await hass.async_block_till_done()
    for step in range(1, 5):
        set_number(hass, COUNTER, 5000 + step)
        freezer.tick(15)
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
    saved = hass_storage[const.DOMAIN]["data"]["records"][0]
    assert saved["energy_kwh"] >= 2


async def test_tiny_session_leaves_no_record(hass, setup, freezer):
    await charge(hass, freezer, kwh=0.05)
    assert setup.runtime_data.store.records == []


async def test_deleted_open_session_stays_deleted(hass, setup, freezer):
    hass.states.async_set(CONNECTED, "on")
    await hass.async_block_till_done()
    store = setup.runtime_data.store
    await store.async_delete(store.records[0].id)
    set_number(hass, COUNTER, 5010)
    await unplug(hass, freezer)
    assert store.records == []


async def test_resumed_session_asks_for_a_new_end(hass, setup, freezer):
    await charge(hass, freezer, kwh=10)
    store = setup.runtime_data.store
    await store.async_update(store.records[0].id, {"start_pct": 20, "end_pct": 80})
    freezer.tick(60)
    hass.states.async_set(CONNECTED, "on")
    await hass.async_block_till_done()
    [r] = store.records
    assert (r.end, r.end_pct, r.start_pct) == (None, None, 20)


@pytest.fixture
async def logged(hass, setup, freezer):
    """One complete home charge of 36 kWh over 60 points."""
    await charge(hass, freezer, kwh=36)
    store = setup.runtime_data.store
    await store.async_update(
        store.records[0].id, {"km": 45000, "start_pct": 20, "end_pct": 80}
    )
    freezer.tick(timedelta(days=1))
    return setup.runtime_data


async def test_external_estimates(hass, logged):
    values = {"start": dt_util.utcnow(), "start_pct": 30, "end_pct": 70}
    assert await logged.async_add_external(values, force=False) == []
    e = logged.store.records[-1]
    assert (e.kind, e.energy_kwh) == ("external", pytest.approx(24))
    # Without recorded statistics the latest intensity is used.
    assert e.co2_g == pytest.approx(24000)
    assert e.estimated == {"energy_kwh", "co2_g"}
    assert e.cost_eur is None

    # Correcting the home charge changes the estimate that rests on it.
    home = logged.store.records[0]
    await logged.async_edit(home.id, {"start_pct": 40}, force=False)
    assert logged.store.get(e.id).energy_kwh == pytest.approx(36)

    await logged.async_edit(e.id, {"energy_kwh": 30.0, "co2_intensity": 500.0}, force=False)
    e = logged.store.get(e.id)
    assert (e.energy_kwh, e.co2_g, e.estimated) == (30, 15000, set())
    await logged.async_undo(e.id)
    assert logged.store.get(e.id).estimated == {"energy_kwh", "co2_g"}
    assert logged.store.get(e.id).energy_kwh == pytest.approx(36)


async def test_external_co2_uses_daily_average(hass, logged, recorder_mock):
    now = dt_util.utcnow()
    hour = now.replace(minute=0, second=0, microsecond=0)
    async_import_statistics(
        hass,
        {
            "has_sum": False, "mean_type": StatisticMeanType.ARITHMETIC, "name": None,
            "source": "recorder", "statistic_id": INTENSITY,
            "unit_class": None, "unit_of_measurement": "gCO2eq/kWh",
        },
        [{"start": hour, "mean": 700.0, "min": 700.0, "max": 700.0}],
    )
    await async_wait_recording_done(hass)
    await logged.async_add_external(
        {"start": now, "start_pct": 30, "end_pct": 70}, force=False
    )
    assert logged.store.records[-1].co2_intensity == pytest.approx(700)


async def test_external_problem_is_returned(hass, logged):
    values = {"start": dt_util.utcnow(), "start_pct": 70, "end_pct": 30}
    [problem] = await logged.async_add_external(values, force=False)
    assert problem.field == "end_pct"
    assert len(logged.store.records) == 1


async def test_listeners_hear_about_edits(hass, logged):
    heard = []
    remove = logged.add_listener(lambda: heard.append(1))
    await logged.async_edit(logged.store.records[0].id, {"notes": "x"}, force=False)
    assert heard
    remove()
    heard.clear()
    await logged.async_edit(logged.store.records[0].id, {"notes": "y"}, force=False)
    assert not heard


async def test_start_above_end_is_a_problem(hass, setup, freezer):
    await charge(hass, freezer)
    coordinator = setup.runtime_data
    [record] = coordinator.store.records
    assert await coordinator.async_edit(record.id, {"end_pct": 80}, False) == []
    assert await coordinator.async_edit(record.id, {"start_pct": 90}, False)
    assert coordinator.store.get(record.id).start_pct is None
    assert await coordinator.async_edit(record.id, {"notes": "x"}, False) == []


async def test_moving_an_external_charge_checks_its_km(hass, logged):
    coordinator = logged
    first = coordinator.store.records[0]
    start = first.start - timedelta(days=1)
    data = {"start": start, "km": first.km - 10, "start_pct": 20, "end_pct": 60}
    assert await coordinator.async_add_external(data, False) == []
    [external] = [r for r in coordinator.store.records if r.kind == "external"]
    later = coordinator.store.records[-1].start + timedelta(hours=5)
    assert await coordinator.async_edit(external.id, {"start": later}, False)


@pytest.mark.parametrize("while_open", [True, False])
async def test_replug_after_delete_starts_a_new_session(hass, setup, freezer, while_open):
    coordinator = setup.runtime_data
    if while_open:
        hass.states.async_set(CONNECTED, "on")
        set_number(hass, CAR, 4000)
        await hass.async_block_till_done()
        await coordinator.async_delete(coordinator.store.records[0].id)
        freezer.tick(3600)
        set_number(hass, COUNTER, 5005)
        await hass.async_block_till_done()
        await unplug(hass, freezer)
    else:
        await charge(hass, freezer)
        await coordinator.async_delete(coordinator.store.records[0].id)
    await charge(hass, freezer, kwh=20)
    [record] = coordinator.store.records
    assert record.energy_kwh == pytest.approx(20)


async def test_nothing_is_written_after_unload(hass, setup, freezer):
    coordinator = setup.runtime_data
    hass.states.async_set(CONNECTED, "on")
    await hass.async_block_till_done()
    write = coordinator.store.async_save
    scheduled = []

    async def slow_write():
        set_number(hass, COUNTER, 5000.5)
        await asyncio.sleep(0)
        await write()
        scheduled.append(coordinator.store._save_scheduled)

    with patch.object(coordinator.store, "async_save", slow_write):
        await hass.config_entries.async_unload(setup.entry_id)
    assert scheduled == [False]
    assert coordinator.store.records[0].energy_kwh == 0


@pytest.mark.parametrize("counter_follows", [True, False])
async def test_co2_follows_the_intensity_during_a_charge(hass, setup, freezer, counter_follows):
    """Four quarters of an hour, each with its own intensity and power."""
    quarters = [(1000, 4000), (600, 4000), (400, 2000), (800, 2000)]
    hass.states.async_set(CONNECTED, "on")
    total = 5000.0
    for intensity, watts in quarters:
        for entity, value in ((INTENSITY, intensity), (GRID, watts), (CAR, watts)):
            set_number(hass, entity, value)
        await hass.async_block_till_done()
        freezer.tick(900)
        total += watts / 4000
        if counter_follows:
            set_number(hass, COUNTER, total)
            await hass.async_block_till_done()
    set_number(hass, COUNTER, total)
    set_number(hass, CAR, 0)
    await hass.async_block_till_done()
    await unplug(hass, freezer)
    [record] = setup.runtime_data.store.records
    assert record.grid_kwh == pytest.approx(3)
    # 1 x 1000 + 1 x 600 + 0.5 x 400 + 0.5 x 800
    assert record.co2_g == pytest.approx(2200)


@pytest.mark.parametrize("restarted", [False, True])
async def test_charging_after_a_delete_is_logged_and_asked(hass, setup, phones, restarted):
    hass.states.async_set(CONNECTED, "on")
    await hass.async_block_till_done()
    store = setup.runtime_data.store
    await setup.runtime_data.async_delete(store.records[0].id)
    if restarted:
        assert await hass.config_entries.async_reload(setup.entry_id)
        await hass.async_block_till_done()
        store = setup.runtime_data.store
    assert store.records == []
    asked = len(phones["mobile_app_one"])
    set_number(hass, CAR, 4000)
    await hass.async_block_till_done()
    assert len(store.records) == 1
    assert len(phones["mobile_app_one"]) > asked


async def test_open_session_that_left_the_log_does_not_block_a_new_one(hass, setup):
    hass.states.async_set(CONNECTED, "on")
    await hass.async_block_till_done()
    store = setup.runtime_data.store
    # The tracker still holds the session, as after a delete in version 1.1.
    await store.async_delete(store.records[0].id)
    assert await hass.config_entries.async_reload(setup.entry_id)
    await hass.async_block_till_done()
    set_number(hass, CAR, 4000)
    await hass.async_block_till_done()
    assert len(setup.runtime_data.store.records) == 1


async def test_recent_power_is_an_average(hass, setup, freezer):
    async def put(solar, grid, car):
        for entity, value in ((PV, solar), (GRID, grid), (CAR, car)):
            hass.states.async_set(entity, str(value), {"unit_of_measurement": "W"})
        await hass.async_block_till_done()

    await put(1000, -400, 0)
    freezer.tick(1200)
    await put(4000, 1000, 4000)
    freezer.tick(180)
    assert setup.runtime_data.recent == {"solar_w": pytest.approx(1600), "house_w": pytest.approx(680)}


async def test_recent_power_without_a_grid_reading(hass, setup, freezer):
    hass.states.async_set(GRID, "unavailable")
    await hass.async_block_till_done()
    freezer.tick(1200)
    assert setup.runtime_data.recent is None
