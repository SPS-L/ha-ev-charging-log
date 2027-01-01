from dataclasses import replace
from datetime import UTC, date, timedelta
from zoneinfo import ZoneInfo

import pytest

from custom_components.ev_charging_log.core.models import (
    LOW_USAGE, MISSING_EXTERNAL, Price,
)
from custom_components.ev_charging_log.core.stats import (
    analyse, estimate_external_kwh, period, record_cost,
)

from .samples import PRICES, T0, A, B, C, external, home


def view(records, name="lifetime", anchor=date(2027, 1, 15), prices=PRICES, capacity=None, tz=UTC):
    return period(records, prices, analyse(records, prices, capacity), name, anchor, tz)


def test_worked_case():
    ab, bc = analyse([A, B, C], PRICES, capacity_kwh=None).intervals
    assert (ab.pct_used, ab.wall_kwh, ab.co2_g) == pytest.approx((40, 24, 24000))
    assert ab.cost_eur == pytest.approx(7.2)
    assert (bc.pct_used, bc.wall_kwh, bc.co2_g) == pytest.approx((30, 18, 9000))
    assert ab.valid and bc.valid and not ab.estimated and not ab.provisional


def test_order_of_records_does_not_matter():
    assert analyse([C, A, B], PRICES, None) == analyse([A, B, C], PRICES, None)


def test_period_is_total_over_total():
    p = view([A, B, C])
    assert p.kwh_per_100km == pytest.approx(10.5)
    assert p.co2_per_100km == pytest.approx(8250)
    assert p.solar_share == pytest.approx(0.4)
    assert (p.km_driven, p.km_covered) == (400, 400)
    assert p.energy_kwh == pytest.approx(60)


def test_figures_from_the_battery_need_a_capacity():
    p = view([A, B, C])
    assert p.battery_kwh_per_100km is None and p.loss_share is None
    p = view([A, B, C], capacity=51)
    assert p.battery_kwh_per_100km == pytest.approx(70 * 0.51 / 4)
    assert p.loss_share == pytest.approx(1 - 35.7 / 42)


def test_external_charge_between_sessions():
    a = replace(A, end_pct=80)
    e = external("E", 2, 30, 70)
    b = replace(B, start_pct=40)
    [interval] = analyse([a, e, b], PRICES, None).intervals
    assert interval.pct_used == 80
    assert estimate_external_kwh(e, [a, e, b]) == pytest.approx(24)


def test_external_emissions_enter_the_tank():
    e = external("E", 2, 30, 70, energy_kwh=24, co2_g=0, cost_eur=12)
    [interval] = analyse([A, e, B], PRICES, None).intervals
    # 50 points at 600 g, then 30 at (30 x 600 + 0) / 70.
    assert interval.co2_g == pytest.approx(30000 + 30 * 18000 / 70)


def test_external_is_excluded_from_kwh_per_pct():
    e = external("E", 2, 30, 70, energy_kwh=60)
    assert analyse([A, e], PRICES, None).kwh_per_pct == pytest.approx(0.6)


@pytest.mark.parametrize("start,flagged", [(81, False), (82, True)])
def test_missing_external_flag(start, flagged):
    b = replace(B, start_pct=start, end_pct=90)
    result = analyse([A, b], PRICES, None)
    assert (MISSING_EXTERNAL in result.flags.get("B", set())) == flagged
    assert result.intervals[0].valid == (not flagged)


def test_dismissed_missing_external_stays_out_of_the_figures():
    b = replace(B, start_pct=82, end_pct=90, dismissed={MISSING_EXTERNAL})
    result = analyse([A, b], PRICES, None)
    assert result.flags == {}
    assert not result.intervals[0].valid


def usage_log(count, last_factor, **extra):
    """Sessions 200 km apart using 40 points, except the last interval."""
    records = [home(f"s{i}", i, 1000 + 200 * i, 40, 80) for i in range(count)]
    used = 40 * last_factor
    return [*records, home("last", count, 1000 + 200 * count, 80 - used, 80, **extra)]


@pytest.mark.parametrize(
    "count,factor,flagged", [(4, 0.3, False), (5, 0.59, True), (5, 0.61, False)]
)
def test_low_usage_flag(count, factor, flagged):
    # count sessions give count - 1 earlier intervals, so 5 makes this the fifth.
    result = analyse(usage_log(count, factor), PRICES, None)
    assert (LOW_USAGE in result.flags.get("last", set())) == flagged
    assert result.intervals[-1].valid == (not flagged)


def test_dismissed_low_usage_is_valid_again():
    result = analyse(usage_log(5, 0.5, dismissed={LOW_USAGE}), PRICES, None)
    assert result.flags == {} and result.intervals[-1].valid


def test_short_trips_are_not_flagged_for_rounding():
    records = usage_log(5, 1)
    records.append(home("hop", 6, records[-1].km + 5, 80, 80, kwh=0.2))
    assert analyse(records, PRICES, None).flags == {}


