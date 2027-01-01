"""Asking for km and battery level by phone notification."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import datetime, timedelta
import logging
from typing import TYPE_CHECKING, Any, Literal

from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.helpers.start import async_at_started
from homeassistant.util import dt as dt_util

from .const import CONF_PHONES, PANEL_URL
from .core.models import Record
from .core.validation import ReplyError, parse_end_reply, parse_start_reply

if TYPE_CHECKING:
    from .coordinator import Coordinator

_LOGGER = logging.getLogger(__name__)

type Kind = Literal["start", "end"]

REMIND_AFTER = timedelta(hours=2)
REPLY_EVENT = "mobile_app_notification_action"
ACTION_PREFIX = "EVLOG"
FIELDS: dict[str, tuple[str, ...]] = {"start": ("km", "start_pct"), "end": ("end_pct",)}
TEXTS = {
    "start": "Car plugged in. Reply with km and battery %, e.g. 45210 34",
    "end": "Car unplugged. Reply with the battery %, e.g. 80",
}


def _missing(record: Record, kind: str) -> list[str]:
    return [name for name in FIELDS[kind] if getattr(record, name) is None]


class Prompts:
    """Sends requests to the chosen phones and takes the replies.

    Open requests are kept in the log's storage as "kind:record id", with the
    time of asking and whether the reminder has been sent.
    """

    def __init__(self, coordinator: Coordinator) -> None:
        """Prepare; nothing happens before async_start."""
        self._coordinator = coordinator
        self._hass: HomeAssistant = coordinator.hass
        self._store = coordinator.store
        self._phones: list[str] = coordinator.options.get(CONF_PHONES, [])
        self._timers: dict[str, Callable[[], None]] = {}
        self._unsubscribe: list[Callable[[], None]] = []

    async def async_start(self) -> None:
        """Listen for replies and pick up requests from before a restart."""
        self._unsubscribe = [
            self._hass.bus.async_listen(REPLY_EVENT, self._async_reply),
            self._coordinator.add_listener(self._tidy),
        ]
        for key in list(self._store.pending):
            self._set_timer(key)
        self._tidy()

    async def async_stop(self) -> None:
        """Stop listening. Open requests stay stored."""
        for stop in (*self._unsubscribe, *self._timers.values()):
            stop()
        self._unsubscribe = []
        self._timers = {}

    async def async_ask(self, record: Record, kind: Kind) -> None:
        """Ask for the values of a record that are still missing."""
        if not self._phones or not _missing(record, kind):
            return
        key = f"{kind}:{record.id}"
        self._store.pending[key] = {
            "asked": dt_util.utcnow().isoformat(),
            "reminded": False,
        }
        self._set_timer(key)
        await self._store.async_save()
        await self._async_request(key, TEXTS[kind])

    async def async_withdraw(self, record_id: str, kind: Kind) -> None:
        """Remove a request from the phones, if there is one."""
        key = f"{kind}:{record_id}"
        if self._forget(key):
            await self._store.async_save()
            await self._async_clear(key)

    def _forget(self, key: str) -> bool:
        if timer := self._timers.pop(key, None):
            timer()
        return self._store.pending.pop(key, None) is not None

    @callback
    def _tidy(self) -> None:
        """Withdraw requests whose record is complete or gone."""
        for key in list(self._store.pending):
            kind, record_id = key.split(":", 1)
            record = self._store.find(record_id)
            if (record is None or not _missing(record, kind)) and self._forget(key):
                self._store.schedule_save()
                self._run(self._async_clear(key))

    def _run(self, work) -> None:
        self._coordinator.entry.async_create_task(self._hass, work)

    # Reminder

    def _set_timer(self, key: str) -> None:
        if timer := self._timers.pop(key, None):
            timer()
        request = self._store.pending[key]
        if request["reminded"]:
            return

        async def remind(now: datetime) -> None:
            self._timers.pop(key, None)
            request["reminded"] = True
            await self._store.async_save()
            await self._async_request(key, f"Reminder: {TEXTS[key.split(':')[0]]}")

        self._timers[key] = async_track_point_in_utc_time(
            self._hass, remind, datetime.fromisoformat(request["asked"]) + REMIND_AFTER
        )

    # Replies

    async def _async_reply(self, event: Event) -> None:
        parts = str(event.data.get("action", "")).split("_", 2)
        if len(parts) != 3 or parts[0] != ACTION_PREFIX or parts[1].lower() not in FIELDS:
            return
        kind, record_id = parts[1].lower(), parts[2]
        key = f"{kind}:{record_id}"
        record = self._store.find(record_id)
        # After a new plug-in, the level at the earlier unplug is not the end.
        early = record is not None and kind == "end" and record.end is None
        if record is None or early or not (missing := _missing(record, kind)):
            await self._async_clear(key)
            return
        text = str(event.data.get("reply_text") or "")
        try:
            if kind == "start":
                values = dict(zip(FIELDS[kind], parse_start_reply(text), strict=True))
            else:
                values = {"end_pct": parse_end_reply(text)}
        except ReplyError as err:
            await self._async_request(key, f"{err}.")
            return
        problems = await self._coordinator.async_edit(
            record_id, {name: values[name] for name in missing}, force=False
        )
        if problems:
            reasons = ". ".join(p.message for p in problems)
            await self._async_request(
                key, f"{reasons}. Reply again, or open the page to save it anyway."
            )

    # Phones

    async def _async_request(self, key: str, message: str) -> None:
        kind, record_id = key.split(":", 1)
        await self._async_send(
            message,
            {
                "tag": _tag(key),
                "url": f"/{PANEL_URL}",
                "clickAction": f"/{PANEL_URL}",
                "actions": [
                    {
                        "action": f"{ACTION_PREFIX}_{kind.upper()}_{record_id}",
                        "title": "Reply",
                        "behavior": "textInput",
                        "textInputButtonTitle": "Save",
                        "textInputPlaceholder": "45210 34" if kind == "start" else "80",
                    }
                ],
            },
            title="EV charging",
        )

    async def _async_clear(self, key: str) -> None:
        await self._async_send("clear_notification", {"tag": _tag(key)})

    async def _async_send(self, message: str, data: dict[str, Any], **extra: str) -> None:
        """Send to every phone once Home Assistant has started.

        The phones' notify actions may not exist before that.
        """

        async def send(phone: str) -> None:
            try:
                await self._hass.services.async_call(
                    "notify", phone, {"message": message, "data": data, **extra}, blocking=True
                )
            except Exception as err:  # noqa: BLE001
                # Whatever is wrong with a phone must not affect the log.
                _LOGGER.warning("Could not notify %s: %s", phone, err)

        async def send_all(hass: HomeAssistant) -> None:
            await asyncio.gather(*(send(phone) for phone in self._phones))

        if self._hass.is_running:
            await send_all(self._hass)
        else:
            async_at_started(self._hass, send_all)


def _tag(key: str) -> str:
    return "evlog_" + key.replace(":", "_")
