"""DataUpdateCoordinator for the Coway integration."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Iterator, Mapping
from contextlib import contextmanager
from datetime import timedelta
from time import monotonic
from typing import Any

from aiohttp import ClientSession
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from pycoway import (
    AuthError,
    CowayClient,
    CowayDeviceFlow,
    CowayError,
    DeviceFlowAuth,
    DeviceFlowTokens,
    PurifierData,
    RateLimited,
)

from .const import (
    CLIENT_ID,
    CONF_DEVICE_ID,
    CONF_POLLING_INTERVAL,
    CONF_TOKENS,
    DEFAULT_POLLING_INTERVAL,
    DEVICE_NAME,
    DOMAIN,
    MIN_POLLING_INTERVAL,
    STATUS_REPORT_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)

type CowayConfigEntry = ConfigEntry[CowayDataUpdateCoordinator]


@contextmanager
def _translate_coway_errors(context: str) -> Iterator[None]:
    """Map pycoway errors to the exceptions the coordinator must raise.

    Only an ended sign-in raises ConfigEntryAuthFailed; transient failures
    (connection issues, rate limiting, server maintenance) raise UpdateFailed
    so the request is retried instead of asking the user to sign in again.
    """
    try:
        yield
    except AuthError as err:
        raise ConfigEntryAuthFailed(
            translation_domain=DOMAIN,
            translation_key="auth_failed",
        ) from err
    except RateLimited as err:
        delay = err.retry_after
        seconds = min(max(delay, 30), 86400) if delay is not None else 900
        raise UpdateFailed("Coway rate limit reached", retry_after=seconds) from err
    except CowayError as err:
        raise UpdateFailed(f"{context}: {err}") from err


def stored_tokens(data: Mapping[str, Any]) -> DeviceFlowTokens:
    """Read the sign-in from entry data.

    Entries created with a Coway password have none, and Coway no longer
    accepts that login from integrations, so they have to sign in again.
    """
    try:
        return DeviceFlowTokens.from_dict(data[CONF_TOKENS])
    except (KeyError, TypeError, ValueError) as err:
        raise ConfigEntryAuthFailed(
            translation_domain=DOMAIN,
            translation_key="sign_in_required",
        ) from err


def build_device_flow(
    hass: HomeAssistant, data: Mapping[str, Any], session: ClientSession
) -> CowayDeviceFlow:
    """Create the Coway ID client for an entry."""
    return CowayDeviceFlow(
        CLIENT_ID,
        session=session,
        device_id=data.get(CONF_DEVICE_ID),
        device_name=DEVICE_NAME,
    )


class CowayDataUpdateCoordinator(DataUpdateCoordinator[PurifierData]):
    """Coordinator that fetches purifier data from the Coway API."""

    config_entry: CowayConfigEntry

    def __init__(self, hass: HomeAssistant, entry: CowayConfigEntry) -> None:
        """Initialize the coordinator."""
        # Intervals under a minute were allowed before Coway set the limit.
        polling_interval = max(
            entry.options.get(CONF_POLLING_INTERVAL, DEFAULT_POLLING_INTERVAL),
            MIN_POLLING_INTERVAL,
        )
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(seconds=polling_interval),
            config_entry=entry,
        )
        session = async_create_clientsession(hass)
        self.device_flow = build_device_flow(hass, entry.data, session)
        self.auth = DeviceFlowAuth(
            self.device_flow,
            stored_tokens(entry.data),
            on_tokens_updated=self._async_save_tokens,
        )
        self.client = CowayClient(
            self.auth,
            session=session,
            on_token_rejected=self.auth.token_rejected,
            # Passing it spares pycoway detecting the system timezone, which
            # reads files inside the event loop.
            timezone=hass.config.time_zone,
        )
        # Control commands are serialized against polling so a poll that is
        # already in flight cannot complete after a command and overwrite the
        # optimistic entity state with pre-command data.
        self._client_lock = asyncio.Lock()
        # When each purifier with a running timer last reported on request.
        self._status_reports: dict[str, float] = {}

    async def async_run_command(self, command: Awaitable[None]) -> None:
        """Run a control command serialized against polling."""
        async with self._client_lock:
            await command

    async def _async_save_tokens(self, tokens: DeviceFlowTokens) -> None:
        """Persist refreshed tokens.

        Coway rotates the refresh token, so the entry must always hold the
        newest one: a stale one would end the sign-in after a restart.
        """
        self.hass.config_entries.async_update_entry(
            self.config_entry,
            data={**self.config_entry.data, CONF_TOKENS: tokens.as_dict()},
        )

    async def _async_setup(self) -> None:
        """Load the account with the stored sign-in."""
        with _translate_coway_errors("Error connecting to the Coway API"):
            await self.client.login()

    async def _async_update_data(self) -> PurifierData:
        """Fetch the latest purifier data."""
        with _translate_coway_errors("Error fetching purifier data"):
            async with self._client_lock:
                data = await self.client.devices.refresh()
                await self._async_request_status_reports(data)
                return data

    async def _async_request_status_reports(self, data: PurifierData) -> None:
        """Keep the time left on a running off timer from standing still.

        The answer arrives with the next poll. Setting the timer makes the
        purifier report by itself, so the first request waits a full interval.
        """
        now = monotonic()
        for device_id, purifier in data.purifiers.items():
            if not (purifier.network_status and purifier.timer_remaining):
                self._status_reports.pop(device_id, None)
                continue
            last = self._status_reports.setdefault(device_id, now)
            if now - last < STATUS_REPORT_INTERVAL:
                continue
            self._status_reports[device_id] = now
            try:
                await self.client.devices.for_state(purifier).request_status_report()
            except CowayError as err:
                # Only the countdown depends on this, so it must neither fail
                # the update nor ask the user to sign in again.
                _LOGGER.debug("Could not request a status report: %s", err)
