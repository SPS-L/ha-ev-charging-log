"""Driving the fake charger."""

from custom_components.ev_charging_log import const
from homeassistant.data_entry_flow import FlowResultType

from .conftest import CAR, CONNECTED, COUNTER, GRID, PV


def set_number(hass, entity, value):
    old = hass.states.get(entity)
    unit = old.attributes.get("unit_of_measurement") if old else None
    hass.states.async_set(entity, str(value), {"unit_of_measurement": unit} if unit else {})


async def unplug(hass, freezer):
    freezer.tick(60)
    hass.states.async_set(CONNECTED, "off")
    await hass.async_block_till_done()


async def charge(hass, freezer, kwh=10, grid=4000, pv=0, car=4000):
    """Plug in, charge for an hour at 4 kW, unplug."""
    start = float(hass.states.get(COUNTER).state)
    hass.states.async_set(CONNECTED, "on")
    for entity, value in ((GRID, grid), (PV, pv), (CAR, car)):
        set_number(hass, entity, value)
    await hass.async_block_till_done()
    freezer.tick(3600)
    set_number(hass, COUNTER, start + kwh)
    set_number(hass, CAR, 0)
    await hass.async_block_till_done()
    await unplug(hass, freezer)


STEPS = {
    "user": const.SENSOR_FIELDS,
    "sensors": const.SENSOR_FIELDS,
    "units": tuple(map(const.unit_key, const.UNIT_FIELDS)),
    "charging": const.CHARGING_FIELDS,
    "price": const.PRICE_FIELDS,
    "price_units": tuple(map(const.unit_key, const.PRICE_SENSORS)),
}


async def answer(flows, result, data, until=None):
    """Fill in the steps of a flow until it ends, has an error or reaches a step."""
    while result["type"] is FlowResultType.FORM and result["step_id"] != until:
        offered = {str(key) for key in result["data_schema"].schema}
        values = {k: v for k, v in data.items() if k in STEPS[result["step_id"]] and k in offered}
        result = await flows.async_configure(result["flow_id"], values)
        if result.get("errors"):
            break
    return result