def test_broken_chain_affects_one_interval():
    c = home("C", 6, 45400, 50, 80)
    d = home("D", 9, 45600, 45, 80)
    broken = analyse([A, replace(B, end_pct=None), c, d], PRICES, None).intervals
    assert [i.valid for i in broken] == [True, False, True]
    assert broken[1].reason
    assert broken[2].estimated
    whole = analyse([A, B, c, d], PRICES, None).intervals
    assert all(i.valid and not i.estimated for i in whole)


def test_missing_km_still_counts_km_driven():
    p = view([A, replace(B, km=None), C])
    assert p.km_driven == 400
    assert p.km_covered == 0


def test_later_sessions_do_not_change_past_intervals():
    before = analyse([A, B, C], PRICES, None).intervals
    c = replace(C, end_pct=90, energy_kwh=30.0, grid_kwh=30.0, co2_g=30000.0)
    after = analyse([A, B, c, home("D", 9, 45600, 45, 80)], PRICES, None).intervals
    assert after[:2] == before


def test_provisional_below_40_points():
    result = analyse([home("A", 0, 45000, 50, 80), B], PRICES, None)
    assert result.intervals[0].provisional
    assert result.intervals[0].wall_kwh == pytest.approx(24)


def test_kwh_per_pct_uses_enough_sessions():
    first = home("1", 0, 1000, 20, 60, kwh=24)
    second = home("2", 1, 1100, 50, 70, kwh=14)
    # 20 points are not enough, so both count: 38 kWh over 60 points.
    assert analyse([first, second], PRICES, None).kwh_per_pct == pytest.approx(38 / 60)


def test_typed_cost_wins():
    assert record_cost(A, PRICES) == pytest.approx(36 * 0.3)
    assert record_cost(replace(A, sensor_cost_eur=7.0), PRICES) == 7.0
    assert record_cost(replace(A, sensor_cost_eur=7.0, cost_eur=5.0), PRICES) == 5.0


def test_new_dated_price_recalculates():
    newer = [*PRICES, Price(date(2027, 1, 1), 0.5, 0.1)]
    assert record_cost(A, newer) == pytest.approx(18)
    assert record_cost(B, newer) == pytest.approx(2.4)
    assert record_cost(A, [Price(date(2027, 2, 1), 0.5, 0)]) is None


def test_price_starts_at_local_midnight():
    athens = ZoneInfo("Europe/Athens")
    late = replace(A, start=T0.replace(month=1, day=31, hour=23))
    prices = [*PRICES, Price(date(2027, 2, 1), 0.5, 0)]
    assert record_cost(late, prices, athens) == pytest.approx(18)


def test_unknown_cost_is_not_zero():
    e = external("E", 2, 30, 70, energy_kwh=24, co2_g=0)
    p = view([A, e, B])
    assert "cost" in p.incomplete
    assert p.cost_per_100km is None
    assert p.co2_per_100km is not None


def test_interval_belongs_to_month_it_ends():
    first = replace(A, start=T0.replace(month=1, day=30))
    second = replace(B, start=T0.replace(month=2, day=2))
    january = view([first, second], "month", date(2027, 1, 1))
    february = view([first, second], "month", date(2027, 2, 20))
    assert (january.energy_kwh, january.km_driven) == (36, 0)
    assert january.kwh_per_100km is None
    assert (february.energy_kwh, february.km_driven) == (24, 200)
    assert february.kwh_per_100km == pytest.approx(12)


def test_km_covered_is_reported():
    p = view([A, replace(B, end_pct=None), C])
    assert (p.km_driven, p.km_covered) == (400, 200)


@pytest.mark.parametrize("name", ["month", "year", "lifetime"])
@pytest.mark.parametrize("records", [[], [replace(r, km=None) for r in (A, B, C)]])
def test_no_km_yet(records, name):
    p = view(records, name)
    assert p.kwh_per_100km is p.co2_per_100km is p.cost_per_100km is None
    assert p.battery_kwh_per_100km is p.loss_share is None


def test_bars_by_view():
    month = view([A, B, C], "month").bars
    assert [b.label for b in month] == ["2027-01-04", "2027-01-07", "2027-01-10"]
    assert (month[0].grid_kwh, month[1].solar_kwh) == (36, 24)
    assert month[0].kwh_per_100km is None
    assert month[1].kwh_per_100km == pytest.approx(12)
    year = view([A, B, C], "year").bars
    assert len(year) == 12 and year[0].label == "2027-01"
    assert year[0].kwh_per_100km == pytest.approx(10.5)
    assert year[1].grid_kwh == 0 and year[1].kwh_per_100km is None
    late = replace(C, start=T0 + timedelta(days=60))
    assert [b.label for b in view([A, B, late]).bars] == ["2027-01", "2027-02", "2027-03"]
    later = replace(C, start=T0.replace(year=2029, month=2))
    assert [b.label for b in view([A, B, later]).bars] == ["2027", "2028", "2029"]


def test_dismissal_does_not_create_negative_consumption():
    log = [home("a", 1, 1000, 20, 50, 15), home("b", 3, 1200, 80, 90, 5)]
    log[1].dismissed.add("missing_external")
    result = view(log)
    assert result.kwh_per_100km is None
    assert result.co2_per_100km is None
