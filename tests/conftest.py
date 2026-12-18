"""Fixtures for Coway integration tests."""

from __future__ import annotations

import base64
import json
import time
from unittest.mock import AsyncMock, create_autospec, patch

import pytest
from homeassistant.core import HomeAssistant
from pycoway import (
    CowayPurifier,
    DeviceAttributes,
    DeviceAuthorization,
    DeviceCollection,
    DeviceFlowTokens,
    PurifierData,
    PurifierDevice,
)
from pytest_homeassistant.common import MockConfigEntry

from custom_components.ha_coway.const import (
    CONF_CLIENT_ID,
    CONF_DEVICE_ID,
    CONF_TOKENS,
    DOMAIN,
)

MOCK_EMAIL = "test@example.com"
MOCK_SUBJECT = "coway-account-1"
MOCK_CLIENT_ID = "test-client-id"
MOCK_DEVICE_ID = "5b0c7d7e-1c53-4b1e-9d0f-7f5d2f0a9c11"


def make_id_token(subject: str = MOCK_SUBJECT) -> str:
    """Build an unsigned ID token carrying the account id."""
    payload = base64.urlsafe_b64encode(json.dumps({"sub": subject}).encode())
    return f"header.{payload.decode().rstrip('=')}.signature"


def make_tokens(
    subject: str = MOCK_SUBJECT,
    *,
    access_token: str = "acc-1",  # noqa: S107 - test value
    refresh_token: str = "ref-1",  # noqa: S107 - test value
    valid_for: float = 3600,
) -> DeviceFlowTokens:
    """Create device-flow tokens that are valid for an hour by default."""
    return DeviceFlowTokens(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_at=time.time() + valid_for,
        refresh_expires_at=time.time() + 604800,
        id_token=make_id_token(subject),
    )


MOCK_ENTRY_DATA = {
    CONF_CLIENT_ID: MOCK_CLIENT_ID,
    CONF_DEVICE_ID: MOCK_DEVICE_ID,
    CONF_TOKENS: make_tokens().as_dict(),
}

# What an entry created before the device flow holds.
MOCK_PASSWORD_ENTRY_DATA = {
    "username": MOCK_EMAIL,
    "password": "test_password",
    "skip_password_change": True,
}

MOCK_USER_INPUT = {CONF_CLIENT_ID: MOCK_CLIENT_ID}


def make_purifier(
    *,
    device_id: str = "ABC123",
    model: str = "AIRMEGA AP-1512HHS",
    model_code: str = "AP-1512HHS",
    code: str = "100100",
    name: str = "Living Room Purifier",
    product_name: str = "AIRMEGA AP-1512HHS",
    **overrides,
) -> CowayPurifier:
    """Create a CowayPurifier with sane defaults and optional field overrides."""
    defaults = dict(
        network_status=True,
        is_on=True,
        auto_mode=False,
        eco_mode=False,
        night_mode=False,
        rapid_mode=False,
        fan_speed=2,
        light_on=True,
        light_mode=0,
        button_lock=0,
        timer=0,
        timer_remaining=0,
        pre_filter_pct=85,
        max2_pct=90,
        odor_filter_pct=75,
        aq_grade=1,
        particulate_matter_2_5=15,
        particulate_matter_10=25,
        carbon_dioxide=450,
        volatile_organic_compounds=100,
        air_quality_index=50,
        pre_filter_change_frequency=2,
        smart_mode_sensitivity=1,
        filters=None,
    )
    defaults.update(overrides)
    device_attr = DeviceAttributes(
        device_id=device_id,
        model=model,
        model_code=model_code,
        code=code,
        name=name,
        product_name=product_name,
        place_id="place_001",
    )
    return CowayPurifier(device_attr=device_attr, **defaults)


def make_purifier_data(*purifiers: CowayPurifier) -> PurifierData:
    """Wrap one or more purifiers in a PurifierData object."""
    if not purifiers:
        purifiers = (make_purifier(),)
    return PurifierData(purifiers={p.device_attr.device_id: p for p in purifiers})


def mock_purifier_data() -> PurifierData:
    """Create default AP-1512HHS mock purifier data (backward-compatible)."""
    return make_purifier_data(make_purifier(auto_mode=True))


def _client_for_data(data: PurifierData) -> AsyncMock:
    """Mock the synchronous device binding separately from asynchronous I/O."""
    client = AsyncMock()
    client.devices = create_autospec(DeviceCollection, instance=True)
    client.devices.for_state.return_value = create_autospec(
        PurifierDevice, instance=True
    )
    client.devices.refresh.return_value = data
    return client


async def setup_coway_integration(
    hass: HomeAssistant,
    purifier_data: PurifierData | None = None,
) -> tuple[MockConfigEntry, AsyncMock]:
    """Set up the Coway integration and return (entry, mock_client)."""
    if purifier_data is None:
        purifier_data = mock_purifier_data()

    entry = MockConfigEntry(domain=DOMAIN, data=MOCK_ENTRY_DATA)
    entry.add_to_hass(hass)

    with patch(
        "custom_components.ha_coway.coordinator.CowayClient",
    ) as mock_client_class:
        mock_client = _client_for_data(purifier_data)
        mock_client_class.return_value = mock_client

        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    return entry, mock_client


@pytest.fixture
def mock_coway_client():
    """Mock CowayClient used in config_flow."""
    with patch(
        "custom_components.ha_coway.config_flow.CowayClient",
    ) as mock_client_class:
        mock_client = AsyncMock()
        mock_client.login = AsyncMock()
        mock_client.email = MOCK_EMAIL
        mock_client_class.return_value = mock_client
        yield mock_client


@pytest.fixture
def mock_device_flow():
    """Mock the Coway ID client used in config_flow.

    The wait for approval resolves at once with ``flow.tokens``; set
    ``flow.wait_for_tokens.side_effect`` to make the sign-in fail.
    """
    with patch(
        "custom_components.ha_coway.config_flow.CowayDeviceFlow",
    ) as flow_class:
        flow = flow_class.return_value
        flow.request_authorization = AsyncMock(
            return_value=DeviceAuthorization(
                device_code="dev-code-1",
                user_code="WXYZ-1234",
                verification_uri="https://id.example.test/device",
                verification_uri_complete="https://id.example.test/device?c=WXYZ-1234",
                expires_in=600,
                interval=5,
            )
        )
        flow.tokens = make_tokens()
        flow.wait_for_tokens = AsyncMock(side_effect=lambda _: flow.tokens)
        flow.revoke = AsyncMock(return_value=True)
        flow.cls = flow_class
        yield flow


@pytest.fixture
def mock_coordinator_client():
    """Mock CowayClient used in coordinator."""
    with patch(
        "custom_components.ha_coway.coordinator.CowayClient",
    ) as mock_client_class:
        mock_client = _client_for_data(mock_purifier_data())
        mock_client_class.return_value = mock_client
        yield mock_client


@pytest.fixture
def mock_setup_entry():
    """Mock async_setup_entry to avoid full platform setup."""
    with patch(
        "custom_components.ha_coway.async_setup_entry",
        return_value=None,
    ) as mock:
        yield mock
