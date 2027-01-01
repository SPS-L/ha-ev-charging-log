from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from custom_components.ev_charging_log.core.models import Record
from custom_components.ev_charging_log.core.outlook import (
    RecentPower,
    battery_level,
    forecast_hours,
    grid_days,
    house_hours,
    typical_energy,
    typical_power,
)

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


def test_typical_energy():
    assert typical_energy([]) is None
    small = [home(str(i), 10 + i, None, None, None, kwh=12.0) for i in range(4)]
    assert typical_energy([A, *small]) == pytest.approx((36 + 4 * 12) / 5)


def test_house_hours():
    # Solar 3 kW, export 1 kW, car 1.5 kW: the house takes the remaining 0.5 kW.
    hours = house_hours((h, 1500.0, -1000.0, 3000.0 + 100 * d) for d in range(3) for h in range(24))
    assert hours == [pytest.approx(600)] * 24
    assert house_hours((h, 0.0, 500.0, 0.0) for h in range(23) for _ in range(3)) is None
    # Meters that disagree a little never give a negative use.
    assert house_hours((h, 100.0, 0.0, 0.0) for h in range(24) for _ in range(3)) == [0] * 24


ATHENS = ZoneInfo("Europe/Athens")
NOW = datetime(2027, 1, 15, 14, 40, tzinfo=ATHENS)
HOUSE = [100.0 + h for h in range(24)]


def forecast(*parts, now=NOW, zone=ATHENS):
    return forecast_hours(list(parts), HOUSE, now, zone)


def test_forecast_hours():
    today = {"2027-01-15T12:00:00+00:00": 800, "2027-01-15T12:30:00+00:00": 400, "2027-01-15T07:00:00+00:00": 9}
    hours = forecast(today)
    assert len(hours) == 10
    assert hours[0].start == datetime(2027, 1, 15, 12, tzinfo=UTC)
    assert (hours[0].solar_w, hours[0].house_w) == (1200, 114)
    # A missing hour of a covered day is one without sun.
    assert (hours[-1].solar_w, hours[-1].house_w) == (0, 123)


def test_forecast_adds_roofs_and_covers_days_they_share():
    first = {"2027-01-15T15:00:00+02:00": 1000, "2027-01-16T10:00:00+02:00": 2000, "2027-01-17T10:00:00+02:00": 1}
    second = {"2027-01-15T15:00:00+02:00": 500}
    assert len(forecast(first)) == 34
    hours = forecast(first, second)
    assert (len(hours), hours[1].solar_w) == (10, 1500)


def test_no_forecast():
    assert forecast() is None
    assert forecast({}) is None
    assert forecast({"2027-01-14T10:00:00+02:00": 5}) is None
    assert forecast_hours([{"2027-01-15T15:00:00+02:00": 5}], None, NOW, ATHENS) is None


def test_forecast_when_the_clocks_change():
    zone = ZoneInfo("Europe/Athens")
    now = datetime(2027, 10, 31, 0, 10, tzinfo=zone)
    assert len(forecast({"2027-10-31T10:00:00+02:00": 5}, now=now)) == 25


def minutes(n):
    return T0 + timedelta(minutes=n)


def test_recent_power_counts_each_value_for_as_long_as_it_lasted():
    recent = RecentPower()
    recent.add(minutes(0), (1000, 400))
    recent.add(minutes(12), (4000, 700))
    assert recent.average(minutes(15)) == (pytest.approx(1600), pytest.approx(460))


def test_recent_power_forgets_what_is_older_than_15_minutes():
    recent = RecentPower()
    recent.add(minutes(0), (9000, 9000))
    recent.add(minutes(10), (1000, 400))
    recent.add(minutes(20), (2000, 400))
    assert recent.average(minutes(30)) == (pytest.approx(5000 / 3), pytest.approx(400))
    # A value stays valid until the sensor reports another one.
    assert recent.average(minutes(90)) == (2000, 400)


def test_recent_power_of_the_first_moment():
    recent = RecentPower()
    assert recent.average(minutes(0)) is None
    recent.add(minutes(0), (1000, 400))
    assert recent.average(minutes(0)) == (1000, 400)


def test_recent_power_leaves_out_the_time_without_a_grid_reading():
    recent = RecentPower()
    recent.add(minutes(0), (1000, 400))
    recent.add(minutes(5), None)
    recent.add(minutes(10), (1000, 800))
    assert recent.average(minutes(15)) == (1000, pytest.approx(600))
    recent.add(minutes(15), None)
    assert recent.average(minutes(40)) is None
