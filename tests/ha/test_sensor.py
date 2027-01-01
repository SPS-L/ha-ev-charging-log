import json
from pathlib import Path

import pytest

from custom_components.ev_charging_log import const, sensor
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from ..core.samples import A, B, C
from .conftest import CONNECTED, COUNTER
from .helpers import set_number
from .test_websocket import fill


@pytest.fixture
def value(hass, setup, freezer):
    freezer.move_to("2027-01-15 12:00:00+00:00")
    registry = er.async_get(hass)

    def read(key):
        return hass.states.get(
            registry.async_get_entity_id("sensor", const.DOMAIN, f"{const.DOMAIN}_{key}")
        ).state

    return read


async def test_sensors_unknown_without_data(value):
    for s in sensor.SENSORS:
        expected = "0" if s.key == "missing_entries" else "unknown"
        assert value(s.key) == expected, s.key


async def test_sensors_follow_edit(hass, setup, value):
    coordinator = setup.runtime_data
    fill(coordinator, A, B, C)
    await hass.async_block_till_done()
    assert float(value("kwh_per_100km_month")) == pytest.approx(10.5)
    assert float(value("co2_per_100km_lifetime")) == pytest.approx(8250)
    assert float(value("solar_share_month")) == pytest.approx(40)
    assert value("missing_entries") == "1"
    await coordinator.async_edit("C", {"km": 45800}, force=False)
    await hass.async_block_till_done()
    assert float(value("kwh_per_100km_month")) == pytest.approx(5.25)


async def test_month_sensor_empties_in_a_new_month(hass, setup, value, freezer):
    fill(setup.runtime_data, A, B, C)
    freezer.move_to("2027-02-01 08:00:10+00:00")
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert value("kwh_per_100km_month") == "unknown"
    assert float(value("kwh_per_100km_lifetime")) == pytest.approx(10.5)


async def test_current_session(hass, setup, value):
    hass.states.async_set(CONNECTED, "on")
    set_number(hass, COUNTER, 5004)
    await hass.async_block_till_done()
    assert float(value("session_energy")) == pytest.approx(4)
    hass.states.async_set(CONNECTED, "off")
    await hass.async_block_till_done()
    assert value("session_energy") == "unknown"


def test_every_sensor_has_a_name():
    strings = json.loads((Path(const.__file__).parent / "strings.json").read_text())
    assert set(strings["entity"]["sensor"]) == {s.key for s in sensor.SENSORS}
