"""The charging log on disk."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.storage import Store

from .const import DOMAIN
from .core.models import Price, Record
from .core.validation import Problem, check

STORAGE_VERSION = 1
SAVE_DELAY = 30

TYPED_FIELDS = {
    "km",
    "start_pct",
    "end_pct",
    "cost_eur",
    "notes",
    "trip_kwh_per_100km",
    "trip_km",
    "trip_pct_used",
}
EXTERNAL_FIELDS = TYPED_FIELDS | {"start", "energy_kwh", "co2_intensity", "estimated"}


class LogStore:
    """Keeps the records, prices and everything needed after a restart."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Create an empty store; call async_load before use."""
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, DOMAIN)
        self._records: dict[str, Record] = {}
        self._save_scheduled = False
        self.prices: list[Price] = []
        self.pending: dict[str, Any] = {}
        # State found on disk, and the function that supplies the current one.
        self.tracker_state: dict[str, Any] | None = None
        self.tracker_source: Callable[[], dict[str, Any]] | None = None

    async def async_load(self) -> None:
        """Read the log from disk."""
        data = await self._store.async_load() or {}
        records = [Record.from_json(r) for r in data.get("records", [])]
        self._records = {r.id: r for r in records}
        self.prices = [Price.from_json(p) for p in data.get("prices", [])]
        self.pending = data.get("pending", {})
        self.tracker_state = data.get("tracker")

    def _data(self) -> dict[str, Any]:
        self._save_scheduled = False
        if self.tracker_source:
            self.tracker_state = self.tracker_source()
        return {
            "records": [r.to_json() for r in self.records],
            "prices": [p.to_json() for p in self.prices],
            "pending": dict(self.pending),
            "tracker": self.tracker_state,
        }

    async def async_save(self) -> None:
        """Write the log now."""
        await self._store.async_save(self._data())

    @callback
    def schedule_save(self) -> None:
        """Write the log within half a minute.

        Store postpones a delayed save every time it is asked again, so only
        the first request counts until the log has been written.
        """
        if not self._save_scheduled:
            self._save_scheduled = True
            self._store.async_delay_save(self._data, SAVE_DELAY)

    @property
    def records(self) -> list[Record]:
        """All records in order of time."""
        return sorted(self._records.values(), key=lambda r: r.start)

    def get(self, record_id: str) -> Record:
        """Return a record or raise KeyError."""
        return self._records[record_id]

    def find(self, record_id: str) -> Record | None:
        """Return a record or None."""
        return self._records.get(record_id)

    @callback
    def put(self, record: Record) -> None:
        """Add or replace a record without writing to disk."""
        self._records[record.id] = record

    @callback
    def remove(self, record_id: str) -> None:
        """Remove a record, if it exists, without writing to disk."""
        self._records.pop(record_id, None)

    def problems(self, record: Record) -> list[Problem]:
        """Check a record against its neighbours in the log."""
        others = [r for r in self.records if r.id != record.id and r.km is not None]
        previous = [r for r in others if r.start <= record.start]
        following = [r for r in others if r.start > record.start]
        return check(
            record,
            previous[-1] if previous else None,
            following[0] if following else None,
        )

    async def async_update(
        self, record_id: str, changes: dict[str, Any], force: bool = False
    ) -> list[Problem]:
        """Change a record. Problems prevent it unless forced."""
        record = self.get(record_id)
        allowed = EXTERNAL_FIELDS if record.kind == "external" else TYPED_FIELDS
        if locked := set(changes) - allowed:
            raise ValueError(f"Cannot change {', '.join(sorted(locked))}")
        changed = replace(record, **changes)
        # A problem the owner has already accepted must not block other changes.
        if record.kind == "external" and None in (changed.start_pct, changed.end_pct):
            raise ValueError("An external charge needs both battery levels")
        problems = [
            p for p in self.problems(changed) if {p.field, p.other} & set(changes)
        ]
        if problems and not force:
            return problems
        original = dict(record.original)
        for name in changes:
            old = getattr(record, name)
            if old not in (None, "", set()) and old != changes[name]:
                original.setdefault(name, _plain(old))
        self.put(replace(changed, original=original))
        await self.async_save()
        return []

    async def async_undo(self, record_id: str) -> None:
        """Bring back the first value of every edited field."""
        record = self.get(record_id)
        values = dict(record.original)
        if "start" in values:
            values["start"] = datetime.fromisoformat(values["start"])
        if "estimated" in values:
            values["estimated"] = set(values["estimated"])
        self.put(replace(record, **values, original={}))
        await self.async_save()

    async def async_delete(self, record_id: str) -> None:
        """Delete a record for good."""
        del self._records[record_id]
        await self.async_save()

    async def async_dismiss(self, record_id: str, flag: str) -> None:
        """Mark a flag as checked by the owner."""
        self.get(record_id).dismissed.add(flag)
        await self.async_save()

    async def async_set_prices(self, prices: list[Price]) -> None:
        """Replace the price list."""
        self.prices = sorted(prices, key=lambda p: p.valid_from)
        await self.async_save()


def _plain(value: Any) -> Any:
    """Make a field value fit for JSON."""
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, set):
        return sorted(value)
    return value
