"""device_tracker platform for gpsd_local: GPS position on the HA map."""

from __future__ import annotations

from typing import Any

from homeassistant.components.device_tracker.config_entry import TrackerEntity
from homeassistant.components.device_tracker.const import SourceType
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import GpsdConfigEntry
from .const import DOMAIN
from .coordinator import GpsdCoordinator


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GpsdConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the gpsd device tracker entity."""
    async_add_entities([GpsdTracker(entry.runtime_data, entry)])


class GpsdTracker(CoordinatorEntity[GpsdCoordinator], TrackerEntity):
    """GPS device tracker entity powered by gpsd."""

    _attr_has_entity_name = True
    _attr_name = None
    _attr_source_type = SourceType.GPS

    def __init__(self, coordinator: GpsdCoordinator, entry: GpsdConfigEntry) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}-tracker"
        host = entry.data[CONF_HOST]
        port = entry.data[CONF_PORT]
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=f"gpsd @ {host}:{port}",
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def latitude(self) -> float | None:
        return self.coordinator.data.latitude

    @property
    def longitude(self) -> float | None:
        return self.coordinator.data.longitude

    @property
    def location_accuracy(self) -> float:
        return self.coordinator.data.locationAccuracy

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self.coordinator.data
        attrs: dict[str, Any] = {}
        if data.speed is not None:
            attrs["speed"] = round(data.speed, 2)
        if data.altitude is not None:
            attrs["altitude"] = round(data.altitude, 1)
        if data.climb is not None:
            attrs["climb"] = round(data.climb, 2)
        if data.heading is not None:
            attrs["heading"] = round(data.heading, 1)
        if data.time is not None:
            attrs["gps_time"] = data.time
        return attrs
