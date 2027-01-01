"""Turns charger readings into sessions."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal
import uuid

from .models import (
    COUNTER_RESET,
    END_UNCERTAIN,
    LARGE_GAP,
    START_UNCERTAIN,
    Record,
)
from .split import CHARGING_THRESHOLD_W, SplitAccumulator

# A session can be resumed, and still receives counter updates, for this long.
REOPEN_WINDOW = timedelta(minutes=5)
MIN_SESSION_KWH = 0.1
LARGE_GAP_SHARE = 0.1
# A counter that rises by more than this between two values has been replaced
# or has glitched: more power than a home charger has, plus a margin for late
# updates, or more energy than one charge can take.
MAX_KW = 50
MARGIN_KWH = 1
MAX_STEP_KWH = 100


@dataclass
class TrackerEvent:
    """Something that happened to a session."""

    kind: Literal["started", "ended", "resumed", "discarded"]
    record: Record


class SessionTracker:
    """State machine for one car on one charger.

    Readings that are not available are passed as None. They never start or end
    a session, but the next known connection state is then treated as the
    outcome of an unobserved period.
    """

    def __init__(
        self,
        policy: str,
        solar_co2: float,
        state: dict[str, Any] | None = None,
        counter_id: str = "",
    ) -> None:
        """Start empty or continue from to_json() output.

        counter_id names the energy counter. Values of different counters are
        never compared.
        """
        self._policy = policy
        self._solar_co2 = solar_co2
        self.open_record: Record | None = None
        self.last_closed: Record | None = None
        self._split: SplitAccumulator | None = None
        self._counter_id = counter_id
        self._counter: float | None = None
        self._counter_when: datetime | None = None
        # Value and time before the counter last went down.
        self._dropped: tuple[float, datetime] | None = None
        # The last closed session may have received energy that the counter has
        # not reported yet, so it is not known whether it is worth keeping.
        self._undecided = False
        # Set while the car stays connected after its session was deleted:
        # "charging" until the charging stops, then "paused".
        self._deleted: Literal["charging", "paused"] | None = None
        # Counter value seen while it is not known whether the car is connected.
        self._pending_counter: float | None = None
        self._observed = False
        self._readings: tuple = (None,) * 6
        if state:
            if state["counter_id"] == counter_id and state["counter"] is not None:
                self._counter = state["counter"]
                self._counter_when = datetime.fromisoformat(state["counter_when"])
            self._undecided = state["undecided"]
            self._deleted = state.get("deleted")
            if state["open"]:
                self.open_record = Record.from_json(state["open"])
            if state["closed"]:
                self.last_closed = Record.from_json(state["closed"])
            if state["split"]:
                self._split = SplitAccumulator(policy, solar_co2, state["split"])

    def to_json(self) -> dict[str, Any]:
        """Return what is needed to continue after a restart."""
        return {
            "counter_id": self._counter_id,
            "counter": self._counter,
            "counter_when": self._counter_when.isoformat() if self._counter_when else None,
            "undecided": self._undecided,
            "deleted": self._deleted,
            "open": self.open_record.to_json() if self.open_record else None,
            "closed": self.last_closed.to_json() if self.last_closed else None,
            "split": self._split.to_json() if self._split else None,
        }

    def connected(self, when: datetime, value: bool | None) -> list[TrackerEvent]:
        """Take the state of the car connection."""
        if value is None:
            self._observed = False
            return []
        observed, self._observed = self._observed, True
        events = self._plugged(when, observed) if value else self._unplugged(when, observed)
        if self._pending_counter is not None:
            pending, self._pending_counter = self._pending_counter, None
            events += self.counter(when, pending)
        return events

    def forget(self, record_id: str) -> None:
        """Make sure that a deleted session is not resumed.

        If it is the open one, the next charging after a pause starts a new
        session, so that it is not lost while the car stays connected.
        """
        if self.open_record and self.open_record.id == record_id:
            self.open_record = None
            self._deleted = "charging"
            self._follow_deleted(self._readings[0])
        if self.last_closed and self.last_closed.id == record_id:
            self.last_closed = None
            self._undecided = False

    def _follow_deleted(self, car_w: float | None) -> bool:
        """Tell if the car charges again after the session was deleted."""
        if self._deleted is None or car_w is None:
            return False
        if car_w <= CHARGING_THRESHOLD_W:
            self._deleted = "paused"
        return self._deleted == "paused" and car_w > CHARGING_THRESHOLD_W

    def _plugged(self, when: datetime, observed: bool) -> list[TrackerEvent]:
        if self.open_record or self._deleted:
            return []
        if self._recently_closed(when):
            self._undecided = False
            self.open_record, self.last_closed = self.last_closed, None
            self.open_record.end = None
            self._split.power(when, *self._readings)
            return [TrackerEvent("resumed", self.open_record)]
        return self._open(when, observed)

    def _open(self, when: datetime, observed: bool) -> list[TrackerEvent]:
        events = self._decide()
        self.last_closed = None
        # Energy that flowed before an unobserved start has no power readings.
        since = None if observed else self._counter_when
        self._split = SplitAccumulator(self._policy, self._solar_co2, since=since)
        self._split.power(when, *self._readings)
        self.open_record = Record(id=uuid.uuid4().hex, kind="home", start=when)
        if not observed:
            self.open_record.flags.add(START_UNCERTAIN)
        self._sync(self.open_record)
        return [*events, TrackerEvent("started", self.open_record)]

    def _unplugged(self, when: datetime, observed: bool) -> list[TrackerEvent]:
        self._deleted = None
        record = self.open_record
        if not record:
            return []
        self.open_record = None
        record.end = when
        if not observed:
            record.flags.add(END_UNCERTAIN)
        self._sync(record)
        self.last_closed = record
        self._undecided = True
        if not observed and record.energy_kwh < MIN_SESSION_KWH:
            return []
        return self._decide()

    def _decide(self) -> list[TrackerEvent]:
        """Keep or discard the session that has just been closed."""
        record = self.last_closed
        if not record or not self._undecided:
            return []
        self._undecided = False
        if round(record.energy_kwh, 6) < MIN_SESSION_KWH:
            self.last_closed = None
            return [TrackerEvent("discarded", record)]
        return [TrackerEvent("ended", record)]

    def _recently_closed(self, when: datetime) -> bool:
        closed = self.last_closed
        return bool(closed and closed.end and when - closed.end <= REOPEN_WINDOW)

    def counter(self, when: datetime, kwh: float | None) -> list[TrackerEvent]:
        """Take the charger's lifetime energy."""
        if kwh is None:
            return []
        record = self.open_record
        if record is None and (self._undecided or self._recently_closed(when)):
            # The counter is published up to half a minute after the energy
            # has flowed, so it can rise after the car is unplugged.
            record = self.last_closed
        if record is None and not self._observed:
            self._pending_counter = kwh
            return []
        added, suspect = self._added(when, kwh)
        if record:
            if suspect:
                record.flags.add(COUNTER_RESET)
            elif suspect is False:
                record.flags.discard(COUNTER_RESET)
            self._split.energy(when, added)
            self._sync(record)
        return self._decide()

    def _added(self, when: datetime, kwh: float) -> tuple[float, bool | None]:
        """Return the energy since the last value, and if the counter is suspect.

        False means that the counter is back where it was before it went down.
        """
        previous, since = self._counter, self._counter_when
        self._counter, self._counter_when = kwh, when
        if previous is None:
            return 0.0, None
        if kwh < previous:
            self._dropped = self._dropped or (previous, since)
            return 0.0, True
        if kwh > previous and self._dropped:
            (before, then), self._dropped = self._dropped, None
            if kwh >= before and _possible(kwh - before, when - then):
                return kwh - before, False
        if not _possible(kwh - previous, when - since):
            return 0.0, True
        return kwh - previous, None

    def power(
        self,
        when: datetime,
        car_w: float | None,
        grid_w: float | None,
        pv_w: float | None,
        intensity: float | None,
        grid_price: float | None = None,
        solar_price: float | None = None,
    ) -> list[TrackerEvent]:
        """Take the latest power, CO2 and price readings."""
        self._readings = (car_w, grid_w, pv_w, intensity, grid_price, solar_price)
        if self._follow_deleted(car_w):
            self._deleted = None
            return self._open(when, observed=True)
        if self.open_record:
            self._split.power(when, *self._readings)
            self._sync(self.open_record)
        return []

    def _sync(self, record: Record) -> None:
        """Copy the accumulated figures to the record."""
        split = self._split
        record.solar_kwh = split.solar_kwh
        record.grid_kwh = split.grid_kwh
        record.energy_kwh = split.solar_kwh + split.grid_kwh
        record.co2_g = split.co2_g
        record.sensor_cost_eur = split.sensor_cost_eur
        record.charging_hours = split.charging_hours
        record.gap_kwh = split.gap_kwh
        if split.gap_kwh > LARGE_GAP_SHARE * record.energy_kwh:
            record.flags.add(LARGE_GAP)
        else:
            record.flags.discard(LARGE_GAP)


def _possible(kwh: float, elapsed: timedelta) -> bool:
    """Return whether one car can have taken this energy in this time."""
    limit = MAX_KW * elapsed.total_seconds() / 3600 + MARGIN_KWH
    return kwh <= min(limit, MAX_STEP_KWH)
