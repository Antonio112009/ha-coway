"""Fan platform for the Coway integration."""

from __future__ import annotations

import asyncio
import math
from typing import Any, Literal, cast

from homeassistant.components.fan import FanEntity, FanEntityFeature
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util.percentage import (
    percentage_to_ranged_value,
    ranged_value_to_percentage,
)
from pycoway import CowayPurifier

from .const import COMMAND_CHAIN_DELAY
from .coordinator import CowayConfigEntry, CowayDataUpdateCoordinator
from .devices import (
    FAMILY_250S,
    MODEL_250S_AUTO_ECO_SPEED,
    PRESET_AUTO,
    PRESET_AUTO_ECO,
    PRESET_ECO,
    PRESET_NIGHT,
    PRESET_RAPID,
    detect_family,
)
from .entity import CowayEntity, async_track_new_purifiers

PARALLEL_UPDATES = 1  # Serialize cloud control commands

SPEED_RANGE = (1, 3)
_MODE_TO_API: dict[str, Literal["auto", "eco", "night", "rapid"]] = {
    PRESET_AUTO: "auto",
    # The purifier enters eco by itself in auto mode and does not accept it
    # as a command.
    PRESET_AUTO_ECO: "auto",
    PRESET_ECO: "eco",
    PRESET_NIGHT: "night",
    PRESET_RAPID: "rapid",
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CowayConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up Coway fan entities."""
    coordinator = entry.runtime_data

    @callback
    def _async_add_purifiers(device_ids: list[str]) -> None:
        async_add_entities(CowayFan(coordinator, device_id) for device_id in device_ids)

    async_track_new_purifiers(entry, _async_add_purifiers)


class CowayFan(CowayEntity, FanEntity):
    """Representation of a Coway air purifier as a fan."""

    _attr_supported_features = (
        FanEntityFeature.SET_SPEED
        | FanEntityFeature.TURN_ON
        | FanEntityFeature.TURN_OFF
        | FanEntityFeature.PRESET_MODE
    )
    _attr_speed_count = 3
    # The fan is the purifier itself, so it carries the device name. The
    # translation key is still needed for the translated preset mode names.
    _attr_name = None
    _attr_translation_key = "purifier"

    def __init__(
        self,
        coordinator: CowayDataUpdateCoordinator,
        device_id: str,
    ) -> None:
        """Initialize the fan."""
        super().__init__(coordinator, device_id)
        self._attr_unique_id = f"{device_id}_purifier"

    @property
    def preset_modes(self) -> list[str]:
        """Return the available preset modes based on purifier model."""
        modes = list(self.purifier.capabilities.modes)
        if self.preset_mode == PRESET_AUTO_ECO:
            modes.insert(1, PRESET_AUTO_ECO)
        return modes

    @property
    def is_on(self) -> bool | None:
        """Return true if the purifier is on."""
        return self.purifier.is_on

    @property
    def percentage(self) -> int | None:
        """Return the current speed as a percentage."""
        if not self.is_on or self.purifier.fan_speed is None:
            return 0
        # Models also report speeds that cannot be selected, such as 0 for
        # quiet and 5 for rapid. Show 0% for them to match the IoCare app.
        if not SPEED_RANGE[0] <= self.purifier.fan_speed <= SPEED_RANGE[1]:
            return 0
        # Auto eco mode has no meaningful speed level
        if self.preset_mode == PRESET_AUTO_ECO:
            return 0
        return ranged_value_to_percentage(SPEED_RANGE, self.purifier.fan_speed)

    @property
    def preset_mode(self) -> str | None:
        """Return the current preset mode."""
        return _detect_preset(self.purifier)

    async def async_turn_on(
        self,
        percentage: int | None = None,
        preset_mode: str | None = None,
        **kwargs: Any,
    ) -> None:
        """Turn on the purifier."""
        await self._async_send_command("turn on", self._device.set_power(True))
        self.purifier.is_on = True
        self.purifier.light_on = True
        if preset_mode is not None:
            await asyncio.sleep(COMMAND_CHAIN_DELAY)
            await self._apply_preset_mode(preset_mode)
            return
        if percentage is not None:
            await asyncio.sleep(COMMAND_CHAIN_DELAY)
            await self._apply_speed(percentage)
            return
        self.async_write_ha_state()
        self._schedule_refresh()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn off the purifier."""
        await self._async_send_command("turn off", self._device.set_power(False))
        self.purifier.is_on = False
        self.purifier.light_on = False
        self.async_write_ha_state()
        self._schedule_refresh()

    async def async_set_percentage(self, percentage: int) -> None:
        """Set the fan speed percentage."""
        if percentage == 0:
            await self.async_turn_off()
            return
        if not self.is_on:
            await self._async_send_command("power on", self._device.set_power(True))
            self.purifier.is_on = True
            self.purifier.light_on = True
            await asyncio.sleep(COMMAND_CHAIN_DELAY)
        await self._apply_speed(percentage)

    async def _apply_speed(self, percentage: int) -> None:
        """Send the speed command and update optimistic state."""
        # HA percentages above zero map to the three supported speed levels.
        speed = cast(
            Literal[1, 2, 3],
            math.ceil(percentage_to_ranged_value(SPEED_RANGE, percentage)),
        )
        await self._async_send_command("set speed", self._device.set_speed(speed))
        self.purifier.fan_speed = speed
        self.purifier.auto_mode = False
        self.purifier.night_mode = False
        self.purifier.eco_mode = False
        self.purifier.rapid_mode = False
        self.async_write_ha_state()
        self._schedule_refresh()

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        """Set the preset mode."""
        if not self.is_on:
            await self._async_send_command("power on", self._device.set_power(True))
            self.purifier.is_on = True
            self.purifier.light_on = True
            await asyncio.sleep(COMMAND_CHAIN_DELAY)
        await self._apply_preset_mode(preset_mode)

    async def _apply_preset_mode(self, preset_mode: str) -> None:
        """Send the preset mode command and update optimistic state."""
        mode = _MODE_TO_API[preset_mode]
        await self._async_send_command(
            f"set preset {preset_mode}", self._device.set_mode(mode)
        )
        purifier = self.purifier
        purifier.auto_mode = mode == PRESET_AUTO
        purifier.eco_mode = mode == PRESET_ECO
        purifier.night_mode = mode == PRESET_NIGHT
        purifier.rapid_mode = mode == PRESET_RAPID
        purifier.fan_speed = 1 if purifier.auto_mode else 0

        self.async_write_ha_state()
        self._schedule_refresh()


def _detect_preset(purifier: CowayPurifier) -> str | None:
    """Return the active preset, or None while the speed is set by hand."""
    if (
        detect_family(purifier.device_attr) == FAMILY_250S
        and purifier.fan_speed == MODEL_250S_AUTO_ECO_SPEED
    ):
        return PRESET_AUTO_ECO
    modes = purifier.capabilities.modes
    if purifier.eco_mode:
        # Selectable on some models, entered by the purifier itself on others.
        return PRESET_ECO if PRESET_ECO in modes else PRESET_AUTO_ECO
    for preset, active in (
        (PRESET_AUTO, purifier.auto_mode),
        (PRESET_NIGHT, purifier.night_mode),
        (PRESET_RAPID, purifier.rapid_mode),
    ):
        if active and preset in modes:
            return preset
    return None
