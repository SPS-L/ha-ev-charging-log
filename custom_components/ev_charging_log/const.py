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
CONF_GRID_PRICE_SENSOR = "grid_price_sensor"
CONF_SOLAR_PRICE_SENSOR = "solar_price_sensor"
CONF_PRICE_URL = "price_url"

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
