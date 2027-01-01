import json
from datetime import UTC, datetime, timedelta

import pytest

from custom_components.ev_charging_log.core.models import (
    COUNTER_RESET,
    END_UNCERTAIN,
    LARGE_GAP,
    START_UNCERTAIN,
)
from custom_components.ev_charging_log.core.tracker import SessionTracker

T0 = datetime(2027, 1, 1, tzinfo=UTC)


def at(seconds):
    return T0 + timedelta(seconds=seconds)


def idle(counter=5000.0):
    """A tracker that has seen the car unplugged and the counter at a value."""
    t = SessionTracker("house_first", 0)
    t.connected(at(-60), False)
    t.counter(at(-60), counter)
    return t


def restart(tracker):
    return SessionTracker("house_first", 0, json.loads(json.dumps(tracker.to_json())))


def kinds(events):
    return [e.kind for e in events]


def charge(tracker, start=0, kwh=10.0, counter=5000.0):
    """Plug in, add energy, unplug an hour later."""
    started = tracker.connected(at(start), True)
    tracker.power(at(start), 4000, 4000, 0, 1000)
    tracker.counter(at(start + 3600), counter + kwh)
    return started, tracker.connected(at(start + 3600), False)


def test_plug_and_unplug():
    started, ended = charge(idle(), kwh=10.2)
    assert kinds(started) == ["started"]
    assert kinds(ended) == ["ended"]
    record = ended[0].record
    assert record.energy_kwh == pytest.approx(10.2)
    assert record.grid_kwh == pytest.approx(10.2)
    assert (record.start, record.end) == (at(0), at(3600))
    assert record.flags == set()


def test_unavailable_is_not_an_unplug():
    t = idle()
    [started] = t.connected(at(0), True)
    assert t.connected(at(10), None) == []
    assert t.connected(at(40), True) == []
    assert t.open_record.id == started.record.id


def test_restart_continues_session():
    t = idle()
    [started] = t.connected(at(0), True)
    t.counter(at(60), 5001.0)
    t = restart(t)
    assert t.connected(at(90), True) == []
    t.counter(at(120), 5002.0)
    [ended] = t.connected(at(150), False)
    assert ended.record.id == started.record.id
    assert ended.record.energy_kwh == pytest.approx(2.0)


def test_unplugged_during_downtime():
    t = idle()
    t.connected(at(0), True)
    t.counter(at(60), 5001.0)
    t = restart(t)
    [ended] = t.connected(at(90), False)
    assert ended.kind == "ended"
    assert END_UNCERTAIN in ended.record.flags


def test_found_connected_without_session():
    t = SessionTracker("house_first", 0)
    [started] = t.connected(at(0), True)
    assert started.kind == "started"
    assert START_UNCERTAIN in started.record.flags


def test_plugged_in_during_downtime_keeps_energy():
    t = restart(idle(5000.0))
    t.connected(at(0), True)
    t.counter(at(900), 5003.0)
    [ended] = t.connected(at(3600), False)
    assert ended.record.energy_kwh == pytest.approx(3.0)
    assert START_UNCERTAIN in ended.record.flags


def test_first_counter_value_after_install_is_not_energy():
    t = SessionTracker("house_first", 0)
    t.connected(at(0), True)
    t.counter(at(1), 5000.0)
    assert t.open_record.energy_kwh == 0


@pytest.mark.parametrize("seconds,kind", [(299, "resumed"), (301, "started")])
def test_replug_within_5_minutes_resumes(seconds, kind):
    t = idle()
    _, [ended] = charge(t)
    [event] = t.connected(at(3600 + seconds), True)
    assert event.kind == kind
    assert (event.record.id == ended.record.id) == (kind == "resumed")
    if kind == "resumed":
        assert event.record.end is None


def test_resume_works_after_restart():
    t = idle()
    _, [ended] = charge(t)
    t = restart(t)
    [event] = t.connected(at(3600 + 60), True)
    assert (event.kind, event.record.id) == ("resumed", ended.record.id)


def test_resumed_session_keeps_counting():
    t = idle()
    charge(t, kwh=10.0)
    t.connected(at(3660), True)
    t.counter(at(4000), 5012.0)
    [ended] = t.connected(at(4100), False)
    assert ended.record.energy_kwh == pytest.approx(12.0)


@pytest.mark.parametrize("kwh,kind", [(0.09, "discarded"), (0.10, "ended")])
def test_tiny_session_is_discarded(kwh, kind):
    _, [event] = charge(idle(), kwh=kwh)
    assert event.kind == kind


def test_late_counter_update_belongs_to_ended_session():
    t = idle()
    charge(t, kwh=10.0)
    t.counter(at(3625), 5010.03)
    assert t.last_closed.energy_kwh == pytest.approx(10.03)
    t.connected(at(8000), True)
    t.counter(at(8100), 5010.53)
    assert t.open_record.energy_kwh == pytest.approx(0.5)


def test_counter_reset():
    t = idle(5000.0)
    t.connected(at(0), True)
    t.counter(at(3600), 5010.0)
    t.counter(at(3660), 2.0)
    t.counter(at(4000), 3.0)
    [ended] = t.connected(at(4100), False)
    assert ended.record.energy_kwh == pytest.approx(11.0)
    assert COUNTER_RESET in ended.record.flags


def test_unavailable_counter_is_ignored():
    t = idle(5000.0)
    t.connected(at(0), True)
    t.counter(at(60), None)
    t.counter(at(90), 5001.0)
    assert t.open_record.energy_kwh == pytest.approx(1.0)


