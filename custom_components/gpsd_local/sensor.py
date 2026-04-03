"""Sensor platform for gpsd_local: Fix-Modus and satellite counts."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import GpsdConfigEntry
from .const import DOMAIN, FIX_MODE_MAP
from .coordinator import GpsdCoordinator, GpsdData


@dataclass(frozen=True, kw_only=True)
class GpsdSensorDescription(SensorEntityDescription):
    """Describes a gpsd sensor entity."""

    valueFn: Callable[[GpsdData], StateType]


SENSOR_DESCRIPTIONS: tuple[GpsdSensorDescription, ...] = (
    GpsdSensorDescription(
        key="fixMode",
        translation_key="fixMode",
        entity_category=EntityCategory.DIAGNOSTIC,
        device_class=SensorDeviceClass.ENUM,
        options=list(FIX_MODE_MAP.values()),
        valueFn=lambda data: FIX_MODE_MAP.get(data.mode),
    ),
    GpsdSensorDescription(
        key="satellitesTotal",
        translation_key="satellitesTotal",
        entity_category=EntityCategory.DIAGNOSTIC,
        state_class=SensorStateClass.MEASUREMENT,
        valueFn=lambda data: data.satellitesTotal,
    ),
    GpsdSensorDescription(
        key="satellitesUsed",
        translation_key="satellitesUsed",
        entity_category=EntityCategory.DIAGNOSTIC,
        state_class=SensorStateClass.MEASUREMENT,
        valueFn=lambda data: data.satellitesUsed,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GpsdConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up gpsd sensor entities."""
    coordinator: GpsdCoordinator = entry.runtime_data
    async_add_entities(
        GpsdSensor(coordinator, entry.entry_id, description)
        for description in SENSOR_DESCRIPTIONS
    )


class GpsdSensor(CoordinatorEntity[GpsdCoordinator], SensorEntity):
    """A single gpsd sensor entity backed by the coordinator."""

    _attr_has_entity_name = True
    entity_description: GpsdSensorDescription

    def __init__(
        self,
        coordinator: GpsdCoordinator,
        entryId: str,
        description: GpsdSensorDescription,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{entryId}-{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entryId)},
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def native_value(self) -> StateType:
        return self.entity_description.valueFn(self.coordinator.data)
