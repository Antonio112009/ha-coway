"""Tests for the Coway config flow (Coway ID device flow)."""

from __future__ import annotations

import asyncio
import re
from base64 import b64decode
from datetime import timedelta
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import (
    FlowResultType,
)
from pycoway import (
    AuthorizationDenied,
    AuthorizationExpired,
    CowayConnectionError,
    DeviceFlowError,
    DeviceFlowTokens,
)
from pytest_homeassistant.common import MockConfigEntry

from custom_components.ha_coway import async_setup_entry as _real_setup_entry
from custom_components.ha_coway import config_flow
from custom_components.ha_coway.const import (
    CLIENT_ID,
    CONF_DEVICE_ID,
    CONF_TOKENS,
    DOMAIN,
)

from .conftest import (
    MOCK_DEVICE_ID,
    MOCK_EMAIL,
    MOCK_ENTRY_DATA,
    MOCK_PASSWORD_ENTRY_DATA,
    MOCK_SUBJECT,
    make_tokens,
)

pytestmark = pytest.mark.usefixtures("mock_setup_entry")


async def _start(hass: HomeAssistant) -> dict:
    """Start a user flow, which goes straight to the sign-in code."""
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )


async def _finish(hass: HomeAssistant, result: dict) -> dict:
    """Advance to the flow's result once the approval task has completed.

    A wait that resolves at once finishes inside the step that started it,
    so the result may already be final.
    """
    if result["type"] is FlowResultType.EXTERNAL_STEP:
        await hass.async_block_till_done()
    elif result["type"] is not FlowResultType.EXTERNAL_STEP_DONE:
        return result
    return await hass.config_entries.flow.async_configure(result["flow_id"])


async def _confirm_reauth(hass: HomeAssistant, entry: MockConfigEntry) -> dict:
    """Start a reauth flow and accept the explanation step."""
    result = await entry.start_reauth_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reauth_confirm"
    return await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input={}
    )


async def test_full_user_flow(
    hass: HomeAssistant,
    mock_coway_client: AsyncMock,
    mock_device_flow: AsyncMock,
) -> None:
    """The user gets a code, approves, and an entry is created."""
    result = await _start(hass)

    result = await _finish(hass, result)

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == MOCK_EMAIL
    assert result["result"].unique_id == MOCK_SUBJECT
    assert result["result"].version == 3
    data = result["data"]
    assert set(data) == {CONF_DEVICE_ID, CONF_TOKENS}
    assert data[CONF_TOKENS] == mock_device_flow.tokens.as_dict()
    # A fresh installation id, passed to Coway and stored for later sign-ins.
    kwargs = mock_device_flow.cls.call_args.kwargs
    assert mock_device_flow.cls.call_args.args == (CLIENT_ID,)
    assert kwargs["device_id"] == data[CONF_DEVICE_ID]
    assert kwargs["device_name"] == "Home Assistant Coway"
    mock_coway_client.login.assert_awaited_once()


async def test_code_and_link_are_shown_while_waiting(
    hass: HomeAssistant,
    mock_coway_client: AsyncMock,
    mock_device_flow: AsyncMock,
) -> None:
    """The dialog shows the code and the complete link, also as a QR code."""
    approved = asyncio.Event()

    async def wait(_):
        await approved.wait()
        return mock_device_flow.tokens

    mock_device_flow.wait_for_tokens = AsyncMock(side_effect=wait)

    result = await _start(hass)

    assert result["type"] is FlowResultType.EXTERNAL_STEP
    assert result["step_id"] == "device"
    assert not result["url"]
    assert result["description_placeholders"] == {
        "url": "https://id.example.test/device?c=WXYZ-1234&lang=en",
        "code": "WXYZ-1234",
        "minutes": "10",
        "timer": config_flow._timer(600),
        "center": "<center>",
        "center_end": "</center>",
        "qr_code": '<ha-qr-code data="https://id.example.test/device?c=WXYZ-1234'
        '&amp;lang=en" width="140"></ha-qr-code>',
    }

    approved.set()
    result = await _finish(hass, result)
    assert result["type"] is FlowResultType.CREATE_ENTRY


