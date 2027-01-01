from datetime import date

import pytest

from custom_components.ev_charging_log import const
from custom_components.ev_charging_log.core.models import Price

from .conftest import CAR, COUNTER, GRID, INTENSITY, PV
from .helpers import charge

UNITS = {CAR: "kW", GRID: "kW", PV: "MW", COUNTER: "Wh", INTENSITY: "kg/kWh"}
SCALE = {CAR: 1000, GRID: 1000, PV: 1e6, COUNTER: 0.001, INTENSITY: 1000}


def scaled(hass, units):
    """Let the sensors report the usual values in other units."""
    for entity, unit in units.items():
        value = float(hass.states.get(entity).state) / SCALE[entity]
        hass.states.async_set(entity, str(value), {"unit_of_measurement": unit} if unit else {})


async def start(hass, entry, **options):
    hass.config_entries.async_update_entry(entry, options={**entry.options, **options})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry.runtime_data


def check(coordinator):
    [record] = coordinator.store.records
    assert record.energy_kwh == pytest.approx(10)
    assert record.solar_kwh == pytest.approx(5)
    assert record.grid_kwh == pytest.approx(5)
    assert record.co2_g == pytest.approx(5000)


async def test_reported_units_are_converted(hass, entry, freezer):
    scaled(hass, UNITS)
    coordinator = await start(hass, entry)
    await charge(hass, freezer, kwh=10_000, car=4, grid=2, pv=0.002)
    check(coordinator)


async def test_chosen_units_are_used_for_sensors_without_one(hass, entry, freezer):
    scaled(hass, dict.fromkeys(UNITS))
    chosen = {
        const.unit_key(const.CONF_CAR_POWER): "kW",
        const.unit_key(const.CONF_GRID): "kW",
        const.unit_key(const.CONF_PV): "kW",
        const.unit_key(const.CONF_COUNTER): "Wh",
        const.unit_key(const.CONF_INTENSITY): "kg/kWh",
    }
    coordinator = await start(hass, entry, **chosen)
    await charge(hass, freezer, kwh=10_000, car=4, grid=2, pv=2)
    check(coordinator)


async def test_sensor_without_any_unit_is_not_guessed(hass, entry, freezer, caplog):
    scaled(hass, {COUNTER: None})
    coordinator = await start(hass, entry)
    await charge(hass, freezer, kwh=10)
    assert not any(r.energy_kwh for r in coordinator.store.records)
    assert caplog.text.count(f"{COUNTER} has no usable unit") == 1


async def test_changed_display_unit_does_not_add_energy(hass, setup, freezer):
    coordinator = setup.runtime_data
    hass.states.async_set("binary_sensor.charger_car_connected", "on")
    await hass.async_block_till_done()
    freezer.tick(60)
    hass.states.async_set(COUNTER, "5000000", {"unit_of_measurement": "Wh"})
    await hass.async_block_till_done()
    assert coordinator.store.records[-1].energy_kwh == 0


async def test_newly_chosen_counter_unit_does_not_add_energy(hass, setup, freezer):
    hass.states.async_set("binary_sensor.charger_car_connected", "on")
    await hass.async_block_till_done()
    key = const.unit_key(const.CONF_COUNTER)
    freezer.tick(3600 * 1000)
    await hass.config_entries.async_unload(setup.entry_id)
    await start(hass, setup, **{key: "Wh"})
    record = setup.runtime_data.store.records[-1]
    assert record.energy_kwh == 0 and "counter_reset" not in record.flags


async def test_price_sensor_in_cents(hass, entry, freezer):
    hass.states.async_set("sensor.price", "30", {"unit_of_measurement": "ct/kWh"})
    hass.states.async_set("sensor.solar_price", "100", {"unit_of_measurement": "EUR/MWh"})
    coordinator = await start(
        hass,
        entry,
        grid_price_sensor="sensor.price",
        solar_price_sensor="sensor.solar_price",
    )
    await coordinator.async_set_prices([Price(date(2020, 1, 1), 9, 9)])
    await charge(hass, freezer, kwh=10, grid=2000, pv=2000)
    [record] = coordinator.store.records
    assert record.sensor_cost_eur == pytest.approx(5 * 0.3 + 5 * 0.1)


async def test_page_gets_the_scale_of_the_charging_power(hass, entry, hass_ws_client):
    scaled(hass, {CAR: "kW"})
    await start(hass, entry)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "ev_charging_log/overview", "view": "month"})
    assert (await client.receive_json())["result"]["now"]["watts_per_unit"] == 1000
