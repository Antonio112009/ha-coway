"""Tests for the Coway diagnostics."""

from __future__ import annotations

from unittest.mock import AsyncMock

from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import MockConfigEntry

from custom_components.ha_coway.const import DOMAIN
from custom_components.ha_coway.diagnostics import async_get_config_entry_diagnostics

from .conftest import (
    MOCK_CLIENT_ID,
    MOCK_ENTRY_DATA,
    make_purifier,
    make_purifier_data,
    setup_coway_integration,
)


async def test_diagnostics_redacts_sensitive_data(
    hass: HomeAssistant,
    mock_coordinator_client: AsyncMock,
) -> None:
    """Test that diagnostics redacts sensitive fields."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={**MOCK_ENTRY_DATA, "token": {"access_token": "private-token"}},
    )
    entry.add_to_hass(hass)

    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    diagnostics = await async_get_config_entry_diagnostics(hass, entry)

    # Verify sensitive entry data is redacted
    entry_data = diagnostics["entry"]["data"]
    assert entry_data["tokens"] == "**REDACTED**"
    assert entry_data["client_id"] == "**REDACTED**"
    assert entry_data["device_id"] == "**REDACTED**"
    text = str(diagnostics)
    for secret in ("private-token", "acc-1", "ref-1", MOCK_CLIENT_ID, "signature"):
        assert secret not in text

    # Verify purifier data is present
    assert "purifiers" in diagnostics
    assert "purifier_1" in diagnostics["purifiers"]

    # Verify device_id and place_id are redacted in purifier data
    purifier = diagnostics["purifiers"]["purifier_1"]
    assert purifier["device_attr"]["device_id"] == "**REDACTED**"
    assert purifier["device_attr"]["place_id"] == "**REDACTED**"


async def test_diagnostics_redacts_order_and_location_codes(
    hass: HomeAssistant,
) -> None:
    """The order number and location codes never leave the instance."""
    purifier = make_purifier()
    purifier.device_attr.order_no = "ORD-12345"
    purifier.device_attr.admdong_cd = "1168010100"
    purifier.device_attr.station_cd = "111261"
    entry, _ = await setup_coway_integration(hass, make_purifier_data(purifier))

    diagnostics = await async_get_config_entry_diagnostics(hass, entry)

    device_attr = diagnostics["purifiers"]["purifier_1"]["device_attr"]
    for key in ("order_no", "admdong_cd", "station_cd"):
        assert device_attr[key] == "**REDACTED**", key
    assert "ORD-12345" not in str(diagnostics)
