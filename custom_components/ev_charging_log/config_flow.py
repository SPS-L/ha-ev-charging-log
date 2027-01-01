"""Setup and options screens."""

from __future__ import annotations

from typing import Any

import probatio
from yarl import URL

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigEntryBaseFlow,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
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
    AS_REPORTED,
    CHARGING_FIELDS,
    CONF_CAPACITY,
    CONF_CONNECTED,
    CONF_GRID_PRICE_SENSOR,
    CONF_MAX_POWER,
    CONF_MIN_POWER,
    CONF_PHONES,
    CONF_POLICY,
    CONF_PRICE_URL,
    CONF_SOLAR_CO2,
    CONF_SOLAR_PRICE_SENSOR,
    DEFAULTS,
    DOMAIN,
    POLICIES,
    PRICE_EXAMPLE,
    PRICE_FIELDS,
    PRICE_SENSORS,
    SENSOR_FIELDS,
    UNIT_FIELDS,
    unit_key,
)
from .units import (
    FIELDS,
    describe,
    factor,
    measures_something_else,
    number,
    unit_in_use,
)

_SENSOR = EntitySelector(EntitySelectorConfig(domain="sensor"))


def _sensors_schema() -> probatio.Schema:
    connected = EntitySelector(EntitySelectorConfig(domain="binary_sensor"))
    return probatio.Schema(
        {
            probatio.Required(CONF_CONNECTED): connected,
            **{probatio.Required(field): _SENSOR for field in UNIT_FIELDS},
        }
    )


def _units_schema(fields: list[str]) -> probatio.Schema:
    def options(field: str) -> list[dict[str, str]]:
        automatic = {"value": AS_REPORTED, "label": "Use the unit the sensor reports"}
        return [automatic, *({"value": u, "label": u} for u in FIELDS[field][1])]

    return probatio.Schema(
        {
            probatio.Optional(unit_key(field), default=AS_REPORTED): SelectSelector(
                SelectSelectorConfig(
                    options=options(field), mode=SelectSelectorMode.DROPDOWN
                )
            )
            for field in fields
        }
    )


def _charging_schema(hass: HomeAssistant, chosen_phones: list[str]) -> probatio.Schema:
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
            probatio.Optional(CONF_MIN_POWER): _POWER,
            probatio.Optional(CONF_MAX_POWER): _POWER,
        }
    )


_POWER = NumberSelector(
    NumberSelectorConfig(
        min=0.5, max=50, step="any", unit_of_measurement="kW", mode=NumberSelectorMode.BOX
    )
)
_PRICE_SCHEMA = probatio.Schema(
    {
        probatio.Optional(CONF_PRICE_URL): TextSelector(
            TextSelectorConfig(type=TextSelectorType.URL)
        ),
        probatio.Optional(CONF_GRID_PRICE_SENSOR): _SENSOR,
        probatio.Optional(CONF_SOLAR_PRICE_SENSOR): _SENSOR,
    }
)


def _is_web_address(text: str) -> bool:
    try:
        url = URL(text)
    except ValueError:
        return False
    return url.scheme in ("http", "https") and bool(url.host)


def _check_entities(
    hass: HomeAssistant, values: dict[str, Any], fields: tuple[str, ...]
) -> dict[str, str]:
    """Return an error per sensor that does not exist or measures something else."""
    errors = {}
    registry = er.async_get(hass)
    for field in fields:
        if not (entity_id := values.get(field)):
            continue
        state = hass.states.get(entity_id)
        registered = registry.async_get(entity_id)
        if state is None and registered is None:
            errors[field] = "not_found"
        elif field in FIELDS:
            unit = state.attributes.get("unit_of_measurement") if state else None
            if unit is None and registered:
                unit = registered.unit_of_measurement
            if measures_something_else(field, unit):
                errors[field] = "wrong_unit"
    return errors


