from datetime import date, timedelta

import pytest

from custom_components.ev_charging_log import const
from custom_components.ev_charging_log.core.models import Price
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from .conftest import CONNECTED, COUNTER
from .helpers import set_number

URL = "https://prices.example/api/getCurrentRate?tariffCode=01"
OLD = Price(date(2026, 1, 1), 0.3, 0.05)


def answer(total, unit="€/kWh"):
    return {"measurement": unit, "total": total, "breakdown": {}}


async def wait(hass, freezer=None, **delta):
    if freezer:
        freezer.tick(timedelta(**delta))
        async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)


def issue(hass):
    return ir.async_get(hass).async_get_issue(const.DOMAIN, "price_update_failed")


@pytest.fixture
async def coordinator(hass, entry, freezer):
    """Running with a price address, and no car connected."""
    freezer.move_to("2027-01-15 20:00:00+00:00")
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, const.CONF_PRICE_URL: URL}
    )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await wait(hass)
    return entry.runtime_data


def reply(aioclient_mock, **values):
    aioclient_mock.clear_requests()
    aioclient_mock.get(URL, **values)


async def plug_in(hass):
    hass.states.async_set(CONNECTED, "on")
    await wait(hass)


async def charge(hass, freezer):
    """Start a charge, and end it a few hours later."""
    await plug_in(hass)
    freezer.tick(timedelta(hours=3))
    set_number(hass, COUNTER, float(hass.states.get(COUNTER).state) + 10)
    hass.states.async_set(CONNECTED, "off")
    await wait(hass)


async def test_price_is_read_once_at_the_start_of_a_charge(hass, coordinator, freezer, aioclient_mock):
    reply(aioclient_mock, json=answer(0.335775))
    await wait(hass, freezer, hours=30)
    assert aioclient_mock.call_count == 0
    await plug_in(hass)
    assert coordinator.store.prices == [Price(date(2027, 1, 16), 0.335775, 0.0)]
    for _ in range(5):
        await wait(hass, freezer, hours=5)
    assert aioclient_mock.call_count == 1


async def test_short_interruption_does_not_read_again(hass, coordinator, freezer, aioclient_mock):
    reply(aioclient_mock, json=answer(0.3))
    await charge(hass, freezer)
    await wait(hass, freezer, minutes=2)
    await plug_in(hass)
    assert aioclient_mock.call_count == 1


async def test_restart_during_a_charge_does_not_read_again(hass, entry, coordinator, aioclient_mock):
    reply(aioclient_mock, json=answer(0.3))
    await plug_in(hass)
    await hass.config_entries.async_reload(entry.entry_id)
    await wait(hass)
    assert aioclient_mock.call_count == 1


async def test_changed_price_is_added_and_keeps_the_solar_price(hass, coordinator, freezer, aioclient_mock):
    later = Price(date(2027, 6, 1), 0.5, 0)
    await coordinator.async_set_prices([OLD, later])
    reply(aioclient_mock, json=answer(0.3))
    await charge(hass, freezer)
    assert coordinator.store.prices == [OLD, later]
    freezer.move_to("2027-02-03 20:00:00+00:00")
    reply(aioclient_mock, json=answer(0.32))
    await charge(hass, freezer)
    assert coordinator.store.prices == [OLD, Price(date(2027, 2, 3), 0.32, 0.05), later]


async def test_price_found_after_midnight_applies_to_its_charge(hass, coordinator, freezer, aioclient_mock):
    # 23:55 local time.
    freezer.move_to("2027-01-16 07:55:00+00:00")
    reply(aioclient_mock, exc=TimeoutError())
    await plug_in(hass)
    reply(aioclient_mock, json=answer(0.32))
    await wait(hass, freezer, minutes=11)
    assert coordinator.store.prices == [Price(date(2027, 1, 15), 0.32, 0.0)]


@pytest.mark.parametrize(
    "bad",
    [
        {"status": 503, "json": {"error": "No tariff data"}},
        {"exc": TimeoutError()},
        {"text": "<html>Maintenance</html>"},
        {"json": []},
        {"json": {"error": "x"}},
        {"json": answer("0.3")},
        {"json": answer(True)},
        {"json": answer(0)},
        {"json": answer(-0.3)},
        {"json": answer(33.5)},
        {"json": answer(0.3, "c/kWh")},
        {"text": '{"measurement": "€/kWh", "total": NaN}'},
    ],
)
async def test_failure_keeps_the_price_and_raises_a_message(hass, coordinator, freezer, aioclient_mock, bad):
    await coordinator.async_set_prices([OLD])
    reply(aioclient_mock, **bad)
    await plug_in(hass)
    assert issue(hass) is None and coordinator.price_problem is None
    await wait(hass, freezer, minutes=11)
    assert issue(hass).translation_placeholders["reason"] == coordinator.price_problem
    assert issue(hass).is_persistent
    for _ in range(3):
        await wait(hass, freezer, hours=5)
    assert aioclient_mock.call_count == 2
    assert coordinator.store.prices == [OLD]
    hass.states.async_set(CONNECTED, "off")
    reply(aioclient_mock, json=answer(0.31))
    await wait(hass, freezer, hours=1)
    await plug_in(hass)
    assert issue(hass) is None and coordinator.price_problem is None
    assert coordinator.store.prices[-1].grid_eur == 0.31


async def test_message_survives_a_reload_but_not_the_address(hass, entry, coordinator, freezer, aioclient_mock):
    reply(aioclient_mock, exc=TimeoutError())
    await plug_in(hass)
    await wait(hass, freezer, minutes=11)
    await hass.config_entries.async_reload(entry.entry_id)
    await wait(hass)
    assert entry.runtime_data.price_problem
    options = {k: v for k, v in entry.options.items() if k != const.CONF_PRICE_URL}
    hass.config_entries.async_update_entry(entry, options=options)
    await hass.config_entries.async_reload(entry.entry_id)
    await wait(hass)
    assert issue(hass) is None


async def test_typed_prices_stay_as_they_are_without_an_address(hass, setup, aioclient_mock):
    await setup.runtime_data.async_set_prices([OLD])
    await plug_in(hass)
    assert setup.runtime_data.store.prices == [OLD]
    assert aioclient_mock.call_count == 0


async def test_page_gets_the_problem(hass, coordinator, freezer, aioclient_mock, hass_ws_client):
    reply(aioclient_mock, exc=TimeoutError())
    await plug_in(hass)
    await wait(hass, freezer, minutes=11)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "ev_charging_log/overview", "view": "month"})
    assert (await client.receive_json())["result"]["price_problem"]
