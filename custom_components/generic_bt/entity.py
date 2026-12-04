"""An abstract class common to all Generic BT entities."""
from __future__ import annotations

import logging

from homeassistant.components.bluetooth.passive_update_coordinator import PassiveBluetoothCoordinatorEntity
from homeassistant.core import callback
from homeassistant.helpers import device_registry as dr

from .coordinator import GenericBTCoordinator
from .generic_bt_api.device import GenericBTDevice

_LOGGER = logging.getLogger(__name__)

class GenericBTEntity(PassiveBluetoothCoordinatorEntity[GenericBTCoordinator]):
    """Generic entity encapsulating common features of Generic BT device."""

    _device: GenericBTDevice
    _attr_has_entity_name = True

    def __init__(self, coordinator: GenericBTCoordinator) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        self._device = coordinator.device
        self._address = coordinator.ble_device.address
        self._attr_unique_id = coordinator.base_unique_id
        self._attr_device_info = {
            "connections":{(dr.CONNECTION_BLUETOOTH, self._address)},
            "name":coordinator.device_name
        }

    async def async_added_to_hass(self) -> None:
        """Register for link state changes."""
        await super().async_added_to_hass()
        self._device.register_disconnect_callback(self._handle_device_disconnect)

    @callback
    def _handle_device_disconnect(self) -> None:
        """Write the new state once the link is gone."""
        self.async_write_ha_state()

    @property
    def available(self) -> bool:
        """Return True for as long as the config entry is loaded.

        Availability deliberately does not follow the advertisements. Many
        devices stop advertising while a client is connected, and Home
        Assistant removes unavailable entities from entity service targets,
        which turns every write_gatt call into a silent no-op. A device that is
        really gone raises a connect error instead, which the caller can see.
        """
        return True