class _Steps(ConfigEntryBaseFlow):
    """The screens shared by the first setup and later changes."""

    values: dict[str, Any]

    async def _async_done(self, step: str) -> ConfigFlowResult:
        """Continue after the last screen of a group."""
        raise NotImplementedError

    def _replace(self, fields: tuple[str, ...], user_input: dict[str, Any]) -> None:
        """Take over a screen. A field left empty is missing from its input."""
        for field in fields:
            if field in FIELDS and self.values.get(field) != user_input.get(field):
                self.values.pop(unit_key(field), None)
            self.values.pop(field, None)
        self.values.update(user_input)

    def _show(
        self,
        step: str,
        schema: probatio.Schema,
        suggested: dict[str, Any],
        errors: dict[str, str] | None = None,
        placeholders: dict[str, str] | None = None,
    ) -> ConfigFlowResult:
        return self.async_show_form(
            step_id=step,
            data_schema=self.add_suggested_values_to_schema(schema, suggested),
            errors=errors or {},
            description_placeholders=placeholders,
        )

    async def _async_sensors(
        self, step: str, user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        errors = {}
        if user_input is not None:
            errors = _check_entities(self.hass, user_input, SENSOR_FIELDS)
            if not errors:
                self._replace(SENSOR_FIELDS, user_input)
                return await self.async_step_units()
        suggested = self.values if user_input is None else user_input
        return self._show(step, _sensors_schema(), suggested, errors)

    async def _async_units(
        self, step: str, fields: tuple[str, ...], user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        chosen = [field for field in fields if self.values.get(field)]
        if not chosen:
            return await self._async_done(step)
        states = {field: self.hass.states.get(self.values[field]) for field in chosen}
        errors = {}
        if user_input is not None:
            for field in chosen:
                key = unit_key(field)
                self.values.pop(key, None)
                if user_input[key] != AS_REPORTED:
                    self.values[key] = user_input[key]
                # An offline sensor may not report its unit.
                elif (
                    number(states[field]) is not None
                    and factor(field, unit_in_use(self.values, field, states[field]))
                    is None
                ):
                    errors[key] = "choose_unit"
            if not errors:
                return await self._async_done(step)
        return self._show(
            step,
            _units_schema(chosen),
            {unit_key(f): self.values.get(unit_key(f), AS_REPORTED) for f in chosen},
            errors,
            {
                f"{field}_reading": describe(self.values, field, states.get(field))
                for field in fields
            },
        )

    async def async_step_units(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show what the sensors report and how it is understood."""
        return await self._async_units("units", UNIT_FIELDS, user_input)

    async def async_step_charging(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the phones and the rules."""
        errors = {}
        if user_input is not None:
            lowest, highest = map(user_input.get, (CONF_MIN_POWER, CONF_MAX_POWER))
            if lowest and highest and highest < lowest:
                errors[CONF_MAX_POWER] = "max_below_min"
            else:
                self._replace(CHARGING_FIELDS, user_input)
                return await self._async_done("charging")
        schema = _charging_schema(self.hass, self.values.get(CONF_PHONES, []))
        values = self.values if user_input is None else user_input
        return self._show("charging", schema, values, errors)

    async def async_step_price(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask where the electricity price comes from."""
        errors = {}
        if user_input is not None:
            errors = _check_entities(self.hass, user_input, PRICE_SENSORS)
            address = user_input.get(CONF_PRICE_URL)
            if address and not _is_web_address(address):
                errors[CONF_PRICE_URL] = "wrong_url"
            if not errors:
                self._replace(PRICE_FIELDS, user_input)
                return await self.async_step_price_units()
        return self._show(
            "price",
            _PRICE_SCHEMA,
            self.values if user_input is None else user_input,
            errors,
            {"price_example": PRICE_EXAMPLE},
        )

    async def async_step_price_units(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show what the price sensors report and how it is understood."""
        return await self._async_units("price_units", PRICE_SENSORS, user_input)


class EvChargingLogConfigFlow(_Steps, ConfigFlow, domain=DOMAIN):
    """First setup."""

    def __init__(self) -> None:
        """Start with the suggested settings."""
        self.values = dict(DEFAULTS)

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the sensors."""
        return await self._async_sensors("user", user_input)

    async def _async_done(self, step: str) -> ConfigFlowResult:
        if step == "units":
            return await self.async_step_charging()
        if step == "charging":
            return await self.async_step_price()
        return self.async_create_entry(
            title="EV Charging Log", data={}, options=self.values
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> EvChargingLogOptionsFlow:
        """Return the options screens."""
        return EvChargingLogOptionsFlow()


class EvChargingLogOptionsFlow(_Steps, OptionsFlowWithReload):
    """Later changes."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Let the owner choose what to change."""
        self.values = dict(self.config_entry.options)
        return self.async_show_menu(
            step_id="init", menu_options=["sensors", "charging", "price"]
        )

    async def async_step_sensors(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the sensors in use."""
        return await self._async_sensors("sensors", user_input)

    async def _async_done(self, step: str) -> ConfigFlowResult:
        return self.async_create_entry(data=self.values)
