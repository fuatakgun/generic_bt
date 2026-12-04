"""Support for Generic BT binary sensor."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, SupportsResponse
from homeassistant.helpers import entity_platform
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, Schema
from .coordinator import GenericBTCoordinator
from .entity import GenericBTEntity


# Initialize the logger
_LOGGER = logging.getLogger(__name__)
PARALLEL_UPDATES = 0


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    """Set up Generic BT device based on a config entry."""
    coordinator: GenericBTCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([GenericBTBinarySensor(coordinator)])

    platform = entity_platform.async_get_current_platform()
    platform.async_register_entity_service("write_gatt", Schema.WRITE_GATT.value, "write_gatt")
    platform.async_register_entity_service(
        "read_gatt",
        Schema.READ_GATT.value,
        "read_gatt",
        supports_response=SupportsResponse.OPTIONAL,
    )
    platform.async_register_entity_service(
        "discover_services",
        Schema.NO_ARGS.value,
        "discover_services",
        supports_response=SupportsResponse.ONLY,
    )
    platform.async_register_entity_service("disconnect", Schema.NO_ARGS.value, "disconnect")


class GenericBTBinarySensor(GenericBTEntity, BinarySensorEntity):
    """Representation of a Generic BT Binary Sensor."""

    _attr_name = None

    @property
    def is_on(self) -> bool:
        """Return True while the GATT link is open."""
        return self._device.connected

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the address and the last values that crossed the link."""
        return {
            "address": self._device.address,
            "last_write": self._device.last_write,
            "last_read": self._device.last_read,
        }

    async def write_gatt(self, target_uuid: str, data: str, response: bool | None = None) -> None:
        """Write hex bytes into a characteristic."""
        await self._device.write_gatt(target_uuid, data, response)
        self.async_write_ha_state()

    async def read_gatt(self, target_uuid: str) -> dict[str, Any]:
        """Read a characteristic and return the value to the caller."""
        value = await self._device.read_gatt(target_uuid)
        self.async_write_ha_state()
        return value

    async def discover_services(self) -> dict[str, Any]:
        """Return every characteristic the device exposes."""
        characteristics = await self._device.gatt_table()
        self.async_write_ha_state()
        return {"characteristics": characteristics}

    async def disconnect(self) -> None:
        """Drop the link now instead of waiting for the idle delay."""
        await self._device.disconnect()
        self.async_write_ha_state()