@pytest.mark.parametrize(
    ("seconds", "digits"),
    [(600, "0959"), (599, "0958"), (61, "0100"), (60, "0059"), (1, "0000")],
)
def test_timer_starts_at_the_time_left(seconds: int, digits: str) -> None:
    """Each strip starts at its digit and stops when the code expires."""
    source = config_flow._timer(seconds)
    image = b64decode(source.split("base64,")[1].removesuffix('">')).decode()
    strips = re.findall(
        r"animation:m(\d+) (\d+)s steps\(\d+\) -(\d+)s (\d+) forwards", image
    )
    shown = ""
    for strip in strips:
        base, period, start, runs = map(int, strip)
        shown += str(base - 1 - start * base // period)
        assert runs * period - start == seconds
    assert shown == digits


async def test_reopened_dialog_shows_the_time_left(
    hass: HomeAssistant,
    mock_device_flow: AsyncMock,
) -> None:
    """The timer is computed again whenever the step is shown."""

    async def wait(_):
        await asyncio.Event().wait()

    mock_device_flow.wait_for_tokens = AsyncMock(side_effect=wait)
    result = await _start(hass)
    flow_id = result["flow_id"]
    assert result["description_placeholders"]["timer"] == config_flow._timer(600)

    hass.config_entries.flow._progress[flow_id]._deadline -= 330
    result = await hass.config_entries.flow.async_configure(flow_id)
    assert result["description_placeholders"]["timer"] == config_flow._timer(270)

    hass.config_entries.flow.async_abort(flow_id)


async def test_closing_the_flow_stops_the_wait(
    hass: HomeAssistant,
    mock_device_flow: AsyncMock,
) -> None:
    """Aborting the flow cancels the polling task."""
    cancelled = asyncio.Event()

    async def wait(_):
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            cancelled.set()
            raise

    mock_device_flow.wait_for_tokens = AsyncMock(side_effect=wait)
    result = await _start(hass)
    await asyncio.sleep(0)

    hass.config_entries.flow.async_abort(result["flow_id"])
    await asyncio.sleep(0)

    assert cancelled.is_set()


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (DeviceFlowError("Coway ID error: invalid_client"), "sign_in_refused"),
        (CowayConnectionError("down"), "cannot_connect"),
    ],
)
async def test_code_request_failure_aborts(
    hass: HomeAssistant,
    mock_device_flow: AsyncMock,
    error: Exception,
    reason: str,
) -> None:
    """A failed code request ends the flow with a reason."""
    mock_device_flow.request_authorization.side_effect = error

    result = await _start(hass)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == reason


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (AuthorizationDenied("declined"), "sign_in_declined"),
        (AuthorizationExpired("expired"), "sign_in_expired"),
        (DeviceFlowError("Coway ID error: invalid_grant"), "sign_in_refused"),
        (CowayConnectionError("down"), "cannot_connect"),
        (RuntimeError("boom"), "unknown"),
    ],
)
async def test_failed_approval_aborts(
    hass: HomeAssistant,
    mock_device_flow: AsyncMock,
    error: Exception,
    reason: str,
) -> None:
    """A sign-in that is declined, expires or fails ends the flow."""
    mock_device_flow.wait_for_tokens = AsyncMock(side_effect=error)

    result = await _start(hass)
    result = await _finish(hass, result)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == reason


async def test_account_check_failure_aborts(
    hass: HomeAssistant,
    mock_coway_client: AsyncMock,
    mock_device_flow: AsyncMock,
) -> None:
    """Tokens that cannot load the account do not create an entry."""
    mock_coway_client.login.side_effect = CowayConnectionError("down")

    result = await _start(hass)
    result = await _finish(hass, result)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "cannot_connect"


async def test_missing_account_id_aborts(
    hass: HomeAssistant,
    mock_coway_client: AsyncMock,
    mock_device_flow: AsyncMock,
) -> None:
    """Without an account id there is nothing to key the entry by."""
    mock_device_flow.tokens = DeviceFlowTokens(
        access_token="acc-1", refresh_token="ref-1", expires_at=0.0
    )

    result = await _start(hass)
    result = await _finish(hass, result)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "sign_in_refused"


