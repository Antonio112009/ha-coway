"""Config flow for Coway integration.

Sign-in uses the Coway ID device flow: Home Assistant shows a code and a
link, the user approves on their phone or in a browser, and the integration
receives tokens. A Coway password is never entered into Home Assistant.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from base64 import b64encode
from collections.abc import Mapping
from contextlib import suppress
from html import escape
from typing import Any

import probatio as vol
from homeassistant.config_entries import (
    SOURCE_REAUTH,
    SOURCE_RECONFIGURE,
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.core import callback
from homeassistant.data_entry_flow import UnknownFlow
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from pycoway import (
    AuthorizationDenied,
    AuthorizationExpired,
    CowayClient,
    CowayDeviceFlow,
    CowayError,
    DeviceAuthorization,
    DeviceFlowAuth,
    DeviceFlowError,
    DeviceFlowTokens,
)

from .const import (
    CLIENT_ID,
    CONF_DEVICE_ID,
    CONF_POLLING_INTERVAL,
    CONF_TOKENS,
    DEFAULT_POLLING_INTERVAL,
    DEVICE_NAME,
    DOMAIN,
    MAX_POLLING_INTERVAL,
    MIN_POLLING_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)

DEFAULT_TITLE = "Coway"


class CowayOptionsFlowHandler(OptionsFlowWithReload):
    """Handle Coway options; the entry reloads itself when they change."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage the options."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Optional(
                        CONF_POLLING_INTERVAL,
                        default=max(
                            self.config_entry.options.get(
                                CONF_POLLING_INTERVAL, DEFAULT_POLLING_INTERVAL
                            ),
                            MIN_POLLING_INTERVAL,
                        ),
                    ): vol.All(
                        int,
                        vol.Range(min=MIN_POLLING_INTERVAL, max=MAX_POLLING_INTERVAL),
                    ),
                }
            ),
        )


class CowayConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Coway."""

    VERSION = 3

    def __init__(self) -> None:
        """Initialize the flow."""
        self._device_id: str | None = None
        self._device_flow: CowayDeviceFlow | None = None
        self._authorization: DeviceAuthorization | None = None
        self._login_task: asyncio.Task[DeviceFlowTokens] | None = None
        self._waiting = False
        self._deadline = 0.0
        self._tokens: DeviceFlowTokens | None = None
        self._email: str | None = None
        self._abort_reason = "cannot_connect"

    @staticmethod
    def async_get_options_flow(
        config_entry: ConfigEntry,
    ) -> CowayOptionsFlowHandler:
        """Get the options flow for this handler."""
        return CowayOptionsFlowHandler()

    # ------------------------------------------------------------------
    # Entry points
    # ------------------------------------------------------------------

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Start a sign-in."""
        return await self.async_step_device()

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Sign in again when the stored sign-in is no longer valid."""
        self._adopt_entry(self._get_reauth_entry())
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Explain why a new sign-in is needed before showing the code."""
        if user_input is None:
            return self.async_show_form(step_id="reauth_confirm")
        return await self.async_step_device()

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Sign in again, with the same or with another Coway account."""
        self._adopt_entry(self._get_reconfigure_entry())
        return await self.async_step_device()

    def _adopt_entry(self, entry: ConfigEntry) -> None:
        """Reuse the entry's installation id for the new sign-in."""
        if self._device_id is None:
            self._device_id = entry.data.get(CONF_DEVICE_ID)

    # ------------------------------------------------------------------
    # Device flow
    # ------------------------------------------------------------------

    async def async_step_device(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the code and wait until the user approves the sign-in."""
        if self._device_flow is None:
            self._device_id = self._device_id or str(uuid.uuid4())
            self._device_flow = CowayDeviceFlow(
                CLIENT_ID,
                session=async_get_clientsession(self.hass),
                device_id=self._device_id,
                device_name=DEVICE_NAME,
            )
            try:
                self._authorization = await self._device_flow.request_authorization()
            except DeviceFlowError as err:
                _LOGGER.error("Coway ID refused to start a sign-in: %s", err)
                return self.async_abort(reason="sign_in_refused")
            except CowayError:
                return self.async_abort(reason="cannot_connect")

        authorization = self._authorization
        assert authorization is not None  # noqa: S101 - set together with the flow

        if self._login_task is None:
            self._deadline = self.hass.loop.time() + authorization.expires_in
            self._login_task = self.hass.async_create_task(
                self._device_flow.wait_for_tokens(authorization)
            )

        if self._login_task.done():
            if (failure := self._login_task.exception()) is not None:
                self._abort_reason = _abort_reason(failure)
                return self.async_external_step_done(next_step_id="sign_in_failed")
            self._tokens = self._login_task.result()
            return self.async_external_step_done(next_step_id="finish")

        if not self._waiting:
            self._waiting = True
            self._login_task.add_done_callback(self._async_sign_in_done)

        url = authorization.verification_uri_complete or authorization.verification_uri
        # An external step leaves out the large spinner of a progress step. With
        # a real URL the dialog would open the page at once, before the user can
        # see the code or choose the phone, so the link is in the text instead.
        return self.async_external_step(
            step_id="device",
            url="",
            description_placeholders={
                "url": url,
                "code": authorization.user_code,
                "minutes": str(authorization.expires_in // 60),
                "timer": _timer(round(self._deadline - self.hass.loop.time())),
                "qr_code": _qr_code(url),
                # Translations may not contain HTML themselves.
                "center": "<center>",
                "center_end": "</center>",
            },
        )

    @callback
    def _async_sign_in_done(self, task: asyncio.Task[DeviceFlowTokens]) -> None:
        """Move the dialog on once the user has approved or the code expired."""
        if not task.cancelled():
            self.hass.async_create_task(self._async_leave_device_step())

    async def _async_leave_device_step(self) -> None:
        """Run the device step again, unless the dialog was closed meanwhile."""
        with suppress(UnknownFlow):
            await self.hass.config_entries.flow.async_configure(self.flow_id)

    @callback
    def async_remove(self) -> None:
        """Stop polling Coway when the dialog is closed."""
        if self._login_task is not None:
            self._login_task.cancel()

    async def async_step_sign_in_failed(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Leave the device step after a sign-in that did not complete."""
        return self.async_abort(reason=self._abort_reason)

    async def async_step_finish(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Check the account and store the sign-in."""
        tokens = self._tokens
        assert tokens is not None  # noqa: S101 - set before this step is reached
        assert self._device_flow is not None  # noqa: S101

        subject = tokens.subject
        if subject is None:
            return self.async_abort(reason="sign_in_refused")

        try:
            auth = DeviceFlowAuth(self._device_flow, tokens)
            client = CowayClient(
                auth,
                session=async_get_clientsession(self.hass),
                timezone=self.hass.config.time_zone,
                on_token_rejected=auth.token_rejected,
            )
            await client.login()
        except CowayError:
            return self.async_abort(reason="cannot_connect")
        title = client.email or DEFAULT_TITLE

        data = {CONF_DEVICE_ID: self._device_id, CONF_TOKENS: tokens.as_dict()}

        await self.async_set_unique_id(subject)

        if self.source == SOURCE_REAUTH:
            entry = self._get_reauth_entry()
            # An entry made with a password is keyed by its email address, so
            # its first sign-in adopts the account id. After that the account
            # may not change: another account would orphan every entity.
            if _has_account_id(entry) and entry.unique_id != subject:
                return self.async_abort(reason="wrong_account")
            if not _has_account_id(entry):
                self._abort_if_unique_id_configured()
            return self.async_update_reload_and_abort(
                entry, unique_id=subject, title=title, data=data
            )

        if self.source == SOURCE_RECONFIGURE:
            entry = self._get_reconfigure_entry()
            if entry.unique_id != subject:
                self._abort_if_unique_id_configured()
            return self.async_update_reload_and_abort(
                entry, unique_id=subject, title=title, data=data
            )

        self._abort_if_unique_id_configured()
        return self.async_create_entry(title=title, data=data)


def _qr_code(url: str) -> str:
    """Return the element the dialog's Markdown renders as a QR code.

    It is a placeholder because translations may not contain HTML. A wider
    code would not fit the dialog on a phone.
    """
    return f'<ha-qr-code data="{escape(url)}" width="140"></ha-qr-code>'


def _timer(seconds: int) -> str:
    """Return an image that counts down from ``seconds`` as mm:ss.

    The dialog cannot run a timer and only redraws when the step changes, so
    the image animates itself: each digit is a strip that moves up one row at
    a time. The delay starts a strip at the right digit, and the last row
    repeats the zero on which it stops. The colour is readable on light and
    dark themes, because an image cannot follow the theme.
    """
    seconds = max(seconds, 1)
    strips = ""
    for x, step, base in ((0, 600, 10), (20, 60, 10), (50, 10, 6), (70, 1, 10)):
        period = step * base
        start = -seconds % period
        rows = "".join(
            f'<text y="{row * 40 + 30}">{digit}</text>'
            for row, digit in enumerate([*reversed(range(base)), 0])
        )
        strips += (
            f'<svg x="{x}" width="20" height="40">'
            f'<g style="animation:m{base} {period}s steps({base}) -{start}s '
            f'{(seconds + start) // period} forwards">{rows}</g></svg>'
        )
    image = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="90" height="40" '
        'font-family="sans-serif" font-size="32" font-weight="bold" fill="#0288d1">'
        "<style>@keyframes m10{to{transform:translateY(-400px)}}"
        "@keyframes m6{to{transform:translateY(-240px)}}</style>"
        f'{strips}<text x="40" y="29">:</text></svg>'
    )
    return f'<img src="data:image/svg+xml;base64,{b64encode(image.encode()).decode()}">'


def _has_account_id(entry: ConfigEntry) -> bool:
    """Whether the entry is already keyed by a Coway account id."""
    return CONF_TOKENS in entry.data


def _abort_reason(err: BaseException) -> str:
    """Map a failed wait for approval to an abort reason."""
    if isinstance(err, AuthorizationDenied):
        return "sign_in_declined"
    if isinstance(err, AuthorizationExpired):
        return "sign_in_expired"
    if isinstance(err, DeviceFlowError):
        _LOGGER.error("Coway ID sign-in failed: %s", err)
        return "sign_in_refused"
    if isinstance(err, CowayError):
        return "cannot_connect"
    _LOGGER.error("Unexpected error during Coway sign-in: %s", type(err).__name__)
    return "unknown"
