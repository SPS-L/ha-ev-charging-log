from datetime import date, timedelta

import pytest

from custom_components.ev_charging_log.core.models import MISSING_EXTERNAL, Price
from custom_components.ev_charging_log.store import LogStore

from ..core.samples import A, B, external, home


@pytest.fixture
async def store(hass):
    store = LogStore(hass)
    await store.async_load()
    for r in (A, B):
        store.put(type(r).from_json(r.to_json()))
    return store


async def reloaded(hass):
    store = LogStore(hass)
    await store.async_load()
    return store


async def test_edit_keeps_original_and_can_be_undone(hass, store):
    await store.async_update("B", {"km": 54210})
    await store.async_update("B", {"km": 45210})
    assert store.get("B").km == 45210
    assert store.get("B").original == {"km": 45200}
    store = await reloaded(hass)
    assert store.get("B").original == {"km": 45200}
    await store.async_undo("B")
    assert store.get("B").km == 45200
    assert store.get("B").original == {}


async def test_filling_in_a_missing_value_is_not_an_edit(store):
    store.put(home("C", 6, None, None, None))
    assert await store.async_update("C", {"km": 45400, "start_pct": 50}) == []
    assert store.get("C").original == {}


async def test_problem_blocks_save_until_forced(hass, store):
    [problem] = await store.async_update("B", {"km": 44000})
    assert problem.field == "km"
    assert store.get("B").km == 45200
    assert await store.async_update("B", {"km": 44000}, force=True) == []
    assert (await reloaded(hass)).get("B").km == 44000


async def test_next_record_is_checked_too(store):
    [problem] = await store.async_update("A", {"km": 46000})
    assert problem.message == "km 46000 is above the next 45200"


async def test_km_is_checked_past_records_without_km(store):
    store.put(external("E", 4, 30, 70))
    store.put(home("C", 6, None, 50, None))
    [problem] = await store.async_update("C", {"km": 45100})
    assert problem.message == "km 45100 is below the previous 45200"


async def test_measured_fields_are_locked(store):
    store.put(external("E", 2, 30, 70))
    with pytest.raises(ValueError):
        await store.async_update("A", {"energy_kwh": 1}, force=True)
    await store.async_update("E", {"energy_kwh": 21.0})
    assert store.get("E").energy_kwh == 21


async def test_external_start_survives_undo(hass, store):
    e = external("E", 2, 30, 70)
    store.put(e)
    before = e.start
    await store.async_update("E", {"start": before - timedelta(hours=5)})
    store = await reloaded(hass)
    await store.async_undo("E")
    assert store.get("E").start == before


async def test_delete(hass, store):
    await store.async_delete("A")
    assert [r.id for r in (await reloaded(hass)).records] == ["B"]
    with pytest.raises(KeyError):
        await store.async_delete("A")


async def test_dismiss(hass, store):
    await store.async_dismiss("B", MISSING_EXTERNAL)
    assert (await reloaded(hass)).get("B").dismissed == {MISSING_EXTERNAL}


async def test_no_price_until_one_is_set(hass):
    assert (await reloaded(hass)).prices == []


async def test_prices_are_kept_in_order(hass, store):
    late, early = Price(date(2027, 2, 1), 0.3, 0), Price(date(2026, 1, 1), 0.2, 0)
    await store.async_set_prices([late, early])
    assert (await reloaded(hass)).prices == [early, late]