@pytest.mark.parametrize("gap,flagged", [(1.1, True), (0.9, False)])
def test_large_gap_flag(gap, flagged):
    t = idle()
    t.connected(at(0), True)
    t.power(at(0), 4000, 4000, 0, 1000)
    t.counter(at(3600), 5010.0 - gap)
    t.power(at(3600), None, None, None, None)
    t.counter(at(4000), 5010.0)
    [ended] = t.connected(at(4100), False)
    assert (LARGE_GAP in ended.record.flags) == flagged


def test_counter_glitch_is_ignored():
    t = idle()
    t.connected(at(0), True)
    t.counter(at(900), 5001.0)
    t.counter(at(910), 0.0)
    t.counter(at(920), 5001.1)
    assert t.open_record.energy_kwh == pytest.approx(1.1)
    assert COUNTER_RESET not in t.open_record.flags


def test_reset_counter_keeps_counting_from_its_new_value():
    t = idle()
    t.connected(at(0), True)
    t.counter(at(900), 5001.0)
    t.counter(at(910), 0.0)
    t.counter(at(1810), 2.0)
    assert t.open_record.energy_kwh == pytest.approx(3.0)
    assert COUNTER_RESET in t.open_record.flags


@pytest.mark.parametrize("hours,kwh", [(1, 4000), (400, 150)])
def test_impossible_jump_is_not_energy(hours, kwh):
    t = idle()
    t.connected(at(0), True)
    t.counter(at(hours * 3600), 5000.0 + kwh)
    assert t.open_record.energy_kwh == 0
    assert COUNTER_RESET in t.open_record.flags
    t.counter(at((hours + 1) * 3600), 5010.0 + kwh)
    assert t.open_record.energy_kwh == pytest.approx(10)


def test_another_counter_starts_from_its_own_value():
    t = SessionTracker("house_first", 0, counter_id="sensor.a")
    t.connected(at(-60), False)
    t.counter(at(-60), 5000.0)
    t.connected(at(0), True)
    state = json.loads(json.dumps(t.to_json()))
    same = SessionTracker("house_first", 0, state, "sensor.a")
    other = SessionTracker("house_first", 0, state, "sensor.b")
    for tracker in (same, other):
        tracker.connected(at(3600), True)
        tracker.counter(at(3600), 5003.0)
    assert same.open_record.energy_kwh == pytest.approx(3)
    assert other.open_record.energy_kwh == 0


@pytest.mark.parametrize("counter,kind", [(5010.0, "ended"), (5000.0, "discarded")])
def test_unplug_seen_before_counter_waits_for_it(counter, kind):
    t = idle()
    [started] = t.connected(at(0), True)
    t = restart(t)
    assert t.connected(at(7200), False) == []
    t = restart(t)
    assert t.connected(at(7200), False) == []
    [event] = t.counter(at(7201), counter)
    assert (event.kind, event.record.id) == (kind, started.record.id)
    assert event.record.end == at(7200)
    assert t.counter(at(7202), counter) == []


def test_undecided_session_is_discarded_at_the_next_plug_in():
    t = idle()
    t.connected(at(0), True)
    t = restart(t)
    t.connected(at(7200), False)
    assert kinds(t.connected(at(9000), True)) == ["discarded", "started"]


def test_forgotten_session_is_not_resumed():
    t = idle()
    _, [ended] = charge(t)
    t.forget(ended.record.id)
    [event] = t.connected(at(3700), True)
    assert event.kind == "started"
    t.counter(at(7300), 5030.0)
    assert t.open_record.energy_kwh == pytest.approx(20)


def test_energy_of_an_outage_is_a_gap_when_power_returns_first():
    t = idle()
    t.connected(at(0), True)
    t.power(at(0), 4000, 0, 6000, 1000)
    t.counter(at(3600), 5004.0)
    t = restart(t)
    t.power(at(18000), 4000, 4500, 0, 1000)
    t.connected(at(18000), True)
    t.counter(at(18000.1), 5020.0)
    record = t.open_record
    assert record.gap_kwh == pytest.approx(16, abs=0.01)
    assert record.solar_kwh == pytest.approx(20, abs=0.01)
    assert LARGE_GAP in record.flags


def deleted(car_w):
    """A tracker whose open session has been deleted at a charging power."""
    t = idle()
    [started] = t.connected(at(0), True)
    t.power(at(0), car_w, car_w, 0, 1000)
    t.forget(started.record.id)
    return t


def test_charging_after_a_deleted_session_starts_a_new_one():
    t = deleted(0)
    assert t.open_record is None
    assert t.power(at(60), 0, 0, 0, 1000) == []
    [started] = t.power(at(3600), 4000, 4000, 0, 1000)
    assert (started.kind, started.record.start, started.record.flags) == ("started", at(3600), set())
    t.counter(at(7200), 5004)
    [ended] = t.connected(at(7200), False)
    assert ended.record.energy_kwh == pytest.approx(4)


def test_charge_deleted_while_charging_returns_only_after_a_pause():
    t = deleted(4000)
    assert t.power(at(60), 3900, 3900, 0, 1000) == []
    assert t.counter(at(90), 5001) == []
    assert t.power(at(120), None, None, None, None) == []
    assert t.power(at(150), 3900, 3900, 0, 1000) == []
    assert t.power(at(180), 0, 0, 0, 1000) == []
    assert kinds(t.power(at(600), 3900, 3900, 0, 1000)) == ["started"]


def test_deleted_session_survives_a_restart():
    t = restart(deleted(0))
    assert t.connected(at(60), True) == []
    assert kinds(t.power(at(120), 4000, 4000, 0, 1000)) == ["started"]


def test_unplugging_ends_the_wait_after_a_delete():
    t = deleted(0)
    assert t.connected(at(60), False) == []
    assert t.power(at(90), 4000, 4000, 0, 1000) == []
    assert kinds(t.connected(at(120), True)) == ["started"]
