"""Tests for the Coway coordinator."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import UpdateFailed
from pycoway import (
    AuthError,
    CowayConnectionError,
    CowayError,
    DeviceFlowError,
    RateLimited,
    SessionExpired,
)
from pytest_homeassistant.common import MockConfigEntry

from custom_components.ha_coway.const import (
    CLIENT_ID,
    CONF_DEVICE_ID,
    CONF_TOKENS,
    DOMAIN,
)
from custom_components.ha_coway.coordinator import CowayDataUpdateCoordinator

from .conftest import (
    MOCK_DEVICE_ID,
    MOCK_ENTRY_DATA,
    MOCK_PASSWORD_ENTRY_DATA,
    make_purifier,
    make_purifier_data,
    make_tokens,
    setup_coway_integration,
)


async def test_coordinator_setup_success(
    hass: HomeAssistant,
    mock_coordinator_client: AsyncMock,
) -> None:
    """Test coordinator authenticates and fetches data successfully."""
    entry = MockConfigEntry(domain=DOMAIN, data=MOCK_ENTRY_DATA)
    entry.add_to_hass(hass)

    coordinator = CowayDataUpdateCoordinator(hass, entry)
    await coordinator._async_setup()

    mock_coordinator_client.login.assert_awaited_once()


async def test_coordinator_setup_auth_failed(
    hass: HomeAssistant,
    mock_coordinator_client: AsyncMock,
) -> None:
    """Test coordinator raises ConfigEntryAuthFailed on AuthError during login."""
    mock_coordinator_client.login.side_effect = AuthError("Login failed")

    entry = MockConfigEntry(domain=DOMAIN, data=MOCK_ENTRY_DATA)
    entry.add_to_hass(hass)

    coordinator = CowayDataUpdateCoordinator(hass, entry)

    with pytest.raises(ConfigEntryAuthFailed):
        await coordinator._async_setup()


async def test_coordinator_setup_transient_error_is_not_auth_failure(
    hass: HomeAssistant,
    mock_coordinator_client: AsyncMock,
) -> None:
    """A non-auth CowayError during login raises UpdateFailed (setup retry)."""
    mock_coordinator_client.login.side_effect = CowayError("Server maintenance")

    entry = MockConfigEntry(domain=DOMAIN, data=MOCK_ENTRY_DATA)
    entry.add_to_hass(hass)

    coordinator = CowayDataUpdateCoordinator(hass, entry)

    with pytest.raises(UpdateFailed):
        await coordinator._async_setup()


async def test_coordinator_setup_session_expired(
    hass: HomeAssistant,
    mock_coordinator_client: AsyncMock,
) -> None:
    """An ended Coway sign-in asks the user to sign in again."""
    mock_coordinator_client.login.side_effect = SessionExpired("ended")

    entry = MockConfigEntry(domain=DOMAIN, data=MOCK_ENTRY_DATA)
    entry.add_to_hass(hass)

    coordinator = CowayDataUpdateCoordinator(hass, entry)

    with pytest.raises(ConfigEntryAuthFailed):
        await coordinator._async_setup()


async def test_coordinator_update_success(
    hass: HomeAssistant,
    mock_coordinator_client: AsyncMock,
) -> None:
    """Test coordinator fetches purifier data successfully."""
    entry = MockConfigEntry(domain=DOMAIN, data=MOCK_ENTRY_DATA)
    entry.add_to_hass(hass)

    coordinator = CowayDataUpdateCoordinator(hass, entry)
    data = await coordinator._async_update_data()

    assert data is not None
    assert "ABC123" in data.purifiers
    assert data.purifiers["ABC123"].is_on is True
    mock_coordinator_client.devices.refresh.assert_awaited_once()


async def test_coordinator_update_failure(
    hass: HomeAssistant,
    mock_coordinator_client: AsyncMock,
) -> None:
    """Test coordinator raises UpdateFailed on CowayError during data fetch."""
    mock_coordinator_client.devices.refresh.side_effect = CowayError("API error")

    entry = MockConfigEntry(domain=DOMAIN, data=MOCK_ENTRY_DATA)
    entry.add_to_hass(hass)

    coordinator = CowayDataUpdateCoordinator(hass, entry)

    with pytest.raises(UpdateFailed, match="Error fetching purifier data"):
        await coordinator._async_update_data()


async def test_coordinator_update_transport_error_is_update_failed(
    hass: HomeAssistant,
    mock_coordinator_client: AsyncMock,
) -> None:
    """A network failure wrapped by pycoway raises UpdateFailed, not reauth."""
    mock_coordinator_client.devices.refresh.side_effect = CowayConnectionError(
        "Connection refused"
    )

    entry = MockConfigEntry(domain=DOMAIN, data=MOCK_ENTRY_DATA)
    entry.add_to_hass(hass)

    coordinator = CowayDataUpdateCoordinator(hass, entry)

    with pytest.raises(UpdateFailed, match="Error fetching purifier data"):
        await coordinator._async_update_data()


async def test_coordinator_update_auth_error_triggers_reauth(
    hass: HomeAssistant,
    mock_coordinator_client: AsyncMock,
) -> None:
    """An AuthError during data fetch raises ConfigEntryAuthFailed (reauth)."""
    mock_coordinator_client.devices.refresh.side_effect = AuthError("Token invalid")

    entry = MockConfigEntry(domain=DOMAIN, data=MOCK_ENTRY_DATA)
    entry.add_to_hass(hass)

    coordinator = CowayDataUpdateCoordinator(hass, entry)

    with pytest.raises(ConfigEntryAuthFailed):
        await coordinator._async_update_data()


async def test_coordinator_update_session_expired_triggers_reauth(
    hass: HomeAssistant,
    mock_coordinator_client: AsyncMock,
) -> None:
    """A sign-in that ends during a poll raises ConfigEntryAuthFailed."""
    mock_coordinator_client.devices.refresh.side_effect = SessionExpired("ended")

    entry = MockConfigEntry(domain=DOMAIN, data=MOCK_ENTRY_DATA)
    entry.add_to_hass(hass)

    coordinator = CowayDataUpdateCoordinator(hass, entry)

    with pytest.raises(ConfigEntryAuthFailed):
        await coordinator._async_update_data()


async def test_coordinator_update_device_flow_error_is_not_reauth(
    hass: HomeAssistant,
    mock_coordinator_client: AsyncMock,
) -> None:
    """A Coway ID error other than an ended sign-in is retried, not reauth."""
    mock_coordinator_client.devices.refresh.side_effect = DeviceFlowError(
        "Coway ID error: invalid_client", error="invalid_client"
    )

    entry = MockConfigEntry(domain=DOMAIN, data=MOCK_ENTRY_DATA)
    entry.add_to_hass(hass)

    coordinator = CowayDataUpdateCoordinator(hass, entry)

    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()


async def test_coordinator_custom_polling_interval(
    hass: HomeAssistant,
    mock_coordinator_client: AsyncMock,
) -> None:
    """Test coordinator uses custom polling interval from options."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data=MOCK_ENTRY_DATA,
        options={"polling_interval": 120},
    )
    entry.add_to_hass(hass)

    coordinator = CowayDataUpdateCoordinator(hass, entry)

    assert coordinator.update_interval.total_seconds() == 120


