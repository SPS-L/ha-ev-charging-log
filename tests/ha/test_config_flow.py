import json
from pathlib import Path

import pytest

from custom_components.ev_charging_log import const
from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType

from .conftest import OPTIONS, PV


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


async def test_form_suggests_settings_but_no_sensors(hass, sensors):
    result = await start(hass)
    assert result["type"] is FlowResultType.FORM and not result["errors"]
    assert suggested(result) == {
        const.CONF_PHONES: [],
        const.CONF_POLICY: "house_first",
        const.CONF_SOLAR_CO2: 0,
    }


async def test_creates_entry(hass, sensors, phones):
    result = await start(hass)
    data = {**OPTIONS, const.CONF_PHONES: ["mobile_app_one"]}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], data)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    [entry] = hass.config_entries.async_entries(const.DOMAIN)
    assert dict(entry.options) == data
    assert entry.state is ConfigEntryState.LOADED


@pytest.mark.parametrize(
    "field,entity,error",
    [
        (const.CONF_COUNTER, "sensor.in_wh", "wrong_unit"),
        (const.CONF_GRID, "sensor.nowhere", "not_found"),
        (const.CONF_INTENSITY, "sensor.in_wh", "wrong_unit"),
    ],
)
async def test_wrong_sensor_is_rejected(hass, sensors, field, entity, error):
    hass.states.async_set("sensor.in_wh", "5", {"unit_of_measurement": "Wh"})
    result = await start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**OPTIONS, field: entity}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {field: error}
    assert suggested(result)[field] == entity


async def test_unavailable_sensor_is_accepted(hass, sensors):
    hass.states.async_set(PV, "unavailable")
    result = await start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], OPTIONS)
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_options_can_be_changed(hass, setup):
    hass.states.async_set("sensor.other_pv", "0", {"unit_of_measurement": "W"})
    result = await hass.config_entries.options.async_init(setup.entry_id)
    assert suggested(result)[const.CONF_PV] == PV
    before = setup.runtime_data
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {**setup.options, const.CONF_PV: "sensor.other_pv"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert setup.options[const.CONF_PV] == "sensor.other_pv"
    assert setup.state is ConfigEntryState.LOADED
    assert setup.runtime_data is not before


async def test_phones_list_only_mobile_apps(hass, sensors, phones):
    assert phone_options(await start(hass)) == ["mobile_app_one", "mobile_app_two"]


async def test_chosen_phone_stays_listed_when_it_is_gone(hass, setup):
    hass.services.async_remove("notify", "mobile_app_two")
    result = await hass.config_entries.options.async_init(setup.entry_id)
    assert "mobile_app_two" in phone_options(result)


def test_every_field_has_a_label():
    folder = Path(const.__file__).parent
    strings = json.loads((folder / "strings.json").read_text())
    assert strings == json.loads((folder / "translations/en.json").read_text())
    fields = {v for k, v in vars(const).items() if k.startswith("CONF_")}
    assert set(strings["config"]["step"]["user"]["data"]) == fields
    assert set(strings["options"]["step"]["init"]["data"]) == fields


@pytest.mark.parametrize("address", ["prices.example", "ftp://prices.example/x", "https://"])
async def test_price_address_must_be_a_web_address(hass, sensors, address):
    result = await start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**OPTIONS, const.CONF_PRICE_URL: address}
    )
    assert result["errors"] == {const.CONF_PRICE_URL: "wrong_url"}
