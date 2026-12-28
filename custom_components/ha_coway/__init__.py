"""The Coway integration."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import DOMAIN, PLATFORMS
from .coordinator import (
    CowayConfigEntry,
    CowayDataUpdateCoordinator,
    build_device_flow,
    stored_tokens,
)

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass: HomeAssistant, entry: CowayConfigEntry) -> None:
    """Set up Coway from a config entry."""
    coordinator = CowayDataUpdateCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(
        coordinator.async_add_listener(
            lambda: _async_update_firmware_versions(hass, entry)
        )
    )


@callback
def _async_update_firmware_versions(
    hass: HomeAssistant, entry: CowayConfigEntry
) -> None:
    """Keep each purifier's firmware version in the device registry current.

    Entities set it only when they are created, so a firmware update, or a
    first poll that could not read the version, would otherwise leave it
    stale until a restart. An unknown version keeps the last known one.
    """
    dev_reg = dr.async_get(hass)
    for device_id, purifier in entry.runtime_data.data.purifiers.items():
        if purifier.mcu_version is None:
            continue
        device = dev_reg.async_get_device_by_identifier(
            (DOMAIN, device_id), entry.entry_id
        )
        if device is not None and device.sw_version != purifier.mcu_version:
            dev_reg.async_update_device(device.id, sw_version=purifier.mcu_version)


async def async_unload_entry(hass: HomeAssistant, entry: CowayConfigEntry) -> None:
    """Unload a config entry."""
    await hass.config_entries.async_unload_platforms_or_raise(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: CowayConfigEntry) -> None:
    """Sign out of Coway when the integration is removed.

    Best effort: if Coway cannot be reached, the sign-in simply stays listed
    on the account until it expires.
    """
    try:
        tokens = stored_tokens(entry.data)
        flow = build_device_flow(hass, entry.data, async_get_clientsession(hass))
    except ConfigEntryAuthFailed:
        return
    await flow.revoke(tokens)


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: CowayConfigEntry, device_entry: dr.DeviceEntry
) -> bool:
    """Allow deleting a purifier the Coway account no longer reports.

    Purifiers missing from an update are kept on purpose, since they may
    only be unreachable, so this is how a sold or unpaired one is removed.
    Without a loaded entry there is no device list to check against, so
    removal is refused rather than guessed.
    """
    if entry.state is not ConfigEntryState.LOADED:
        return False
    snapshot = entry.runtime_data.data
    # A failed poll is not evidence that the account unpaired this device.
    current_ids = set(snapshot.purifiers).union(snapshot.failed_device_ids)
    return not any(
        domain == DOMAIN and device_id in current_ids
        for domain, device_id in device_entry.identifiers
    )


async def async_migrate_entry(hass: HomeAssistant, entry: CowayConfigEntry) -> None:
    """Migrate old config entries.

    v1 -> v2: fan entity unique_ids changed from ``<device_id>`` to
    ``<device_id>_purifier`` to avoid potential collisions with other
    platforms keyed off ``device_id``.

    v2 -> v3: sign-in moved from a Coway password to the Coway ID device
    flow. Nothing can be converted, so the entry keeps its data and asks the
    user to sign in again on setup.
    """
    if entry.version == 1:

        @callback
        def _migrate_unique_id(
            entity_entry: er.RegistryEntry,
        ) -> dict[str, str] | None:
            if (
                entity_entry.domain == Platform.FAN
                and not entity_entry.unique_id.endswith("_purifier")
            ):
                return {"new_unique_id": f"{entity_entry.unique_id}_purifier"}
            return None

        await er.async_migrate_entries(hass, entry.entry_id, _migrate_unique_id)
        hass.config_entries.async_update_entry(entry, version=2)
        _LOGGER.info("Migrated Coway config entry %s to version 2", entry.entry_id)

    if entry.version == 2:
        hass.config_entries.async_update_entry(entry, version=3)
        _LOGGER.info("Migrated Coway config entry %s to version 3", entry.entry_id)
