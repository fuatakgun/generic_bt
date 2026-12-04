"""Generic BT device."""
from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Callable
from typing import Any
from uuid import UUID

from bleak import BleakClient
from bleak.backends.device import BLEDevice
from bleak_retry_connector import BLEAK_EXCEPTIONS, establish_connection

_LOGGER = logging.getLogger(__name__)

BASE_UUID_SUFFIX = "-0000-1000-8000-00805f9b34fb"
DEFAULT_DISCONNECT_DELAY = 30
MAX_CONNECT_ATTEMPTS = 3
SEPARATORS = re.compile(r"[\s:,\-_]")


class GenericBTError(Exception):
    """Base error raised by this integration."""


class GenericBTTimeout(GenericBTError):
    """Raised when an operation did not finish in time."""


class GenericBTBleakError(GenericBTError):
    """Raised when the Bluetooth stack reported an error."""


def normalize_uuid(value: str) -> str:
    """Return the full 128-bit form of a characteristic UUID.

    Accepts the short 16-bit form (``ffe1``), the 32-bit form and the full
    128-bit form, with or without braces.
    """
    uuid = SEPARATORS.sub("", str(value)).strip("{}").lower()
    if uuid.startswith("0x"):
        uuid = uuid[2:]
    try:
        if len(uuid) in (4, 8):
            return f"{int(uuid, 16):08x}{BASE_UUID_SUFFIX}"
        return str(UUID(uuid))
    except ValueError as err:
        raise GenericBTError(f"{value!r} is not a valid characteristic UUID") from err


def parse_hex(data: str) -> bytes:
    """Return the bytes described by a hex string.

    Spaces, colons, commas, dashes and a leading ``0x`` are ignored, so
    ``7e0704ff``, ``7e 07 04 ff`` and ``7e:07:04:ff`` are the same payload.
    """
    cleaned = SEPARATORS.sub("", str(data))
    if cleaned.lower().startswith("0x"):
        cleaned = cleaned[2:]
    try:
        return bytes.fromhex(cleaned)
    except ValueError as err:
        raise GenericBTError(f"{data!r} is not a hex byte string") from err


