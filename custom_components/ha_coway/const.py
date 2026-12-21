"""Constants for the Coway integration."""

from homeassistant.const import Platform

DOMAIN = "ha_coway"

# Coway issues one client id per application for the Coway ID device flow.
# The production id goes here once Coway has issued it. While it is empty,
# the setup form asks for a client id, which is how a development id is used
# without ever putting it into the repository.
CLIENT_ID = ""
# Shown to the user on Coway's approval screen.
DEVICE_NAME = "Home Assistant Coway"

CONF_CLIENT_ID = "client_id"
# Stable identifier of this installation's sign-in. Re-using it on a new
# sign-in updates the existing one instead of taking another account slot.
CONF_DEVICE_ID = "device_id"
CONF_TOKENS = "tokens"
CONF_POLLING_INTERVAL = "polling_interval"
DEFAULT_POLLING_INTERVAL = 60
# Coway asks integrations to poll a purifier at most once a minute.
MIN_POLLING_INTERVAL = 60
MAX_POLLING_INTERVAL = 600

# Delay (seconds) after a command before polling cloud for updated state.
# 3s gives the Coway cloud time to receive the device ack before we re-fetch.
COMMAND_REFRESH_DELAY = 3
# Delay (seconds) between sequential API commands chained client-side
# (e.g. power on followed by set speed). 2s avoids the second command racing
# the device-side state transition triggered by the first.
COMMAND_CHAIN_DELAY = 2

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.FAN,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
]