async def test_password_entry_has_to_sign_in_again(hass: HomeAssistant) -> None:
    """An entry created with a Coway password starts a reauth flow."""
    entry = MockConfigEntry(domain=DOMAIN, data=MOCK_PASSWORD_ENTRY_DATA, version=2)
    entry.add_to_hass(hass)

    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert entry.version == 3
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert [flow["context"]["source"] for flow in flows] == ["reauth"]


async def test_client_is_built_on_the_stored_sign_in(hass: HomeAssistant) -> None:
    """The client gets its token from the stored sign-in, with HA's session."""
    entry = MockConfigEntry(domain=DOMAIN, data=MOCK_ENTRY_DATA)
    entry.add_to_hass(hass)

    with (
        patch("custom_components.ha_coway.coordinator.CowayClient") as client_class,
        patch("custom_components.ha_coway.coordinator.CowayDeviceFlow") as flow_class,
    ):
        coordinator = CowayDataUpdateCoordinator(hass, entry)

    assert flow_class.call_args.args == (CLIENT_ID,)
    assert flow_class.call_args.kwargs["device_id"] == MOCK_DEVICE_ID
    assert flow_class.call_args.kwargs["device_name"] == "Home Assistant Coway"
    assert client_class.call_args.args == (coordinator.auth,)
    assert (
        client_class.call_args.kwargs["on_token_rejected"]
        == coordinator.auth.token_rejected
    )
    assert coordinator.auth.tokens.refresh_token == "ref-1"


async def test_rotated_tokens_are_saved_without_a_reload(
    hass: HomeAssistant,
) -> None:
    """A refreshed sign-in is written to the entry and nothing restarts."""
    entry, client = await setup_coway_integration(hass)
    coordinator = entry.runtime_data

    await coordinator._async_save_tokens(
        make_tokens(access_token="acc-2", refresh_token="ref-2")
    )
    await hass.async_block_till_done()

    assert entry.data[CONF_TOKENS]["refresh_token"] == "ref-2"
    assert entry.data[CONF_DEVICE_ID] == MOCK_DEVICE_ID
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data is coordinator
    client.login.assert_awaited_once()


