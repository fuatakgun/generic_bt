# generic_bt

Generic Bluetooth Integration for Home Assistant.

Talk to any BLE device over GATT from an automation or a script: you give a
characteristic UUID and hex bytes, the integration connects and writes them.
Nothing about the device is assumed, so it also works for devices no
integration supports.

Discussion thread: https://community.home-assistant.io/t/generic-bluetooth-integration/648952

## What you get

Add a device from **Settings -> Devices & Services -> Add Integration -> Generic
Bluetooth**. Each device becomes one binary sensor: `on` while the GATT link is
open, `off` when it is closed. Its attributes hold the address and the last
value written and read.

Four services target that entity:

| Service | Does | Returns |
|---|---|---|
| `generic_bt.write_gatt` | writes hex bytes into a characteristic | - |
| `generic_bt.read_gatt` | reads a characteristic | uuid, hex, bytes, text |
| `generic_bt.discover_services` | lists every service and characteristic | service, characteristic, handle, properties |
| `generic_bt.disconnect` | drops the link now | - |

### Find the UUIDs

Start with `discover_services`, which asks the device itself:

```yaml
action: generic_bt.discover_services
target:
  entity_id: binary_sensor.my_device
```

```yaml
characteristics:
  - service: 0000fff0-0000-1000-8000-00805f9b34fb
    characteristic: d44bc439-abfd-45a2-b575-925416129600
    handle: 6
    properties: [write-without-response, write]
    description: Unknown
```

A characteristic with `write` or `write-without-response` takes commands. One
with `read` can be read. nRF Connect or LightBlue show the same table, and the
bytes to send usually come from a sniffer log or from the vendor app.

### Send a command

```yaml
action: generic_bt.write_gatt
target:
  entity_id: binary_sensor.my_device
data:
  target_uuid: d44bc439-abfd-45a2-b575-925416129600
  data: 84dd5042374150897ac82f39110968a8
```

Short UUIDs work too (`ffe1` means `0000ffe1-0000-1000-8000-00805f9b34fb`), and
`7e 07 04 ff`, `7e:07:04:ff` and `7e0704ff` are the same payload.

The write type is chosen from the characteristic's own properties. Force it with
the optional `response: true` or `response: false` field.

### Read a value back

```yaml
action: generic_bt.read_gatt
target:
  entity_id: binary_sensor.my_device
data:
  target_uuid: 2a00
response_variable: value
```

`value` then holds `uuid`, `hex`, `bytes` and `text`.

## The connection, and why it is dropped

The link opens on the first command and closes again after 30 seconds of
inactivity. That delay is the only option: **Settings -> Devices & Services ->
Generic Bluetooth -> Configure**. `0` keeps the link open for good.

Holding a link is rarely free. Many cheap devices stop advertising while a
client is connected, and a device that stops advertising is marked unavailable
by Home Assistant. It also occupies one of the three connection slots on an
ESPHome Bluetooth proxy. Dropping the link after each burst of commands avoids
both.

For the same reason the entity reports itself available for as long as the
config entry is loaded, instead of following the advertisements: Home Assistant
removes unavailable entities from entity service targets, so a write to a silent
device would be dropped without an error. A device that is really gone now fails
with a connect error you can see in the log and in the UI.

## Errors

Every failure raises a real error with the address and the UUID in the message:

- `GenericBTTimeout` - the device did not answer in time
- `GenericBTBleakError` - the Bluetooth stack refused the connection or the write
- `GenericBTError` - the UUID, the hex payload or the characteristic is wrong

Turn on debug logging to follow the connects, writes and disconnects:

```yaml
logger:
  logs:
    custom_components.generic_bt: debug
```

## Warning

Writing unknown bytes to an unknown characteristic can brick a device. Send
values you have seen the vendor app send.
