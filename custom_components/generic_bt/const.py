"""Constants"""
from enum import Enum

import voluptuous as vol

import homeassistant.helpers.config_validation as cv
from homeassistant.helpers.config_validation import make_entity_service_schema

DOMAIN = "generic_bt"
DEVICE_STARTUP_TIMEOUT_SECONDS = 30

CONF_DISCONNECT_DELAY = "disconnect_delay"
DEFAULT_DISCONNECT_DELAY = 30


class Schema(Enum):
    """General used service schema definition"""

    WRITE_GATT = make_entity_service_schema(
        {
            vol.Required("target_uuid"): cv.string,
            vol.Required("data"): cv.string,
            vol.Optional("response"): cv.boolean,
        }
    )
    READ_GATT = make_entity_service_schema(
        {
            vol.Required("target_uuid"): cv.string
        }
    )
    NO_ARGS = make_entity_service_schema({})
