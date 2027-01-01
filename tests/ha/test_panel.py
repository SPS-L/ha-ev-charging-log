from pathlib import Path

from custom_components.ev_charging_log import const
from homeassistant.components.frontend import DATA_PANELS
from homeassistant.setup import async_setup_component


async def test_panel_is_registered_and_removed(hass, setup, hass_client):
    panel = hass.data[DATA_PANELS]["ev-charging"]
    assert panel.sidebar_title == "EV charging"
    assert not panel.require_admin
    custom = panel.config["_panel_custom"]
    assert custom["name"] == "ev-charging-panel"
    response = await (await hass_client()).get(custom["module_url"])
    assert response.status == 200
    assert "ev-charging-panel" in await response.text()
    await hass.config_entries.async_unload(setup.entry_id)
    assert "ev-charging" not in hass.data[DATA_PANELS]


async def test_panel_survives_reload(hass, setup):
    await hass.config_entries.async_reload(setup.entry_id)
    await hass.async_block_till_done()
    assert "ev-charging" in hass.data[DATA_PANELS]


async def test_icon_is_served(hass, setup, hass_client):
    assert await async_setup_component(hass, "brands", {})
    client = await hass_client()
    for name in ("icon.png", "icon@2x.png"):
        response = await client.get(f"/api/brands/integration/{const.DOMAIN}/{name}")
        expected = Path(const.__file__).parent / "brand" / name
        assert response.status == 200 and await response.read() == expected.read_bytes()
