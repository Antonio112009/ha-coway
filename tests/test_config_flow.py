"""Tests for the Coway config flow (Coway ID device flow)."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pycoway import (
    AuthorizationDenied,
    AuthorizationExpired,
    CowayConnectionError,
    DeviceFlowError,
    DeviceFlowTokens,
)
from pytest_homeassistant.common import MockConfigEntry

from custom_components.ha_coway import async_setup_entry as _real_setup_entry
from custom_components.ha_coway.const import (
    CONF_CLIENT_ID,
    CONF_DEVICE_ID,
    CONF_TOKENS,
    DOMAIN,
)

from .conftest import (
    MOCK_CLIENT_ID,
    MOCK_DEVICE_ID,
    MOCK_EMAIL,
    MOCK_ENTRY_DATA,
    MOCK_PASSWORD_ENTRY_DATA,
    MOCK_SUBJECT,
    MOCK_USER_INPUT,
    make_tokens,
)

pytestmark = pytest.mark.usefixtures("mock_setup_entry")


async def _start(hass: HomeAssistant) -> dict:
    """Start a user flow and submit the client id."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    return await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input=MOCK_USER_INPUT
    )


async def _finish(hass: HomeAssistant, result: dict) -> dict:
    """Advance to the flow's result once the approval task has completed.

    A wait that resolves at once finishes inside the step that started it,
    so the result may already be final.
    """
    if result["type"] is FlowResultType.SHOW_PROGRESS:
        await hass.async_block_till_done()
    elif result["type"] is not FlowResultType.SHOW_PROGRESS_DONE:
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
    assert data[CONF_CLIENT_ID] == MOCK_CLIENT_ID
    assert data[CONF_TOKENS] == mock_device_flow.tokens.as_dict()
    # A fresh installation id, passed to Coway and stored for later sign-ins.
    kwargs = mock_device_flow.cls.call_args.kwargs
    assert mock_device_flow.cls.call_args.args == (MOCK_CLIENT_ID,)
    assert kwargs["device_id"] == data[CONF_DEVICE_ID]
    assert kwargs["device_name"] == "Home Assistant Coway"
    mock_coway_client.login.assert_awaited_once()


async def test_code_and_link_are_shown_while_waiting(
    hass: HomeAssistant,
    mock_coway_client: AsyncMock,
    mock_device_flow: AsyncMock,
) -> None:
    """The progress step shows the code and the complete link."""
    approved = asyncio.Event()

    async def wait(_):
        await approved.wait()
        return mock_device_flow.tokens

    mock_device_flow.wait_for_tokens = AsyncMock(side_effect=wait)

    result = await _start(hass)

    assert result["type"] is FlowResultType.SHOW_PROGRESS
    assert result["step_id"] == "device"
    assert result["progress_action"] == "wait_for_approval"
    assert result["description_placeholders"] == {
        "url": "https://id.example.test/device?c=WXYZ-1234",
        "code": "WXYZ-1234",
    }

    approved.set()
    result = await _finish(hass, result)
    assert result["type"] is FlowResultType.CREATE_ENTRY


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


async def test_empty_client_id_is_refused(hass: HomeAssistant) -> None:
    """A blank client id keeps the form open."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input={CONF_CLIENT_ID: "   "}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "client_id_required"}


async def test_built_in_client_id_skips_the_form(
    hass: HomeAssistant,
    mock_coway_client: AsyncMock,
    mock_device_flow: AsyncMock,
) -> None:
    """With a built-in client id the flow starts with the code."""
    with patch("custom_components.ha_coway.config_flow.CLIENT_ID", "built-in-id"):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_USER}
        )
        result = await _finish(hass, result)

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert mock_device_flow.cls.call_args.args == ("built-in-id",)
    # The built-in id is not copied into the entry.
    assert CONF_CLIENT_ID not in result["data"]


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
    """Signing in again reuses the client id and installation id."""
    entry = MockConfigEntry(
        domain=DOMAIN, data=MOCK_ENTRY_DATA, unique_id=MOCK_SUBJECT, version=3
    )
    entry.add_to_hass(hass)
    mock_device_flow.tokens = make_tokens(access_token="acc-2", refresh_token="ref-2")

    result = await _confirm_reauth(hass, entry)
    result = await _finish(hass, result)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert mock_device_flow.cls.call_args.args == (MOCK_CLIENT_ID,)
    assert mock_device_flow.cls.call_args.kwargs["device_id"] == MOCK_DEVICE_ID
    assert entry.data[CONF_DEVICE_ID] == MOCK_DEVICE_ID
    assert entry.data[CONF_TOKENS]["refresh_token"] == "ref-2"
    assert entry.unique_id == MOCK_SUBJECT


async def test_reauth_with_a_built_in_client_id(
    hass: HomeAssistant,
    mock_coway_client: AsyncMock,
    mock_device_flow: AsyncMock,
) -> None:
    """A password entry needs no client id once one is built in."""
    entry = MockConfigEntry(
        domain=DOMAIN, data=MOCK_PASSWORD_ENTRY_DATA, unique_id=MOCK_EMAIL, version=3
    )
    entry.add_to_hass(hass)

    with patch("custom_components.ha_coway.config_flow.CLIENT_ID", "built-in-id"):
        result = await _confirm_reauth(hass, entry)
        result = await _finish(hass, result)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"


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

    result = await entry.start_reauth_flow(hass)
    assert result["step_id"] == "user"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input=MOCK_USER_INPUT
    )
    result = await _finish(hass, result)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.unique_id == MOCK_SUBJECT
    assert set(entry.data) == {CONF_CLIENT_ID, CONF_DEVICE_ID, CONF_TOKENS}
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

    result = await old.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input=MOCK_USER_INPUT
    )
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
    """Each abort reason, error and progress action has a text in both files."""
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
        assert "client_id_required" in config["error"], name
        progress = config["progress"]["wait_for_approval"]
        assert "{url}" in progress and "{code}" in progress, name
        assert {"user", "reauth_confirm"} <= set(config["step"]), name
