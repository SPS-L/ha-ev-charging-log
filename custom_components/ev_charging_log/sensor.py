"""The main figures as sensors."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, UnitOfEnergy, UnitOfEnergyDistance
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .coordinator import Coordinator, EvConfigEntry
from .core.health import health


@dataclass(frozen=True, kw_only=True)
class EvSensorDescription(SensorEntityDescription):
    """A sensor and the way to work out its value."""

    value: Callable[[Coordinator], float | None]


def _figure(view: str, name: str, factor: float = 1) -> Callable[[Coordinator], float | None]:
    def value(coordinator: Coordinator) -> float | None:
        figure = getattr(coordinator.period(view, dt_util.now().date()), name)
        return None if figure is None else figure * factor

    return value


def _period_sensors(view: str) -> tuple[EvSensorDescription, ...]:
    return (
        EvSensorDescription(
            key=f"kwh_per_100km_{view}",
            value=_figure(view, "kwh_per_100km"),
            device_class=SensorDeviceClass.ENERGY_DISTANCE,
            native_unit_of_measurement=UnitOfEnergyDistance.KILO_WATT_HOUR_PER_100_KM,
            state_class=SensorStateClass.MEASUREMENT,
            suggested_display_precision=1,
        ),
        EvSensorDescription(
            key=f"co2_per_100km_{view}",
            value=_figure(view, "co2_per_100km"),
            native_unit_of_measurement="g/100km",
            state_class=SensorStateClass.MEASUREMENT,
            suggested_display_precision=0,
            icon="mdi:molecule-co2",
        ),
        EvSensorDescription(
            key=f"cost_per_100km_{view}",
            value=_figure(view, "cost_per_100km"),
            native_unit_of_measurement="EUR/100km",
            state_class=SensorStateClass.MEASUREMENT,
            suggested_display_precision=2,
            icon="mdi:currency-eur",
        ),
        EvSensorDescription(
            key=f"solar_share_{view}",
            value=_figure(view, "solar_share", 100),
            native_unit_of_measurement=PERCENTAGE,
            state_class=SensorStateClass.MEASUREMENT,
            suggested_display_precision=0,
            icon="mdi:solar-power",
        ),
    )


SENSORS = (
    *_period_sensors("month"),
    *_period_sensors("lifetime"),
    EvSensorDescription(
        key="battery_health",
        value=lambda c: health(c.store.records).percent,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        icon="mdi:battery-heart-variant",
    ),
    EvSensorDescription(
        key="session_energy",
        value=lambda c: c.current.energy_kwh if c.current else None,
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=1,
    ),
    EvSensorDescription(
        key="missing_entries",
        value=lambda c: len(c.missing),
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:pencil-plus",
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EvConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the sensors."""
    async_add_entities(EvSensor(entry.runtime_data, s) for s in SENSORS)


class EvSensor(SensorEntity):
    """One figure of the log."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    entity_description: EvSensorDescription

    def __init__(self, coordinator: Coordinator, description: EvSensorDescription) -> None:
        """Create the sensor."""
        self._coordinator = coordinator
        self.entity_description = description
        self._attr_translation_key = description.key
        self._attr_unique_id = f"{DOMAIN}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, DOMAIN)},
            name="EV charging",
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def native_value(self) -> float | None:
        """The value from the current log."""
        return self.entity_description.value(self._coordinator)

    async def async_added_to_hass(self) -> None:
        """Follow the log."""
        self.async_on_remove(
            self._coordinator.add_listener(self.async_write_ha_state)
        )
