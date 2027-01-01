"""Reading the electricity price from a web address."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, timedelta
from math import isfinite
from typing import TYPE_CHECKING, Any

from aiohttp import ClientError, ClientTimeout

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_call_later
from homeassistant.util import dt as dt_util

from .const import CONF_PRICE_URL, DOMAIN, PRICE_UNITS
from .core.models import Price
from .core.stats import price_on

if TYPE_CHECKING:
    from .coordinator import Coordinator

ISSUE_ID = "price_update_failed"
# A failed check is repeated once before the owner hears about it.
RETRY_AFTER = timedelta(minutes=10)
TIMEOUT = ClientTimeout(total=30)
# A higher price is taken for an answer in another unit, such as cents.
MAX_PRICE = 5


class PriceError(Exception):
    """A price that could not be read. The text is shown to the owner."""


def read_price(answer: Any) -> float:
    """Return the price in EUR/kWh from a decoded answer."""
    if not isinstance(answer, dict) or "total" not in answer:
        raise PriceError("the answer has no price")
    total, unit = answer["total"], answer.get("measurement", PRICE_UNITS[0])
    if unit not in PRICE_UNITS:
        raise PriceError(f"the price is in {unit} instead of €/kWh")
    if isinstance(total, bool) or not isinstance(total, (int, float)):
        raise PriceError("the price is not a number")
    if not isfinite(total) or not 0 < total <= MAX_PRICE:
        raise PriceError(f"the price {total} €/kWh is not plausible")
    return float(total)


class PriceUpdater:
    """Reads the price when a charge starts and adds a changed one to the list."""

    def __init__(self, coordinator: Coordinator) -> None:
        """Prepare; nothing happens before async_start."""
        self._coordinator = coordinator
        self._hass: HomeAssistant = coordinator.hass
        self._url: str | None = coordinator.options.get(CONF_PRICE_URL)
        self._retry: Callable[[], None] | None = None

    @property
    def problem(self) -> str | None:
        """Why the price could not be updated, if it could not."""
        issue = ir.async_get(self._hass).async_get_issue(DOMAIN, ISSUE_ID)
        return issue.translation_placeholders["reason"] if issue else None

    @callback
    def async_start(self) -> None:
        """Remove a message that has lost its purpose."""
        if not self._url:
            ir.async_delete_issue(self._hass, DOMAIN, ISSUE_ID)

    @callback
    def async_stop(self) -> None:
        """Give up a check that is still to be repeated."""
        if self._retry:
            self._retry()
            self._retry = None

    @callback
    def async_check(self, start: datetime) -> None:
        """Read the price for a charge that has just started."""
        if self._url:
            self.async_stop()
            self._run(start, last_try=False)

    @callback
    def _run(self, start: datetime, last_try: bool) -> None:
        self._coordinator.entry.async_create_background_task(
            self._hass, self._async_check(start, last_try), f"{DOMAIN} price check"
        )

    async def _async_check(self, start: datetime, last_try: bool) -> None:
        try:
            price = await self._async_fetch()
        except PriceError as err:
            if last_try:
                self._report(str(err))
                return

            @callback
            def repeat(now: datetime) -> None:
                self._retry = None
                self._run(start, last_try=True)

            self._retry = async_call_later(self._hass, RETRY_AFTER, repeat)
        else:
            self._report(None)
            await self._async_apply(price, dt_util.as_local(start).date())

    async def _async_fetch(self) -> float:
        session = async_get_clientsession(self._hass)
        try:
            async with session.get(self._url, timeout=TIMEOUT) as response:
                if response.status != 200:
                    raise PriceError(f"the service answered with error {response.status}")
                answer = await response.json(content_type=None)
        except (ClientError, TimeoutError) as err:
            raise PriceError("the service could not be reached") from err
        except ValueError as err:
            raise PriceError("the answer could not be read") from err
        return read_price(answer)

    async def _async_apply(self, grid_eur: float, day: date) -> None:
        prices = self._coordinator.store.prices
        current = price_on(prices, day)
        if current and abs(current.grid_eur - grid_eur) < 1e-6:
            return
        solar_eur = current.solar_eur if current else 0.0
        await self._coordinator.async_set_prices(
            [p for p in prices if p.valid_from != day] + [Price(day, grid_eur, solar_eur)]
        )

    @callback
    def _report(self, problem: str | None) -> None:
        """Show or remove the message about the price."""
        if problem == self.problem:
            return
        if problem:
            ir.async_create_issue(
                self._hass,
                DOMAIN,
                ISSUE_ID,
                is_fixable=False,
                # The next check may be days and several restarts away.
                is_persistent=True,
                severity=ir.IssueSeverity.WARNING,
                translation_key=ISSUE_ID,
                translation_placeholders={"reason": problem},
            )
        else:
            ir.async_delete_issue(self._hass, DOMAIN, ISSUE_ID)
        self._coordinator.changed()
