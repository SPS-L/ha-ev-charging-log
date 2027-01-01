import json
from pathlib import Path

import pytest

from custom_components.ev_charging_log import const
from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType

from .conftest import CAR, COUNTER, GRID, OPTIONS, PV
from .helpers import STEPS, answer


async def start(hass):
    return await hass.config_entries.flow.async_init(
        const.DOMAIN, context={"source": SOURCE_USER}
    )


def suggested(result):
    return {
        str(k): k.description["suggested_value"]
        for k in result["data_schema"].schema
        if k.description and "suggested_value" in k.description
    }


def phone_options(result):
    [selector] = [v for k, v in result["data_schema"].schema.items() if k == const.CONF_PHONES]
    return [o["value"] for o in selector.config["options"]]


async def change(hass, entry, step):
    """Open one of the screens behind the gear button."""
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.MENU
    assert list(result["menu_options"]) == ["sensors", "charging", "price"]
    return await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": step}
    )


async def test_first_form_suggests_no_sensors(hass, sensors):
    result = await start(hass)
    assert result["type"] is FlowResultType.FORM and not result["errors"]
    assert suggested(result) == {}


async def test_settings_are_suggested(hass, sensors):
    result = await answer(hass.config_entries.flow, await start(hass), OPTIONS, "charging")
    assert suggested(result) == {
        const.CONF_PHONES: [],
        const.CONF_POLICY: "house_first",
        const.CONF_SOLAR_CO2: 0,
    }


async def test_creates_entry(hass, sensors, phones):
    data = {**OPTIONS, const.CONF_PHONES: ["mobile_app_one"]}
    result = await answer(hass.config_entries.flow, await start(hass), data)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    [entry] = hass.config_entries.async_entries(const.DOMAIN)
    assert dict(entry.options) == data
    assert entry.state is ConfigEntryState.LOADED


@pytest.mark.parametrize(
    "field,entity,error",
    [
        (const.CONF_COUNTER, "sensor.in_kw", "wrong_unit"),
        (const.CONF_CAR_POWER, "sensor.in_wh", "wrong_unit"),
        (const.CONF_GRID, "sensor.nowhere", "not_found"),
        (const.CONF_INTENSITY, "sensor.in_wh", "wrong_unit"),
    ],
)
async def test_wrong_sensor_is_rejected(hass, sensors, field, entity, error):
    hass.states.async_set("sensor.in_wh", "5", {"unit_of_measurement": "Wh"})
    hass.states.async_set("sensor.in_kw", "5", {"unit_of_measurement": "kW"})
    result = await answer(hass.config_entries.flow, await start(hass), {**OPTIONS, field: entity})
    assert result["step_id"] == "user"
    assert result["errors"] == {field: error}
    assert suggested(result)[field] == entity


async def test_unavailable_sensor_is_accepted(hass, sensors):
    hass.states.async_set(PV, "unavailable")
    flows = hass.config_entries.flow
    result = await answer(flows, await start(hass), OPTIONS, "units")
    assert result["description_placeholders"]["pv_power_reading"] == "not available now"
    assert (await answer(flows, result, OPTIONS))["type"] is FlowResultType.CREATE_ENTRY


@pytest.mark.parametrize(
    "entity,value,unit,name,text",
    [
        (CAR, "3.6", "kW", "car_power", "3.6 kW, read as 3600 W"),
        (COUNTER, "5061070", "Wh", "counter", "5061070 Wh, read as 5061.07 kWh"),
        (PV, "463", "W", "pv_power", "463 W"),
        (GRID, "2.1", "kW", "grid_power", "2.1 kW, read as 2100 W (taking from the grid)"),
        (GRID, "-50", "W", "grid_power", "-50 W (giving to the grid)"),
        (GRID, "5", None, "grid_power", "5 without a unit"),
    ],
)
async def test_readings_are_shown(hass, sensors, entity, value, unit, name, text):
    hass.states.async_set(entity, value, {"unit_of_measurement": unit} if unit else {})
    result = await answer(hass.config_entries.flow, await start(hass), OPTIONS, "units")
    assert result["description_placeholders"][f"{name}_reading"] == text


@pytest.mark.parametrize("unit", [None, "watts"])
async def test_unit_must_be_chosen_when_it_is_not_known(hass, sensors, unit):
    hass.states.async_set(PV, "4", {"unit_of_measurement": unit} if unit else {})
    flows = hass.config_entries.flow
    result = await answer(flows, await start(hass), OPTIONS)
    key = const.unit_key(const.CONF_PV)
    assert result["errors"] == {key: "choose_unit"}
    result = await answer(flows, result, {**OPTIONS, key: "kW"})
    assert result["options"] == {**OPTIONS, key: "kW"}


