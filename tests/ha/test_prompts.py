from datetime import timedelta

import pytest

from homeassistant.exceptions import HomeAssistantError
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from .conftest import CONNECTED
from .helpers import charge, unplug
from .test_coordinator import reload


@pytest.fixture
async def plugged(hass, setup):
    """A session that has just started. Returns its record id."""
    hass.states.async_set(CONNECTED, "on")
    await hass.async_block_till_done()
    return setup.runtime_data.store.records[0].id


async def reply(hass, action, text):
    hass.bus.async_fire(
        "mobile_app_notification_action", {"action": action, "reply_text": text}
    )
    await hass.async_block_till_done()


async def later(hass, freezer, **delta):
    freezer.tick(timedelta(**delta))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


def messages(calls):
    return [c.data["message"] for c in calls]


def cleared(calls):
    return [c.data["data"]["tag"] for c in calls if c.data["message"] == "clear_notification"]


async def test_start_request(hass, plugged, phones):
    for calls in phones.values():
        [call] = calls
        data = call.data["data"]
        assert "45210 34" in call.data["message"]
        assert data["tag"] == f"evlog_start_{plugged}"
        assert data["clickAction"] == data["url"] == "/ev-charging"
        [action] = data["actions"]
        assert action["action"] == f"EVLOG_START_{plugged}"
        assert action["behavior"] == "textInput"


async def test_valid_reply_is_saved_and_cleared(hass, setup, plugged, phones):
    await reply(hass, f"EVLOG_START_{plugged}", "45210 34")
    r = setup.runtime_data.store.get(plugged)
    assert (r.km, r.start_pct) == (45210, 34)
    for calls in phones.values():
        assert cleared(calls) == [f"evlog_start_{plugged}"]


async def test_end_reply(hass, setup, phones, freezer):
    await charge(hass, freezer)
    [r] = setup.runtime_data.store.records
    assert "battery %, e.g. 80" in messages(phones["mobile_app_one"])[-1]
    await reply(hass, f"EVLOG_END_{r.id}", "80")
    assert setup.runtime_data.store.get(r.id).end_pct == 80


async def test_bad_reply_explains_and_asks_again(hass, setup, phones, freezer):
    await charge(hass, freezer)
    store = setup.runtime_data.store
    await store.async_update(store.records[0].id, {"km": 45000})
    freezer.tick(3600)
    hass.states.async_set(CONNECTED, "on")
    await hass.async_block_till_done()
    new = store.records[-1].id
    await reply(hass, f"EVLOG_START_{new}", "44000 34")
    assert (store.get(new).km, store.get(new).start_pct) == (None, None)
    last = phones["mobile_app_two"][-1]
    assert "below the previous 45000" in last.data["message"]
    assert last.data["data"]["actions"][0]["action"] == f"EVLOG_START_{new}"
    await reply(hass, f"EVLOG_START_{new}", "nonsense")
    assert "45210 34" in messages(phones["mobile_app_one"])[-1]
    await reply(hass, f"EVLOG_START_{new}", "45300 34")
    assert store.get(new).km == 45300


async def test_late_reply_does_not_overwrite(hass, setup, plugged):
    coordinator = setup.runtime_data
    await coordinator.async_edit(plugged, {"km": 45000, "start_pct": 30}, force=False)
    await reply(hass, f"EVLOG_START_{plugged}", "45210 34")
    assert coordinator.store.get(plugged).km == 45000
    await coordinator.async_delete(plugged)
    await reply(hass, f"EVLOG_START_{plugged}", "45210 34")
    assert coordinator.store.records == []


async def test_reply_keeps_a_value_typed_on_the_dashboard(hass, setup, plugged):
    await setup.runtime_data.async_edit(plugged, {"km": 45000}, force=False)
    await reply(hass, f"EVLOG_START_{plugged}", "45210 34")
    r = setup.runtime_data.store.get(plugged)
    assert (r.km, r.start_pct) == (45000, 34)


async def test_filling_in_on_the_dashboard_clears_the_request(hass, setup, plugged, phones):
    await setup.runtime_data.async_edit(plugged, {"km": 45000, "start_pct": 30}, force=False)
    await hass.async_block_till_done()
    assert cleared(phones["mobile_app_one"]) == [f"evlog_start_{plugged}"]


async def test_end_request_withdrawn_on_replug(hass, setup, phones, freezer):
    await charge(hass, freezer)
    [r] = setup.runtime_data.store.records
    freezer.tick(60)
    hass.states.async_set(CONNECTED, "on")
    await hass.async_block_till_done()
    assert cleared(phones["mobile_app_one"]) == [f"evlog_end_{r.id}"]
    await unplug(hass, freezer)
    assert messages(phones["mobile_app_one"])[-1] != "clear_notification"


async def test_discarded_session_clears_request(hass, setup, plugged, phones, freezer):
    await unplug(hass, freezer)
    assert setup.runtime_data.store.records == []
    assert cleared(phones["mobile_app_one"]) == [f"evlog_start_{plugged}"]
    assert len(phones["mobile_app_one"]) == 2


async def test_one_reminder_after_two_hours(hass, plugged, phones, freezer):
    calls = phones["mobile_app_one"]
    await later(hass, freezer, minutes=119)
    assert len(calls) == 1
    await later(hass, freezer, minutes=2)
    assert len(calls) == 2 and "Reminder" in calls[-1].data["message"]
    await later(hass, freezer, hours=2)
    assert len(calls) == 2


async def test_reminder_survives_restart(hass, setup, plugged, phones, freezer):
    calls = phones["mobile_app_one"]
    await later(hass, freezer, hours=1)
    await reload(hass, setup)
    assert len(calls) == 1
    await later(hass, freezer, minutes=61)
    assert len(calls) == 2
    await reload(hass, setup)
    await later(hass, freezer, hours=3)
    assert len(calls) == 2


async def test_reply_works_after_restart(hass, setup, plugged):
    await reload(hass, setup)
    await reply(hass, f"EVLOG_START_{plugged}", "45210 34")
    assert setup.runtime_data.store.get(plugged).km == 45210


async def test_phone_failure_does_not_stop_tracking(hass, setup, phones, freezer, caplog):
    async def fail(call):
        raise HomeAssistantError("phone is gone")

    hass.services.async_register("notify", "mobile_app_one", fail)
    await charge(hass, freezer)
    assert len(setup.runtime_data.store.records) == 1
    assert len(phones["mobile_app_two"]) == 2
    assert "phone is gone" in caplog.text


async def test_other_notification_actions_are_ignored(hass, setup, plugged):
    await reply(hass, "ALARM_OFF", "1")
    hass.bus.async_fire("mobile_app_notification_action", {})
    await hass.async_block_till_done()
    assert setup.runtime_data.store.get(plugged).km is None


async def test_end_reply_after_replug_is_ignored(hass, setup, phones, freezer):
    await charge(hass, freezer)
    [record] = setup.runtime_data.store.records
    hass.states.async_set(CONNECTED, "on")
    await hass.async_block_till_done()
    await reply(hass, f"EVLOG_END_{record.id}", "60")
    assert setup.runtime_data.store.get(record.id).end_pct is None
