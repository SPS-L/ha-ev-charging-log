"""EV Charging Log integration."""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path

from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from . import websocket
from .const import DOMAIN, PANEL_URL
from .coordinator import Coordinator, EvConfigEntry

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
PLATFORMS = [Platform.SENSOR]
PANEL_FILE = Path(__file__).parent / "frontend" / "panel.js"
PANEL_FILE_URL = f"/{DOMAIN}/panel.js"


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the dashboard commands and the page's script."""
    websocket.async_register(hass)
    await hass.http.async_register_static_paths(
        [StaticPathConfig(PANEL_FILE_URL, str(PANEL_FILE))]
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: EvConfigEntry) -> bool:
    """Set up the integration."""
    entry.runtime_data = Coordinator(hass, entry)
    await entry.runtime_data.async_start()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await _async_add_panel(hass)
    return True


async def _async_add_panel(hass: HomeAssistant) -> None:
    """Add the page to the sidebar."""
    # Browsers keep the script for weeks, so its address follows its content.
    content = await hass.async_add_executor_job(PANEL_FILE.read_bytes)
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PANEL_URL,
        webcomponent_name="ev-charging-panel",
        sidebar_title="EV charging",
        sidebar_icon="mdi:ev-station",
        module_url=f"{PANEL_FILE_URL}?v={sha256(content).hexdigest()[:12]}",
        require_admin=False,
    )


async def async_unload_entry(hass: HomeAssistant, entry: EvConfigEntry) -> bool:
    """Unload the integration."""
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    frontend.async_remove_panel(hass, PANEL_URL)
    await entry.runtime_data.async_stop()
    return True