async def test_sensors_can_be_changed(hass, setup):
    hass.states.async_set("sensor.other_pv", "0", {"unit_of_measurement": "kW"})
    flows = hass.config_entries.options
    result = await change(hass, setup, "sensors")
    assert suggested(result)[const.CONF_PV] == PV
    before, options = setup.runtime_data, dict(setup.options)
    result = await answer(flows, result, {**options, const.CONF_PV: "sensor.other_pv"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert dict(setup.options) == {**options, const.CONF_PV: "sensor.other_pv"}
    assert setup.state is ConfigEntryState.LOADED
    assert setup.runtime_data is not before


async def test_chosen_unit_stays_until_its_sensor_changes(hass, setup):
    hass.states.async_set("sensor.other_pv", "0", {"unit_of_measurement": "W"})
    flows, key = hass.config_entries.options, const.unit_key(const.CONF_PV)
    result = await change(hass, setup, "sensors")
    await answer(flows, result, {**setup.options, key: "kW"})
    await hass.async_block_till_done()
    assert setup.options[key] == "kW"
    result = await answer(flows, await change(hass, setup, "sensors"), setup.options, "units")
    assert suggested(result)[key] == "kW"
    result = await change(hass, setup, "sensors")
    data = {**setup.options, const.CONF_PV: "sensor.other_pv"}
    result = await answer(flows, result, data, "units")
    assert suggested(result)[key] == const.AS_REPORTED


async def test_optional_setting_can_be_removed(hass, setup):
    flows = hass.config_entries.options
    options = dict(setup.options)
    await answer(flows, await change(hass, setup, "charging"), {**options, "capacity_kwh": 50})
    await hass.async_block_till_done()
    assert setup.options["capacity_kwh"] == 50
    await answer(flows, await change(hass, setup, "charging"), options)
    await hass.async_block_till_done()
    assert dict(setup.options) == options


async def test_price_sensor_without_a_unit(hass, setup):
    hass.states.async_set("sensor.price", "30", {})
    flows = hass.config_entries.options
    data = {const.CONF_GRID_PRICE_SENSOR: "sensor.price"}
    result = await answer(flows, await change(hass, setup, "price"), data)
    key = const.unit_key(const.CONF_GRID_PRICE_SENSOR)
    assert result["errors"] == {key: "choose_unit"}
    assert [str(k) for k in result["data_schema"].schema] == [key]
    result = await answer(flows, result, {key: "cent/kWh"})
    assert result["data"] == {**setup.options, **data, key: "cent/kWh"}


async def test_phones_list_only_mobile_apps(hass, sensors, phones):
    result = await answer(hass.config_entries.flow, await start(hass), OPTIONS, "charging")
    assert phone_options(result) == ["mobile_app_one", "mobile_app_two"]


async def test_chosen_phone_stays_listed_when_it_is_gone(hass, setup):
    hass.services.async_remove("notify", "mobile_app_two")
    assert "mobile_app_two" in phone_options(await change(hass, setup, "charging"))


def test_every_field_is_labelled_and_explained():
    folder = Path(const.__file__).parent
    strings = json.loads((folder / "strings.json").read_text())
    assert strings == json.loads((folder / "translations/en.json").read_text())
    setup, options = strings["config"]["step"], strings["options"]["step"]
    for step, fields in STEPS.items():
        texts = setup["user"] if step == "sensors" else setup[step]
        assert texts["title"] and texts["description"]
        assert set(texts["data"]) == set(texts["data_description"]) == set(fields)
        if step != "user":
            assert options[step] == texts
    assert set(options["init"]["menu_options"]) == {"sensors", "charging", "price"}
    assert strings["config"]["error"] == strings["options"]["error"]


@pytest.mark.parametrize("address", ["prices.example", "ftp://prices.example/x", "https://"])
async def test_price_address_must_be_a_web_address(hass, sensors, address):
    data = {**OPTIONS, const.CONF_PRICE_URL: address}
    result = await answer(hass.config_entries.flow, await start(hass), data)
    assert result["errors"] == {const.CONF_PRICE_URL: "wrong_url"}


async def test_powers_of_the_charger(hass, setup):
    flows = hass.config_entries.options
    form = await change(hass, setup, "charging")
    wrong = {**setup.options, const.CONF_MIN_POWER: 11, const.CONF_MAX_POWER: 3.6}
    result = await answer(flows, form, wrong)
    assert result["errors"] == {const.CONF_MAX_POWER: "max_below_min"}
    await answer(flows, result, {**wrong, const.CONF_MIN_POWER: 3.6, const.CONF_MAX_POWER: 11})
    await hass.async_block_till_done()
    assert (setup.options[const.CONF_MIN_POWER], setup.options[const.CONF_MAX_POWER]) == (3.6, 11)
