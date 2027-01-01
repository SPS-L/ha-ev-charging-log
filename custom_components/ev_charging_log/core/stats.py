"""Consumption, emissions and cost of the driving between charges."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta, tzinfo
from statistics import median
from typing import Literal

from .models import COUNTER_RESET, LOW_USAGE, MISSING_EXTERNAL, START_UNCERTAIN, Price, Record

# Points gained that make the kWh-per-% figure reliable enough against rounding.
RELIABLE_POINTS = 40
# The start % may read this much above the previous end % by rounding alone.
ROUNDING_POINTS = 1
LOW_USAGE_RATIO = 0.6
LOW_USAGE_NEEDED = 4
LOW_USAGE_WINDOW = 10
# Below this expected use, whole-number % readings are too coarse to judge.
LOW_USAGE_MIN_POINTS = 10
# The battery content counts as known again once less than this is in doubt.
DOUBT_LIMIT = 0.05


@dataclass
class Interval:
    """The driving between one home plug-in and the next."""

    start_id: str
    end_id: str
    end: datetime
    km: float = 0
    pct_used: float = 0
    wall_kwh: float | None = None
    battery_kwh: float | None = None
    co2_g: float | None = None
    cost_eur: float | None = None
    provisional: bool = False
    estimated: bool = False
    valid: bool = True
    reason: str = ""


@dataclass
class Analysis:
    """Everything derived from the log that does not depend on a period."""

    intervals: list[Interval] = field(default_factory=list)
    flags: dict[str, set[str]] = field(default_factory=dict)
    kwh_per_pct: float | None = None
    # Whether kwh_per_pct rests on too few points to be reliable.
    provisional: bool = True


@dataclass
class Bar:
    """One step on the time axis of the charts."""

    label: str
    solar_kwh: float
    grid_kwh: float
    kwh_per_100km: float | None
    co2_per_100km: float | None


@dataclass
class Period:
    """Figures of a month, a year or the whole log."""

    kwh_per_100km: float | None = None
    battery_kwh_per_100km: float | None = None
    co2_per_100km: float | None = None
    cost_per_100km: float | None = None
    solar_share: float | None = None
    loss_share: float | None = None
    km_driven: float = 0
    km_covered: float = 0
    energy_kwh: float = 0
    cost_eur: float | None = None
    provisional: bool = False
    estimated: bool = False
    # Names of figures that leave something out: "cost", "co2".
    incomplete: set[str] = field(default_factory=set)
    bars: list[Bar] = field(default_factory=list)


def price_on(prices: list[Price], day: date) -> Price | None:
    """Return the price that applies on a day."""
    valid = [p for p in prices if p.valid_from <= day]
    return max(valid, key=lambda p: p.valid_from) if valid else None


def record_cost(r: Record, prices: list[Price], tz: tzinfo = UTC) -> float | None:
    """Return the cost of a charge, or None if it is not known."""
    if r.cost_eur is not None:
        return r.cost_eur
    if r.kind == "external":
        return None
    if r.sensor_cost_eur is not None:
        return r.sensor_cost_eur
    price = price_on(prices, r.start.astimezone(tz).date())
    if price is None or r.grid_kwh is None or r.solar_kwh is None:
        return None
    return r.grid_kwh * price.grid_eur + r.solar_kwh * price.solar_eur


def _kwh_per_pct(home: list[Record]) -> tuple[float | None, bool]:
    """Return wall kWh per % over the latest sessions, and if it is provisional."""
    kwh = points = 0.0
    for r in reversed(home):
        gained = r.pct_gained
        if not gained or gained < 0 or r.energy_kwh is None:
            continue
        if r.flags & {START_UNCERTAIN, COUNTER_RESET}:
            continue
        kwh += r.energy_kwh
        points += gained
        if points >= RELIABLE_POINTS:
            return kwh / points, False
    return (kwh / points, True) if points else (None, True)


def estimate_external_kwh(r: Record, records: list[Record]) -> float | None:
    """Estimate the energy of a charge from the home sessions before it."""
    earlier = [x for x in _ordered(records) if x.kind == "home" and x.start < r.start]
    per_pct, _ = _kwh_per_pct(earlier)
    if per_pct is None or r.pct_gained is None:
        return None
    return per_pct * r.pct_gained


def _ordered(records: list[Record]) -> list[Record]:
    return sorted(records, key=lambda r: r.start)


class _Tank:
    """One property of the battery content, such as gCO2, per % of charge.

    doubt is the share of the content whose value is not known.
    """

    def __init__(self) -> None:
        self.per_pct: float | None = None
        self.doubt = 0.0

    def charge(self, level: float, gained: float, amount: float | None) -> None:
        """Mix in a charge. An unknown amount leaves the value as it was."""
        total = level + gained
        if total <= 0:
            return
        if self.per_pct is None:
            # The content before the first charge is taken to match it.
            if amount is not None and gained > 0:
                self.per_pct = amount / gained
            return
        if amount is None:
            self.doubt = (level * self.doubt + gained) / total
            return
        self.per_pct = (level * self.per_pct + amount) / total
        self.doubt = level * self.doubt / total


class _Segment:
    """Driving since the last home charge, summed over external charges."""

    def __init__(self) -> None:
        self.pct = 0.0
        self.co2: float | None = 0.0
        self.cost: float | None = 0.0
        self.estimated = False
        self.reason = ""


def analyse(
    records: list[Record],
    prices: list[Price],
    capacity_kwh: float | None,
    tz: tzinfo = UTC,
) -> Analysis:
    """Walk through the log and work out every interval."""
    result = Analysis()
    co2, cost = _Tank(), _Tank()
    home: list[Record] = []
    usage: list[float] = []
    segment = _Segment()
    previous: Record | None = None

    for r in _ordered(records):
        if previous:
            _drive(previous, r, segment, co2, cost, result)
        if r.kind == "home":
            if home:
                interval = _interval(home, r, segment, capacity_kwh)
                _check_usage(interval, r, usage, result)
                if interval.reason:
                    interval.valid = False
                    co2.doubt = 1.0
                result.intervals.append(interval)
            home.append(r)
            segment = _Segment()
        _charge(r, co2, cost, record_cost(r, prices, tz))
        previous = r
    result.kwh_per_pct, result.provisional = _kwh_per_pct(home)
    return result


def _drive(
    previous: Record,
    r: Record,
    segment: _Segment,
    co2: _Tank,
    cost: _Tank,
    result: Analysis,
) -> None:
    """Account for the charge used between two consecutive records."""
    if previous.end_pct is None or r.start_pct is None:
        segment.reason = "A battery % is missing"
        co2.doubt = 1.0
        return
    used = previous.end_pct - r.start_pct
    if used < -ROUNDING_POINTS:
        if MISSING_EXTERNAL not in r.dismissed:
            result.flags.setdefault(r.id, set()).add(MISSING_EXTERNAL)
        segment.reason = "An external charge is probably missing"
        co2.doubt = 1.0
    segment.pct += used
    if co2.per_pct is None or segment.co2 is None:
        segment.co2 = None
    else:
        segment.co2 += used * co2.per_pct
    if cost.per_pct is None or segment.cost is None or cost.doubt > DOUBT_LIMIT:
        segment.cost = None
    else:
        segment.cost += used * cost.per_pct
    segment.estimated |= co2.doubt > DOUBT_LIMIT


def _interval(
    home: list[Record], r: Record, segment: _Segment, capacity: float | None
) -> Interval:
    last = home[-1]
    interval = Interval(last.id, r.id, r.start, pct_used=segment.pct, reason=segment.reason)
    if last.km is None or r.km is None:
        interval.reason = interval.reason or "A km reading is missing"
    elif r.km < last.km:
        interval.reason = interval.reason or "The km reading went down"
    else:
        interval.km = r.km - last.km
    per_pct, interval.provisional = _kwh_per_pct(home)
    if per_pct is None:
        interval.reason = interval.reason or "No complete charge yet"
    if interval.reason:
        return interval
    interval.wall_kwh = segment.pct * per_pct
    if capacity:
        interval.battery_kwh = segment.pct * capacity / 100
    interval.co2_g = segment.co2
    interval.cost_eur = segment.cost
    interval.estimated = segment.estimated
    return interval


def _check_usage(
    interval: Interval, r: Record, usage: list[float], result: Analysis
) -> None:
    """Flag an interval that used far less battery than usual for its km."""
    if interval.reason or not interval.km:
        return
    rate = interval.pct_used / interval.km
    if len(usage) >= LOW_USAGE_NEEDED and LOW_USAGE not in r.dismissed:
        typical = median(usage[-LOW_USAGE_WINDOW:])
        if (
            typical * interval.km >= LOW_USAGE_MIN_POINTS
            and rate < LOW_USAGE_RATIO * typical
        ):
            result.flags.setdefault(r.id, set()).add(LOW_USAGE)
            interval.reason = "Very little battery used for the distance"
            return
    usage.append(rate)


def _charge(r: Record, co2: _Tank, cost: _Tank, cost_eur: float | None) -> None:
    gained = r.pct_gained
    if gained is None or gained < 0:
        co2.doubt = 1.0
        return
    co2.charge(r.start_pct, gained, r.co2_g)
    if "co2_g" in r.estimated and r.start_pct + gained > 0:
        co2.doubt = min(1.0, co2.doubt + gained / (r.start_pct + gained))
    cost.charge(r.start_pct, gained, cost_eur)


def _month(when: date) -> date:
    return when.replace(day=1)


def _next_month(when: date) -> date:
    return (when.replace(day=28) + timedelta(days=4)).replace(day=1)


def period(
    records: list[Record],
    prices: list[Price],
    analysis: Analysis,
    view: Literal["month", "year", "lifetime"],
    anchor: date,
    tz: tzinfo,
) -> Period:
    """Work out the figures of the period that contains the anchor date.

    A charge belongs to the period in which it starts, an interval and its km
    to the one in which it ends.
    """
    records = _ordered(records)

    def day(when: datetime) -> date:
        return when.astimezone(tz).date()

    def inside(when: datetime, view=view, anchor=anchor) -> bool:
        d = day(when)
        if view == "lifetime":
            return True
        return d.year == anchor.year and (view == "year" or d.month == anchor.month)

    charges = [r for r in records if inside(r.start)]
    intervals = [i for i in analysis.intervals if inside(i.end)]
    result = _totals([i for i in intervals if i.valid])

    with_km = [r for r in records if r.km is not None]
    result.km_driven = sum(
        max(0, b.km - a.km)
        for a, b in zip(with_km, with_km[1:], strict=False)
        if inside(b.start)
    )
    result.energy_kwh = sum(r.energy_kwh or 0 for r in charges)
    if result.energy_kwh:
        result.solar_share = sum(r.solar_kwh or 0 for r in charges) / result.energy_kwh
    costs = [record_cost(r, prices, tz) for r in charges]
    if None in costs:
        result.incomplete.add("cost")
    known = [c for c in costs if c is not None]
    result.cost_eur = sum(known) if known else None
    if any(r.co2_g is None and r.energy_kwh for r in charges):
        result.incomplete.add("co2")

    result.bars = _bars(records, analysis, view, anchor, day, inside)
    return result


def _totals(intervals: list[Interval]) -> Period:
    def rate(name: str) -> float | None:
        known = [i for i in intervals if getattr(i, name) is not None]
        km = sum(i.km for i in known)
        return sum(getattr(i, name) for i in known) / km * 100 if km else None

    result = Period(
        kwh_per_100km=rate("wall_kwh"),
        battery_kwh_per_100km=rate("battery_kwh"),
        co2_per_100km=rate("co2_g"),
        cost_per_100km=rate("cost_eur"),
        km_covered=sum(i.km for i in intervals),
        provisional=any(i.provisional for i in intervals),
        estimated=any(i.estimated for i in intervals),
    )
    if any(i.cost_eur is None for i in intervals):
        result.incomplete.add("cost")
    if any(i.co2_g is None for i in intervals):
        result.incomplete.add("co2")
    if result.kwh_per_100km and result.battery_kwh_per_100km is not None:
        result.loss_share = 1 - result.battery_kwh_per_100km / result.kwh_per_100km
    return result


def _bars(records, analysis, view, anchor, day, inside) -> list[Bar]:
    if view == "month":
        ending = {i.end_id: i for i in analysis.intervals if i.valid}
        return [
            _bar(day(r.start).isoformat(), [r], [ending[r.id]] if r.id in ending else [])
            for r in records
            if inside(r.start)
        ]
    if not records:
        return []
    first, last = day(records[0].start), day(records[-1].start)
    if view == "year":
        steps = [date(anchor.year, m, 1) for m in range(1, 13)]
    elif last >= first.replace(year=first.year + 2, day=min(first.day, 28)):
        steps = [date(y, 1, 1) for y in range(first.year, last.year + 1)]
        return [_step(records, analysis, str(s.year), "year", s, inside) for s in steps]
    else:
        steps, step = [], _month(first)
        while step <= last:
            steps.append(step)
            step = _next_month(step)
    return [_step(records, analysis, s.isoformat()[:7], "month", s, inside) for s in steps]


def _step(records, analysis, label, view, anchor, inside) -> Bar:
    return _bar(
        label,
        [r for r in records if inside(r.start, view, anchor)],
        [i for i in analysis.intervals if i.valid and inside(i.end, view, anchor)],
    )


def _bar(label: str, charges: list[Record], intervals: list[Interval]) -> Bar:
    totals = _totals(intervals)
    solar = sum(r.solar_kwh or 0 for r in charges)
    return Bar(
        label,
        solar,
        sum(r.energy_kwh or 0 for r in charges) - solar,
        totals.kwh_per_100km,
        totals.co2_per_100km,
    )
