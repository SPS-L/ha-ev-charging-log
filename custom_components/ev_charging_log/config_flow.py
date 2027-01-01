"""Setup and options screens."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import probatio
from yarl import URL

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.selector import (
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .const import (
    CONF_CAPACITY,
    CONF_CAR_POWER,
    CONF_CONNECTED,
    CONF_COUNTER,
    CONF_GRID,
    CONF_GRID_PRICE_SENSOR,
    CONF_INTENSITY,
    CONF_PHONES,
    CONF_POLICY,
    CONF_PRICE_URL,
    CONF_PV,
    CONF_SOLAR_CO2,
    CONF_SOLAR_PRICE_SENSOR,
    DEFAULTS,
    DOMAIN,
    POLICIES,
    PRICE_EXAMPLE,
    PRICE_UNITS,
)


def _is(expected: str) -> Callable[[str], bool]:
    return lambda unit: unit == expected


def _is_price(unit: str) -> bool:
    return unit in PRICE_UNITS


def _is_intensity(unit: str) -> bool:
    return unit.startswith("g") and unit.endswith("/kWh")


UNIT_CHECKS: dict[str, Callable[[str], bool]] = {
    CONF_CAR_POWER: _is("W"),
    CONF_COUNTER: _is("kWh"),
    CONF_PV: _is("W"),
    CONF_GRID: _is("W"),
    CONF_INTENSITY: _is_intensity,
    CONF_GRID_PRICE_SENSOR: _is_price,
    CONF_SOLAR_PRICE_SENSOR: _is_price,
}


def _schema(hass: HomeAssistant, chosen_phones: list[str]) -> probatio.Schema:
    sensor = EntitySelector(EntitySelectorConfig(domain="sensor"))
    available = {
        name
        for name in hass.services.async_services_for_domain("notify")
        if name.startswith("mobile_app_")
    }
    phones = [
        {"value": name, "label": name.removeprefix("mobile_app_").replace("_", " ")}
        for name in sorted(available | set(chosen_phones))
    ]
    return probatio.Schema(
        {
            probatio.Required(CONF_CONNECTED): EntitySelector(
                EntitySelectorConfig(domain="binary_sensor")
            ),
            probatio.Required(CONF_CAR_POWER): sensor,
            probatio.Required(CONF_COUNTER): sensor,
            probatio.Required(CONF_PV): sensor,
            probatio.Required(CONF_GRID): sensor,
            probatio.Required(CONF_INTENSITY): sensor,
            probatio.Optional(CONF_PHONES, default=[]): SelectSelector(
                SelectSelectorConfig(
                    options=phones, multiple=True, mode=SelectSelectorMode.LIST
                )
            ),
            probatio.Required(CONF_POLICY): SelectSelector(
                SelectSelectorConfig(options=POLICIES, translation_key="policy")
            ),
            probatio.Required(CONF_SOLAR_CO2): NumberSelector(
                NumberSelectorConfig(
                    min=0,
                    max=1000,
                    step="any",
                    unit_of_measurement="g/kWh",
                    mode=NumberSelectorMode.BOX,
                )
            ),
            probatio.Optional(CONF_CAPACITY): NumberSelector(
                NumberSelectorConfig(
                    min=5,
                    max=250,
                    step="any",
                    unit_of_measurement="kWh",
                    mode=NumberSelectorMode.BOX,
                )
            ),
            probatio.Optional(CONF_GRID_PRICE_SENSOR): sensor,
            probatio.Optional(CONF_SOLAR_PRICE_SENSOR): sensor,
            probatio.Optional(CONF_PRICE_URL): TextSelector(
                TextSelectorConfig(type=TextSelectorType.URL)
            ),
        }
    )


def _is_web_address(text: str) -> bool:
    try:
        url = URL(text)
    except ValueError:
        return False
    return url.scheme in ("http", "https") and bool(url.host)


def _check(hass: HomeAssistant, values: dict[str, Any]) -> dict[str, str]:
    """Return an error per field that cannot be used."""
    errors = {}
    if (address := values.get(CONF_PRICE_URL)) and not _is_web_address(address):
        errors[CONF_PRICE_URL] = "wrong_url"
    registry = er.async_get(hass)
    for field in (CONF_CONNECTED, *UNIT_CHECKS):
        if not (entity_id := values.get(field)):
            continue
        state = hass.states.get(entity_id)
        registered = registry.async_get(entity_id)
        if state is None and registered is None:
            errors[field] = "not_found"
            continue
        if field == CONF_CONNECTED:
            continue
        unit = state.attributes.get("unit_of_measurement") if state else None
        if unit is None and registered:
            unit = registered.unit_of_measurement
        offline = state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN)
        # An offline entity may not report its unit.
        if unit is None and offline:
            continue
        if unit is None or not UNIT_CHECKS[field](unit):
            errors[field] = "wrong_unit"
    return errors


class EvChargingLogConfigFlow(ConfigFlow, domain=DOMAIN):
    """First setup."""

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the sensors and settings."""
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _check(self.hass, user_input)
            if not errors:
                return self.async_create_entry(
                    title="EV Charging Log", data={}, options=user_input
                )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                _schema(self.hass, []), DEFAULTS if user_input is None else user_input
            ),
            errors=errors,
            description_placeholders={"price_example": PRICE_EXAMPLE},
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> EvChargingLogOptionsFlow:
        """Return the options screen."""
        return EvChargingLogOptionsFlow()


class EvChargingLogOptionsFlow(OptionsFlowWithReload):
    """Later changes."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the settings in use."""
        errors: dict[str, str] = {}
        current = dict(self.config_entry.options)
        if user_input is not None:
            errors = _check(self.hass, user_input)
            if not errors:
                return self.async_create_entry(data=user_input)
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                _schema(self.hass, current.get(CONF_PHONES, [])),
                current if user_input is None else user_input,
            ),
            errors=errors,
            description_placeholders={"price_example": PRICE_EXAMPLE},
        )
