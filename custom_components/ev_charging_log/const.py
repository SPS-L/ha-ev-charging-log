"""Constants of the EV Charging Log integration."""

DOMAIN = "ev_charging_log"
SIGNAL_CHANGED = f"{DOMAIN}_changed"
PANEL_URL = "ev-charging"

CONF_CONNECTED = "connected"
CONF_CAR_POWER = "car_power"
CONF_COUNTER = "counter"
CONF_PV = "pv_power"
CONF_GRID = "grid_power"
CONF_INTENSITY = "co2_intensity"
CONF_PHONES = "phones"
CONF_POLICY = "policy"
CONF_SOLAR_CO2 = "solar_co2"
CONF_CAPACITY = "capacity_kwh"
CONF_MIN_POWER = "min_power_kw"
CONF_MAX_POWER = "max_power_kw"
CONF_GRID_PRICE_SENSOR = "grid_price_sensor"
CONF_SOLAR_PRICE_SENSOR = "solar_price_sensor"
CONF_PRICE_URL = "price_url"

# The screens of the settings.
UNIT_FIELDS = (CONF_CAR_POWER, CONF_COUNTER, CONF_PV, CONF_GRID, CONF_INTENSITY)
SENSOR_FIELDS = (CONF_CONNECTED, *UNIT_FIELDS)
CHARGING_FIELDS = (
    CONF_PHONES,
    CONF_POLICY,
    CONF_SOLAR_CO2,
    CONF_CAPACITY,
    CONF_MIN_POWER,
    CONF_MAX_POWER,
)
PRICE_SENSORS = (CONF_GRID_PRICE_SENSOR, CONF_SOLAR_PRICE_SENSOR)
PRICE_FIELDS = (CONF_PRICE_URL, *PRICE_SENSORS)

# Choice of the settings that follows the unit reported by the sensor.
AS_REPORTED = "as_reported"


def unit_key(field: str) -> str:
    """Return the option with the unit chosen for a sensor.

    The option is missing while the reported unit is used.
    """
    return f"{field}_unit"


# Shown in the settings as an example.
PRICE_EXAMPLE = "https://electricity-calculator.cy/api/getCurrentRate?tariffCode=01"
PRICE_UNITS = ("€/kWh", "EUR/kWh")

POLICIES = ["house_first", "proportional", "car_first"]

# Suggested in the setup form. The sensors differ in every home.
DEFAULTS = {
    CONF_PHONES: [],
    CONF_POLICY: "house_first",
    CONF_SOLAR_CO2: 0,
}