async def test_title_falls_back_without_an_email(
    hass: HomeAssistant,
    mock_coway_client: AsyncMock,
    mock_device_flow: AsyncMock,
) -> None:
    """The entry is still created when Coway reports no email."""
    mock_coway_client.email = None

    result = await _start(hass)
    result = await _finish(hass, result)

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Coway"


async def test_same_account_twice_aborts(
    hass: HomeAssistant,
    mock_coway_client: AsyncMock,
    mock_device_flow: AsyncMock,
) -> None:
    """One Coway account can only be set up once."""
    MockConfigEntry(
        domain=DOMAIN, data=MOCK_ENTRY_DATA, unique_id=MOCK_SUBJECT, version=3
    ).add_to_hass(hass)

    result = await _start(hass)
    result = await _finish(hass, result)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


# ---------------------------------------------------------------------------
# Reauth
# ---------------------------------------------------------------------------


async def test_reauth_keeps_the_installation_id(
    hass: HomeAssistant,
    mock_coway_client: AsyncMock,
    mock_device_flow: AsyncMock,
) -> None:
    """Signing in again reuses the installation id."""
    entry = MockConfigEntry(
        domain=DOMAIN, data=MOCK_ENTRY_DATA, unique_id=MOCK_SUBJECT, version=3
    )
    entry.add_to_hass(hass)
    mock_device_flow.tokens = make_tokens(access_token="acc-2", refresh_token="ref-2")

    result = await _confirm_reauth(hass, entry)
    result = await _finish(hass, result)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert mock_device_flow.cls.call_args.args == (CLIENT_ID,)
    assert mock_device_flow.cls.call_args.kwargs["device_id"] == MOCK_DEVICE_ID
    assert entry.data[CONF_DEVICE_ID] == MOCK_DEVICE_ID
    assert entry.data[CONF_TOKENS]["refresh_token"] == "ref-2"
    assert entry.unique_id == MOCK_SUBJECT