class GenericBTDevice:
    """Talk to one BLE device over GATT.

    The link is opened on the first command and dropped again after
    ``disconnect_delay`` seconds of inactivity. That matters: many cheap
    devices stop advertising while a client is connected, and Home Assistant
    marks an entity unavailable when the advertisements stop.
    """

    def __init__(
        self,
        ble_device: BLEDevice,
        disconnect_delay: float = DEFAULT_DISCONNECT_DELAY,
    ) -> None:
        """Initialize the device."""
        self._ble_device = ble_device
        self._client: BleakClient | None = None
        self._lock = asyncio.Lock()
        self._disconnect_delay = disconnect_delay
        self._disconnect_timer: asyncio.TimerHandle | None = None
        self._disconnect_task: asyncio.Task | None = None
        self._disconnect_callbacks: list[Callable[[], None]] = []
        self.last_read: dict[str, Any] | None = None
        self.last_write: dict[str, Any] | None = None

    @property
    def address(self) -> str:
        """Return the Bluetooth address."""
        return self._ble_device.address

    @property
    def connected(self) -> bool:
        """Return True while a GATT link is really open."""
        return self._client is not None and self._client.is_connected

    def set_ble_device(self, ble_device: BLEDevice) -> None:
        """Store the newest BLEDevice so the next connect takes the best path."""
        self._ble_device = ble_device

    def register_disconnect_callback(self, callback: Callable[[], None]) -> None:
        """Register a callback fired after the link is dropped."""
        self._disconnect_callbacks.append(callback)

    async def update(self) -> None:
        """No-op: a generic device has no known state characteristic."""

    def update_from_advertisement(self, advertisement: Any) -> None:
        """No-op: advertisement layout is device specific."""

    async def get_client(self) -> BleakClient:
        """Return a connected client, connecting on demand."""
        async with self._lock:
            if self._client is not None and self._client.is_connected:
                _LOGGER.debug("%s: connection reused", self.address)
            else:
                await self._connect()
        assert self._client is not None
        return self._client

    async def _connect(self) -> None:
        """Open the GATT link."""
        _LOGGER.debug("%s: connecting", self.address)
        try:
            self._client = await establish_connection(
                client_class=BleakClient,
                device=self._ble_device,
                name=self.address,
                disconnected_callback=self._handle_disconnect,
                max_attempts=MAX_CONNECT_ATTEMPTS,
            )
        except asyncio.TimeoutError as err:
            self._client = None
            _LOGGER.debug("%s: timeout on connect", self.address, exc_info=True)
            raise GenericBTTimeout(f"{self.address}: timeout on connect") from err
        except BLEAK_EXCEPTIONS as err:
            self._client = None
            _LOGGER.debug("%s: error on connect", self.address, exc_info=True)
            raise GenericBTBleakError(f"{self.address}: error on connect: {err}") from err
        _LOGGER.debug("%s: connected", self.address)

    async def write_gatt(
        self, target_uuid: str, data: str, response: bool | None = None
    ) -> dict[str, Any]:
        """Write bytes to a characteristic.

        ``response`` picks the write type. Left empty, bleak picks the one the
        characteristic actually supports, which is what most devices need.
        """
        uuid = normalize_uuid(target_uuid)
        payload = parse_hex(data)
        client = await self.get_client()
        characteristic = client.services.get_characteristic(uuid)
        if characteristic is None:
            raise GenericBTError(f"{self.address} has no characteristic {uuid}")
        try:
            await client.write_gatt_char(characteristic, payload, response)
        except asyncio.TimeoutError as err:
            raise GenericBTTimeout(f"{self.address}: timeout writing {uuid}") from err
        except BLEAK_EXCEPTIONS as err:
            raise GenericBTBleakError(
                f"{self.address}: failed to write {uuid}: {err}"
            ) from err
        self.last_write = {"uuid": uuid, "hex": payload.hex()}
        _LOGGER.debug("%s: wrote %s to %s", self.address, payload.hex(), uuid)
        self._reset_disconnect_timer()
        return dict(self.last_write)

    async def read_gatt(self, target_uuid: str) -> dict[str, Any]:
        """Read a characteristic and return the value."""
        uuid = normalize_uuid(target_uuid)
        client = await self.get_client()
        try:
            value = bytes(await client.read_gatt_char(uuid))
        except asyncio.TimeoutError as err:
            raise GenericBTTimeout(f"{self.address}: timeout reading {uuid}") from err
        except BLEAK_EXCEPTIONS as err:
            raise GenericBTBleakError(
                f"{self.address}: failed to read {uuid}: {err}"
            ) from err
        self.last_read = {
            "uuid": uuid,
            "hex": value.hex(),
            "bytes": list(value),
            "text": value.decode("utf-8", "replace"),
        }
        _LOGGER.debug("%s: read %s from %s", self.address, value.hex(), uuid)
        self._reset_disconnect_timer()
        return dict(self.last_read)

    async def gatt_table(self) -> list[dict[str, Any]]:
        """Return every characteristic the device exposes."""
        client = await self.get_client()
        table = [
            {
                "service": service.uuid,
                "characteristic": characteristic.uuid,
                "handle": characteristic.handle,
                "properties": list(characteristic.properties),
                "description": characteristic.description,
            }
            for service in client.services
            for characteristic in service.characteristics
        ]
        self._reset_disconnect_timer()
        return table

    async def stop(self) -> None:
        """Drop the link. Kept under the old name as well."""
        await self.disconnect()

    async def disconnect(self) -> None:
        """Close the GATT link so the device can advertise again."""
        self._cancel_disconnect_timer()
        async with self._lock:
            client, self._client = self._client, None
        if client is None:
            return
        _LOGGER.debug("%s: disconnecting", self.address)
        try:
            await client.disconnect()
        except BLEAK_EXCEPTIONS as err:
            _LOGGER.debug("%s: error on disconnect: %s", self.address, err)
        self._notify_disconnected()

    def _handle_disconnect(self, client: BleakClient) -> None:
        """Handle a link the device or the proxy dropped."""
        if client is not self._client:
            return
        _LOGGER.debug("%s: disconnected by the device", self.address)
        self._client = None
        self._cancel_disconnect_timer()
        self._notify_disconnected()

    def _notify_disconnected(self) -> None:
        """Tell listeners the link is gone."""
        for callback in self._disconnect_callbacks:
            try:
                callback()
            except Exception:  # pylint: disable=broad-except
                _LOGGER.exception("%s: error in disconnect callback", self.address)

    def _reset_disconnect_timer(self) -> None:
        """Start the idle countdown again after a successful command."""
        self._cancel_disconnect_timer()
        if not self._disconnect_delay:
            return
        self._disconnect_timer = asyncio.get_running_loop().call_later(
            self._disconnect_delay, self._disconnect_when_idle
        )

    def _cancel_disconnect_timer(self) -> None:
        """Stop the idle countdown."""
        if self._disconnect_timer is not None:
            self._disconnect_timer.cancel()
            self._disconnect_timer = None

    def _disconnect_when_idle(self) -> None:
        """Disconnect after the idle delay expired."""
        self._disconnect_timer = None
        _LOGGER.debug("%s: idle for %ss", self.address, self._disconnect_delay)
        self._disconnect_task = asyncio.create_task(self.disconnect())
