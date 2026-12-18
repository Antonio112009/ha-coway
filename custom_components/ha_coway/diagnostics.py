"""Diagnostics support for the Coway integration."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant

from .const import CONF_CLIENT_ID, CONF_TOKENS
from .coordinator import CowayConfigEntry

TO_REDACT = {
    CONF_PASSWORD,
    CONF_USERNAME,
    # The whole sign-in, and the pieces of it in case one is ever logged
    # outside that key.
    CONF_TOKENS,
    CONF_CLIENT_ID,
    "token",
    "access_token",
    "refresh_token",
    "id_token",
    "client_secret",
    "name",
    "title",
    "unique_id",
    "device_id",
    "place_id",
    # Coway order/contract number and the location codes Coway uses for
    # outdoor air quality (administrative district, monitoring station).
    "order_no",
    "admdong_cd",
    "station_cd",
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: CowayConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    coordinator = entry.runtime_data
    return async_redact_data(
        {
            "entry": entry.as_dict(),
            "purifiers": {
                f"purifier_{i}": asdict(purifier)
                for i, purifier in enumerate(coordinator.data.purifiers.values(), 1)
            },
        },
        TO_REDACT,
    )