async def test_command_is_serialized_with_polling(
    hass: HomeAssistant,
    mock_coordinator_client: AsyncMock,
) -> None:
    """A control command waits for an in-flight poll to finish.

    Polling temporarily disables the client's token check, so commands must
    not hit the API mid-poll.
    """
    import asyncio

    entry = MockConfigEntry(domain=DOMAIN, data=MOCK_ENTRY_DATA)
    entry.add_to_hass(hass)
    coordinator = CowayDataUpdateCoordinator(hass, entry)

    release_poll = asyncio.Event()
    events: list[str] = []

    async def slow_poll():
        events.append("poll started")
        await release_poll.wait()
        events.append("poll finished")
        return make_purifier_data()

    async def command():
        events.append("command ran")

    mock_coordinator_client.devices.refresh.side_effect = slow_poll

    poll_task = asyncio.ensure_future(coordinator._async_update_data())
    await asyncio.sleep(0)  # let the poll grab the lock
    command_task = asyncio.ensure_future(coordinator.async_run_command(command()))
    await asyncio.sleep(0)

    assert events == ["poll started"]  # command is waiting on the lock

    release_poll.set()
    await poll_task
    await command_task
    assert events == ["poll started", "poll finished", "command ran"]


@pytest.mark.parametrize(
    ("delay", "expected"), [(None, 900), (0, 30), (120, 120), (90000, 86400)]
)
async def test_rate_limit_defers_refresh(
    hass: HomeAssistant,
    mock_coordinator_client: AsyncMock,
    delay: int | None,
    expected: int,
) -> None:
    """Rate limits must not trigger another credential prompt."""
    entry = MockConfigEntry(domain=DOMAIN, data=MOCK_ENTRY_DATA)
    entry.add_to_hass(hass)
    coordinator = CowayDataUpdateCoordinator(hass, entry)
    mock_coordinator_client.devices.refresh.side_effect = RateLimited(
        "slow down", retry_after=delay
    )
    with pytest.raises(UpdateFailed) as err:
        await coordinator._async_update_data()
    assert err.value.retry_after == expected


async def test_polling_interval_under_a_minute_is_raised(hass: HomeAssistant) -> None:
    """An interval stored before Coway's one-minute limit is raised to it."""
    entry = MockConfigEntry(
        domain=DOMAIN, data=MOCK_ENTRY_DATA, options={"polling_interval": 30}
    )
    entry.add_to_hass(hass)

    with (
        patch("custom_components.ha_coway.coordinator.CowayClient"),
        patch("custom_components.ha_coway.coordinator.CowayDeviceFlow"),
    ):
        coordinator = CowayDataUpdateCoordinator(hass, entry)

    assert coordinator.update_interval.total_seconds() == 60


async def test_running_timer_asks_for_a_report_every_ten_minutes(
    hass: HomeAssistant,
) -> None:
    """Coway allows at most one background report request per ten minutes."""
    data = make_purifier_data(make_purifier(timer_remaining=60))
    with patch("custom_components.ha_coway.coordinator.monotonic", return_value=0.0):
        entry, client = await setup_coway_integration(hass, data)
    coordinator = entry.runtime_data
    request = client.devices.for_state.return_value.request_status_report

    for now, expected in ((599, 0), (600, 1), (660, 1), (1199, 1), (1200, 2)):
        with patch(
            "custom_components.ha_coway.coordinator.monotonic",
            return_value=float(now),
        ):
            await coordinator.async_refresh()
        assert request.await_count == expected, now


@pytest.mark.parametrize(
    "state",
    [
        {"timer_remaining": 0},
        {"timer_remaining": None},
        {"timer_remaining": 60, "network_status": False},
    ],
)
async def test_no_report_is_requested_without_a_running_timer(
    hass: HomeAssistant, state: dict
) -> None:
    """A purifier without a timer, or offline, is left alone."""
    data = make_purifier_data(make_purifier(**state))
    entry, client = await setup_coway_integration(hass, data)

    with patch("custom_components.ha_coway.coordinator.monotonic", return_value=1e9):
        await entry.runtime_data.async_refresh()

    client.devices.for_state.return_value.request_status_report.assert_not_awaited()


@pytest.mark.parametrize("error", [CowayError("F1014"), SessionExpired("401")])
async def test_refused_report_does_not_fail_the_update(
    hass: HomeAssistant, error: Exception
) -> None:
    """A refused report must not lose the poll or start a new sign-in."""
    data = make_purifier_data(make_purifier(timer_remaining=60))
    entry, client = await setup_coway_integration(hass, data)
    request = client.devices.for_state.return_value.request_status_report
    request.side_effect = error

    with patch("custom_components.ha_coway.coordinator.monotonic", return_value=1e9):
        await entry.runtime_data.async_refresh()

    request.assert_awaited_once()
    assert entry.runtime_data.last_update_success
    assert not hass.config_entries.flow.async_progress_by_handler(DOMAIN)
