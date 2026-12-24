"""Home Assistant's timezone is handed to pycoway.

Without it pycoway detects the system timezone by reading files, which
would be blocking I/O inside the event loop.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant.common import MockConfigEntry

from custom_components.ha_coway.const import DOMAIN

from .conftest import MOCK_ENTRY_DATA, mock_purifier_data


async def test_coordinator_passes_ha_timezone(hass: HomeAssistant) -> None:
    """The coordinator's client uses the timezone configured in HA."""
    await hass.config.async_set_time_zone("Europe/London")
    entry = MockConfigEntry(domain=DOMAIN, data=MOCK_ENTRY_DATA)
    entry.add_to_hass(hass)
    with patch("custom_components.ha_coway.coordinator.CowayClient") as client_class:
        client_class.return_value.devices.refresh = AsyncMock(
            return_value=mock_purifier_data()
        )
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    assert client_class.call_args.kwargs["timezone"] == "Europe/London"


async def test_config_flow_passes_ha_timezone(
    hass: HomeAssistant, mock_device_flow: AsyncMock
) -> None:
    """The client that checks the account uses HA's timezone too."""
    await hass.config.async_set_time_zone("Asia/Seoul")
    with (
        patch("custom_components.ha_coway.config_flow.CowayClient") as client_class,
        patch("custom_components.ha_coway.async_setup_entry", return_value=None),
    ):
        client_class.return_value.login = AsyncMock()
        client_class.return_value.email = None
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_USER}
        )
        if result["type"] is FlowResultType.SHOW_PROGRESS_DONE:
            result = await hass.config_entries.flow.async_configure(result["flow_id"])
        assert result["type"] is FlowResultType.CREATE_ENTRY

    assert client_class.call_args.kwargs["timezone"] == "Asia/Seoul"
