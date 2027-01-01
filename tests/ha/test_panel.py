from homeassistant.components.frontend import DATA_PANELS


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
