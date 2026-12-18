"""Exercise the published device API through Home Assistant services."""

from dataclasses import replace
from unittest.mock import AsyncMock

import pytest
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant
from pycoway import CommandCode, CowayClient

from .conftest import make_purifier, make_purifier_data, setup_coway_integration


@pytest.mark.parametrize(
    ("domain", "service", "entity", "options", "code", "value"),
    [
        ("switch", "turn_on", "button_lock", {}, CommandCode.BUTTON_LOCK, "1"),
        (
            "select",
            "select_option",
            "light_mode",
            {"option": "aqi_off"},
            CommandCode.LIGHT,
            "1",
        ),
        (
            "select",
            "select_option",
            "smart_mode_sensitivity",
            {"option": "moderate"},
            CommandCode.SMART_SENSITIVITY,
            "2",
        ),
        (
            "fan",
            "set_preset_mode",
            "",
            {"preset_mode": "auto_eco"},
            CommandCode.MODE,
            "6",
        ),
    ],
)
async def test_device_commands_use_latest_snapshot(
    hass: HomeAssistant, domain, service, entity, options, code, value
) -> None:
    """A second room can move to another place without commands using stale IDs."""
    first = make_purifier()
    second = make_purifier(
        device_id="XYZ789",
        name="Bedroom",
        model="250S",
        model_code="250S",
        product_name="250S",
        fan_speed=9,
    )
    entry, client = await setup_coway_integration(
        hass, make_purifier_data(first, second)
    )
    updated = replace(
        second, device_attr=replace(second.device_attr, place_id="place_002")
    )
    client.devices.refresh.return_value = make_purifier_data(first, updated)
    await entry.runtime_data.async_refresh()

    # Exercise the real collection, capability checks and wire encoding offline.
    api = CowayClient(AsyncMock(return_value="acc-1"), timezone="UTC")
    api._control_purifier = AsyncMock(return_value={"code": "S1000"})
    client.devices.for_state.side_effect = api.devices.for_state
    entity_id = f"{domain}.bedroom" + (f"_{entity}" if entity else "")
    await hass.services.async_call(
        domain, service, {ATTR_ENTITY_ID: entity_id, **options}, blocking=True
    )
    api._control_purifier.assert_awaited_once_with(updated.device_attr, code, value)
    client.devices.list.assert_not_awaited()
