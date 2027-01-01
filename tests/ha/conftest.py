import pytest

from custom_components.ev_charging_log import const
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service

CONNECTED = "binary_sensor.charger_car_connected"
CAR = "sensor.charger_power"
COUNTER = "sensor.charger_total_energy"
PV = "sensor.pv_power"
GRID = "sensor.grid_power"
INTENSITY = "sensor.grid_co2_intensity"


OPTIONS = {
    const.CONF_CONNECTED: CONNECTED,
    const.CONF_CAR_POWER: CAR,
    const.CONF_COUNTER: COUNTER,
    const.CONF_PV: PV,
    const.CONF_GRID: GRID,
    const.CONF_INTENSITY: INTENSITY,
    const.CONF_PHONES: [],
    const.CONF_POLICY: "house_first",
    const.CONF_SOLAR_CO2: 0,
}


@pytest.fixture(autouse=True)
def _custom_integrations(recorder_mock, enable_custom_integrations):
    """Let Home Assistant load the integration from custom_components."""


@pytest.fixture
def sensors(hass):
    """The six sensors: car unplugged, night, grid at 1000 g/kWh."""
    hass.states.async_set(CONNECTED, "off")
    for entity, value, unit in (
        (CAR, "0", "W"),
        (COUNTER, "5000.0", "kWh"),
        (PV, "0", "W"),
        (GRID, "500", "W"),
        (INTENSITY, "1000", "gCO2eq/kWh"),
    ):
        hass.states.async_set(entity, value, {"unit_of_measurement": unit})


@pytest.fixture
def phones(hass):
    """Two phones and one other notify action. Returns the calls of each phone."""
    async_mock_service(hass, "notify", "persistent_notification")
    return {
        name: async_mock_service(hass, "notify", name)
        for name in ("mobile_app_one", "mobile_app_two")
    }


@pytest.fixture
def entry(hass, sensors, phones):
    """A config entry with the default sensors and both phones, not set up."""
    entry = MockConfigEntry(
        domain=const.DOMAIN,
        title="EV Charging Log",
        options={**OPTIONS, const.CONF_PHONES: list(phones)},
    )
    entry.add_to_hass(hass)
    return entry


@pytest.fixture
async def setup(hass, entry):
    """The integration, set up and running."""
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry
