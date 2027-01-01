"""Reads the solar forecast that the Energy dashboard uses."""

from __future__ import annotations

import logging

from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)


async def async_solar_forecasts(hass: HomeAssistant) -> list[dict[str, float]]:
    """Return the expected energy in Wh by ISO time, one entry per source.

    The list is empty if no source is chosen in the Energy dashboard, or if one
    of them gives no answer: the rest would look like the whole production.
    """
    if "energy" not in hass.config.components:
        return []
    # These belong to Home Assistant and to other integrations, and the page
    # has to work without them, so no failure may pass.
    try:
        return await _async_read(hass)
    except Exception:  # noqa: BLE001
        _LOGGER.debug("The solar forecast could not be read", exc_info=True)
        return []


async def _async_read(hass: HomeAssistant) -> list[dict[str, float]]:
    # Imported late because a change of them must not stop the integration.
    from homeassistant.components.energy.data import async_get_manager  # noqa: PLC0415
    from homeassistant.components.energy.websocket_api import (  # noqa: PLC0415
        async_get_energy_platforms,
    )

    preferences = (await async_get_manager(hass)).data or {}
    chosen = {
        entry_id
        for source in preferences.get("energy_sources", [])
        if source["type"] == "solar"
        for entry_id in source.get("config_entry_solar_forecast") or []
    }
    platforms = await async_get_energy_platforms(hass)
    result = []
    for entry_id in chosen:
        entry = hass.config_entries.async_get_entry(entry_id)
        # The dashboard keeps entries that were removed or turned off.
        if entry is None or entry.disabled_by or entry.domain not in platforms:
            continue
        answer = await platforms[entry.domain](hass, entry_id)
        if answer is None:
            return []
        result.append(answer["wh_hours"])
    return result
