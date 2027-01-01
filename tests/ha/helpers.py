"""Driving the fake charger."""

from .conftest import CAR, CONNECTED, COUNTER, GRID, PV


def set_number(hass, entity, value):
    old = hass.states.get(entity)
    unit = old.attributes.get("unit_of_measurement") if old else None
    hass.states.async_set(entity, str(value), {"unit_of_measurement": unit} if unit else {})


async def unplug(hass, freezer):
    freezer.tick(60)
    hass.states.async_set(CONNECTED, "off")
    await hass.async_block_till_done()


async def charge(hass, freezer, kwh=10, grid=4000, pv=0):
    """Plug in, charge for an hour at 4 kW, unplug."""
    start = float(hass.states.get(COUNTER).state)
    hass.states.async_set(CONNECTED, "on")
    for entity, value in ((GRID, grid), (PV, pv), (CAR, 4000)):
        set_number(hass, entity, value)
    await hass.async_block_till_done()
    freezer.tick(3600)
    set_number(hass, COUNTER, start + kwh)
    set_number(hass, CAR, 0)
    await hass.async_block_till_done()
    await unplug(hass, freezer)
