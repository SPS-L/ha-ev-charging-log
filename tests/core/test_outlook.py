from datetime import timedelta

import pytest

from custom_components.ev_charging_log.core.models import Record
from custom_components.ev_charging_log.core.outlook import battery_level, grid_days, typical_power

from .samples import T0, A, B, home


def charging(kwh, start_pct=40):
    return Record(id="now", kind="home", start=T0 + timedelta(days=9), energy_kwh=kwh, start_pct=start_pct)


def test_level_from_the_capacity():
    level = battery_level(charging(20.0), None, 45)
    assert (level.percent, level.added, level.learned) == (pytest.approx(80), pytest.approx(40), False)


def test_level_from_earlier_charges_needs_no_capacity():
    level = battery_level(charging(12.0), 0.6, None)
    assert (level.percent, level.learned) == (pytest.approx(60), True)
    assert battery_level(charging(12.0), 0.6, 45).percent == pytest.approx(60)


def test_level_without_a_start_percentage():
    level = battery_level(charging(20.0, None), None, 45)
    assert (level.percent, level.added) == (None, pytest.approx(40))


def test_level_stops_at_full():
    assert battery_level(charging(40.0, 70), None, 45).percent == 100


def test_typed_end_replaces_the_estimate():
    record = charging(20.0)
    record.end_pct = 77
    level = battery_level(record, None, 45)
    assert (level.percent, level.typed) == (77, True)
    assert battery_level(record, None, None).percent == 77
    assert not battery_level(charging(20.0), None, 45).typed


def test_level_unknown():
    assert battery_level(charging(20.0), None, None) is None


def test_typical_power():
    assert typical_power([]) is None
    assert typical_power([A]) == pytest.approx(6)
    slow = [home(str(i), 10 + i, None, None, None, kwh=12.0) for i in range(5)]
    assert typical_power([A, B, *slow]) == pytest.approx(2)


def test_typical_power_ignores_sessions_without_charging():
    idle = home("idle", 20, None, None, None, kwh=0.0)
    idle.charging_hours = 0
    assert typical_power([A, idle]) == pytest.approx(6)


def rows(days, hours=range(24)):
    return [(hour, 400.0 + 10 * hour + day, 500.0 + hour + day) for day in range(days) for hour in hours]


def test_grid_days():
    result = grid_days(rows(5))
    assert result.high == 527
    assert result.hours[0] == pytest.approx(402)
    assert result.hours[23] == pytest.approx(632)


def test_grid_days_needs_every_hour_on_three_days():
    assert grid_days(rows(2)).hours is None
    assert grid_days(rows(5, range(23))).hours is None
    assert grid_days(rows(2)).high == 524
    assert grid_days([]).high is None
