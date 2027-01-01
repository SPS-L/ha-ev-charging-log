from dataclasses import replace

import pytest

from custom_components.ev_charging_log.core.health import health
from custom_components.ev_charging_log.core.models import (
    COUNTER_RESET, END_UNCERTAIN, START_UNCERTAIN,
)

from .samples import external, home


def make(n, a, p0, powers=(4.0, 10.7)):
    """Sessions gaining 60 points. a is a number or a function of the position."""
    records = []
    for i in range(n):
        per_pct = a(i) if callable(a) else a
        power = powers[i % len(powers)]
        kwh = per_pct * 60 / (1 - p0 / power)
        r = home(f"s{i}", i, 1000 + 300 * i, 20, 80, kwh=kwh)
        records.append(replace(r, charging_hours=kwh / power))
    return records


def test_recovers_overhead():
    h = health(make(20, 0.55, 0.25))
    assert h.corrected
    assert h.overhead_kw == pytest.approx(0.25, abs=0.02)
    assert h.percent == pytest.approx(100)


def test_ageing_goes_down():
    h = health(make(40, lambda i: 0.55 + (4.5 - i) * 0.05 / 30, 0.25))
    assert h.percent == pytest.approx(90.9, abs=0.7)
    assert h.overhead_kw == pytest.approx(0.25, abs=0.05)
    assert [p.percent for p in h.points] == sorted((p.percent for p in h.points), reverse=True)
    assert h.points[0].percent == pytest.approx(100)
    assert h.points[-1].percent == h.percent
    assert h.points[-1].km == 1000 + 300 * 39


def test_no_correction_at_single_power():
    h = health(make(20, 0.55, 0.25, powers=(4.0,)))
    assert not h.corrected and h.overhead_kw is None
    assert h.percent == pytest.approx(100)


def test_no_correction_with_too_few_fast_sessions():
    assert not health(make(12, 0.55, 0.25, powers=(4.0,) * 5 + (10.7,))).corrected


@pytest.mark.parametrize("p0,limited", [(0.9, 0.6), (-0.2, 0)])
def test_overhead_is_limited(p0, limited):
    assert health(make(20, 0.55, p0)).overhead_kw == limited


def test_needs_ten_sessions():
    h = health(make(9, 0.55, 0.25))
    assert (h.percent, h.band, h.points) == (None, None, [])
    assert (h.qualifying, h.needed) == (9, 10)
    assert health(make(10, 0.55, 0.25)).percent == pytest.approx(100)


def test_band_grows_with_scatter():
    steady = health(make(20, lambda i: 0.55 + 0.001 * (i % 3), 0))
    rough = health(make(20, lambda i: 0.55 + 0.02 * (i % 3), 0))
    assert 0 < steady.band < rough.band


def test_disqualified_sessions():
    good = make(1, 0.55, 0)[0]
    bad = [
        replace(good, start_pct=41),
        replace(good, start_pct=None),
        replace(good, end_pct=None),
        *(replace(good, flags={f}) for f in (START_UNCERTAIN, END_UNCERTAIN, COUNTER_RESET)),
        external("e", 0, 20, 80, energy_kwh=30),
    ]
    assert health(bad).qualifying == 0
    assert health([replace(good, start_pct=40)]).qualifying == 1


def test_trip_capacity():
    r = replace(make(1, 0.55, 0)[0], trip_kwh_per_100km=15, trip_km=200, trip_pct_used=60)
    assert health([r]).trip_capacities == [(r.start, pytest.approx(50.0))]
