"""Constants for the Coway integration."""

from homeassistant.const import Platform

DOMAIN = "ha_coway"

# The id Coway issued to this integration for the Coway ID device flow. It
# names a public client, so there is no secret and Coway agreed to it being
# published here.
CLIENT_ID = "ha-plugin-atno-prd-Jka6rVyT"
# Shown to the user on Coway's approval screen.
DEVICE_NAME = "Home Assistant Coway"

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

# A purifier reports to Coway only when a state changes, so the time left on
# its off timer has to be asked for. Coway allows that at most every ten
# minutes from background polling.
STATUS_REPORT_INTERVAL = 600

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.FAN,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
]