async def test_reauth_moves_a_password_entry_to_the_device_flow(
    hass: HomeAssistant,
    mock_coway_client: AsyncMock,
    mock_device_flow: AsyncMock,
) -> None:
    """The first sign-in of an old entry drops the password and re-keys it."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data=MOCK_PASSWORD_ENTRY_DATA,
        unique_id=MOCK_EMAIL,
        title=MOCK_EMAIL,
        version=3,
    )
    entry.add_to_hass(hass)

    result = await _confirm_reauth(hass, entry)
    result = await _finish(hass, result)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.unique_id == MOCK_SUBJECT
    assert set(entry.data) == {CONF_DEVICE_ID, CONF_TOKENS}
    assert "password" not in entry.data


async def test_reauth_with_another_account_is_refused(
    hass: HomeAssistant,
    mock_coway_client: AsyncMock,
    mock_device_flow: AsyncMock,
) -> None:
    """Signing in with a different account must not take over the entry."""
    entry = MockConfigEntry(
        domain=DOMAIN, data=MOCK_ENTRY_DATA, unique_id=MOCK_SUBJECT, version=3
    )
    entry.add_to_hass(hass)
    mock_device_flow.tokens = make_tokens("another-account")

    result = await _confirm_reauth(hass, entry)
    result = await _finish(hass, result)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "wrong_account"
    assert entry.unique_id == MOCK_SUBJECT
    assert entry.data == MOCK_ENTRY_DATA


async def test_reauth_of_a_password_entry_onto_a_configured_account_aborts(
    hass: HomeAssistant,
    mock_coway_client: AsyncMock,
    mock_device_flow: AsyncMock,
) -> None:
    """An old entry cannot adopt an account another entry already has."""
    MockConfigEntry(
        domain=DOMAIN, data=MOCK_ENTRY_DATA, unique_id=MOCK_SUBJECT, version=3
    ).add_to_hass(hass)
    old = MockConfigEntry(
        domain=DOMAIN, data=MOCK_PASSWORD_ENTRY_DATA, unique_id=MOCK_EMAIL, version=3
    )
    old.add_to_hass(hass)

    result = await _confirm_reauth(hass, old)
    result = await _finish(hass, result)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert old.unique_id == MOCK_EMAIL


# ---------------------------------------------------------------------------
# Reconfigure
# ---------------------------------------------------------------------------


async def test_reconfigure_can_switch_accounts(
    hass: HomeAssistant,
    mock_coway_client: AsyncMock,
    mock_device_flow: AsyncMock,
) -> None:
    """Reconfigure signs in again and may move to another account."""
    entry = MockConfigEntry(
        domain=DOMAIN, data=MOCK_ENTRY_DATA, unique_id=MOCK_SUBJECT, version=3
    )
    entry.add_to_hass(hass)
    mock_device_flow.tokens = make_tokens("another-account", refresh_token="ref-9")
    mock_coway_client.email = "other@example.com"

    result = await entry.start_reconfigure_flow(hass)
    result = await _finish(hass, result)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.unique_id == "another-account"
    assert entry.title == "other@example.com"
    assert entry.data[CONF_TOKENS]["refresh_token"] == "ref-9"
    assert entry.data[CONF_DEVICE_ID] == MOCK_DEVICE_ID


async def test_reconfigure_onto_a_configured_account_aborts(
    hass: HomeAssistant,
    mock_coway_client: AsyncMock,
    mock_device_flow: AsyncMock,
) -> None:
    """Reconfigure cannot move onto an account another entry already has."""
    MockConfigEntry(
        domain=DOMAIN,
        data=MOCK_ENTRY_DATA,
        unique_id="another-account",
        version=3,
    ).add_to_hass(hass)
    entry = MockConfigEntry(
        domain=DOMAIN, data=MOCK_ENTRY_DATA, unique_id=MOCK_SUBJECT, version=3
    )
    entry.add_to_hass(hass)
    mock_device_flow.tokens = make_tokens("another-account")

    result = await entry.start_reconfigure_flow(hass)
    result = await _finish(hass, result)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert entry.unique_id == MOCK_SUBJECT


# ---------------------------------------------------------------------------
# Options
# ---------------------------------------------------------------------------


@pytest.mark.usefixtures("mock_coordinator_client")
async def test_options_flow(hass: HomeAssistant) -> None:
    """Test the options flow for polling interval."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data=MOCK_ENTRY_DATA,
        options={"polling_interval": 60},
    )
    entry.add_to_hass(hass)
    with patch(
        "custom_components.ha_coway.async_setup_entry", side_effect=_real_setup_entry
    ):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

        result = await hass.config_entries.options.async_init(entry.entry_id)
        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == "init"

        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            user_input={"polling_interval": 120},
        )

        assert result["type"] is FlowResultType.CREATE_ENTRY
        assert result["data"] == {"polling_interval": 120}

        # OptionsFlowWithReload reloads the entry, so the new interval is live.
        await hass.async_block_till_done()
    assert entry.runtime_data.update_interval == timedelta(seconds=120)


def test_every_flow_text_is_translated() -> None:
    """Each abort reason and dialog has a text in both files."""
    import json
    import re
    from pathlib import Path

    component = Path(__file__).parents[1] / "custom_components" / "ha_coway"
    source = (component / "config_flow.py").read_text()
    reasons = set(re.findall(r'reason="(\w+)"', source))
    reasons |= set(re.findall(r'return "(\w+)"', source))
    assert {"sign_in_declined", "wrong_account", "unknown"} <= reasons

    for name in ("strings.json", "translations/en.json"):
        config = json.loads((component / name).read_text())["config"]
        assert reasons <= set(config["abort"]), name
        text = config["step"]["device"]["description"]
        for placeholder in (
            "url",
            "code",
            "qr_code",
            "minutes",
            "timer",
            "center",
            "center_end",
        ):
            assert f"{{{placeholder}}}" in text, name
        assert {"device", "reauth_confirm"} <= set(config["step"]), name
