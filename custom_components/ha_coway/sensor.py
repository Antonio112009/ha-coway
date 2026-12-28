"""Sensor platform for the Coway integration."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfDensity,
    UnitOfRatio,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from pycoway import CowayPurifier

from .const import DOMAIN
from .coordinator import CowayConfigEntry, CowayDataUpdateCoordinator
from .devices import AP_1512HHS_UK_EU_CODES
from .entity import (
    CowayEntity,
    async_remove_stale_entities,
)

PARALLEL_UPDATES = 0  # Read-only platform; data arrives via the coordinator

AQ_GRADE_MAP = {
    1: "good",
    2: "moderate",
    3: "unhealthy",
    4: "very_unhealthy",
}


@dataclass(frozen=True, kw_only=True)
class CowaySensorEntityDescription(SensorEntityDescription):
    """Describe a Coway sensor entity."""

    value_fn: Callable[[CowayPurifier], int | str | None]


# --- Standard descriptions (used for most models) ---

PM2_5_DESCRIPTION = CowaySensorEntityDescription(
    key="pm2_5",
    translation_key="pm2_5",
    native_unit_of_measurement=UnitOfDensity.MICROGRAMS_PER_CUBIC_METER,
    device_class=SensorDeviceClass.PM25,
    state_class=SensorStateClass.MEASUREMENT,
    value_fn=lambda p: p.particulate_matter_2_5,
)

PM10_DESCRIPTION = CowaySensorEntityDescription(
    key="pm10",
    translation_key="pm10",
    native_unit_of_measurement=UnitOfDensity.MICROGRAMS_PER_CUBIC_METER,
    device_class=SensorDeviceClass.PM10,
    state_class=SensorStateClass.MEASUREMENT,
    value_fn=lambda p: p.particulate_matter_10,
)

# The light sensor reports a raw number from 0 to 1023. Coway asks not to turn
# it into lux or show a unit, so there is no illuminance device class. The key
# is the one version 1 used, which keeps existing entity IDs.
LIGHT_LEVEL_DESCRIPTION = CowaySensorEntityDescription(
    key="lux",
    translation_key="light_level",
    state_class=SensorStateClass.MEASUREMENT,
    value_fn=lambda p: p.light_sensor,
)

# On the 250S the reading falls as the room gets brighter.
LIGHT_LEVEL_INVERTED_DESCRIPTION = CowaySensorEntityDescription(
    key="lux",
    translation_key="light_level",
    state_class=SensorStateClass.MEASUREMENT,
    value_fn=lambda p: (
        max(1022 - p.light_sensor, 0) if p.light_sensor is not None else None
    ),
)

PRE_FILTER_DESCRIPTION = CowaySensorEntityDescription(
    key="pre_filter",
    translation_key="pre_filter",
    native_unit_of_measurement=PERCENTAGE,
    entity_category=EntityCategory.DIAGNOSTIC,
    state_class=SensorStateClass.MEASUREMENT,
    value_fn=lambda p: p.pre_filter_pct,
)

MAX2_FILTER_DESCRIPTION = CowaySensorEntityDescription(
    key="max2_filter",
    translation_key="max2_filter",
    native_unit_of_measurement=PERCENTAGE,
    entity_category=EntityCategory.DIAGNOSTIC,
    state_class=SensorStateClass.MEASUREMENT,
    value_fn=lambda p: p.max2_pct,
)

# --- AP-1512HHS UK/EU alternates ---

CHARCOAL_FILTER_DESCRIPTION = CowaySensorEntityDescription(
    key="pre_filter",
    translation_key="charcoal_filter",
    native_unit_of_measurement=PERCENTAGE,
    entity_category=EntityCategory.DIAGNOSTIC,
    state_class=SensorStateClass.MEASUREMENT,
    value_fn=lambda p: p.odor_filter_pct,
)

HEPA_FILTER_DESCRIPTION = CowaySensorEntityDescription(
    key="max2_filter",
    translation_key="hepa_filter",
    native_unit_of_measurement=PERCENTAGE,
    entity_category=EntityCategory.DIAGNOSTIC,
    state_class=SensorStateClass.MEASUREMENT,
    value_fn=lambda p: p.max2_pct,
)

# --- Descriptions common to all models ---

COMMON_DESCRIPTIONS: tuple[CowaySensorEntityDescription, ...] = (
    CowaySensorEntityDescription(
        key="co2",
        translation_key="co2",
        native_unit_of_measurement=UnitOfRatio.PARTS_PER_MILLION,
        device_class=SensorDeviceClass.CO2,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda p: p.carbon_dioxide,
    ),
    CowaySensorEntityDescription(
        key="odor_filter",
        translation_key="odor_filter",
        native_unit_of_measurement=PERCENTAGE,
        entity_category=EntityCategory.DIAGNOSTIC,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda p: p.odor_filter_pct,
    ),
    CowaySensorEntityDescription(
        key="timer_remaining",
        translation_key="timer_remaining",
        native_unit_of_measurement=UnitOfTime.MINUTES,
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda p: p.timer_remaining,
    ),
    CowaySensorEntityDescription(
        key="indoor_aq",
        translation_key="indoor_aq",
        device_class=SensorDeviceClass.ENUM,
        options=["good", "moderate", "unhealthy", "very_unhealthy"],
        value_fn=lambda p: (
            AQ_GRADE_MAP.get(p.aq_grade) if p.aq_grade is not None else None
        ),
    ),
)


def _get_sensor_descriptions(
    purifier: CowayPurifier,
) -> list[CowaySensorEntityDescription]:
    """Build model-specific sensor descriptions for a purifier."""
    code = purifier.device_attr.code
    is_uk_eu_ap = code in AP_1512HHS_UK_EU_CODES

    descriptions: list[CowaySensorEntityDescription] = []

    # On some models the particle sensor reports relative values, not
    # concentrations. Coway asks to show only the grade for them, which is
    # the indoor air quality sensor below.
    if not purifier.capabilities.particle_grade_only:
        descriptions.extend((PM2_5_DESCRIPTION, PM10_DESCRIPTION))

    if purifier.capabilities.light_sensor:
        descriptions.append(
            LIGHT_LEVEL_INVERTED_DESCRIPTION
            if purifier.capabilities.inverted_light_sensor
            else LIGHT_LEVEL_DESCRIPTION
        )

    # Pre-filter / Charcoal filter
    descriptions.append(
        CHARCOAL_FILTER_DESCRIPTION if is_uk_eu_ap else PRE_FILTER_DESCRIPTION
    )

    # MAX2 / HEPA filter
    descriptions.append(
        HEPA_FILTER_DESCRIPTION if is_uk_eu_ap else MAX2_FILTER_DESCRIPTION
    )

    descriptions.extend(COMMON_DESCRIPTIONS)
    return descriptions


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CowayConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up Coway sensor entities."""
    coordinator = entry.runtime_data
    ent_reg = er.async_get(hass)

    # A sensor may have no reading when a purifier is first discovered.
    # Retry only the missing entity keys on each subsequent snapshot.
    added: set[str] = set()

    @callback
    def _async_add_sensors() -> None:
        entities: list[CowaySensor] = []
        for device_id, purifier in coordinator.data.purifiers.items():
            for description in _get_sensor_descriptions(purifier):
                unique_id = f"{device_id}_{description.key}"
                if unique_id in added:
                    continue
                # A None value normally means the model lacks this sensor, but
                # it can also be a transient gap (device off or unreachable).
                # Keep entities that already exist in the registry so history
                # and customizations survive a badly-timed reload.
                if description.value_fn(
                    purifier
                ) is None and not ent_reg.async_get_entity_id(
                    "sensor", DOMAIN, unique_id
                ):
                    continue
                added.add(unique_id)
                entities.append(CowaySensor(coordinator, device_id, description))
        if entities:
            async_add_entities(entities)

    async_remove_stale_entities(
        hass,
        entry,
        "sensor",
        {
            f"{device_id}_{description.key}"
            for device_id, purifier in coordinator.data.purifiers.items()
            for description in _get_sensor_descriptions(purifier)
        },
    )
    _async_add_sensors()
    entry.async_on_unload(coordinator.async_add_listener(_async_add_sensors))


class CowaySensor(CowayEntity, SensorEntity):
    """Representation of a Coway sensor."""

    entity_description: CowaySensorEntityDescription

    def __init__(
        self,
        coordinator: CowayDataUpdateCoordinator,
        device_id: str,
        description: CowaySensorEntityDescription,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, device_id)
        self.entity_description = description
        self._attr_unique_id = f"{device_id}_{description.key}"

    @property
    def native_value(self) -> int | str | None:
        """Return the sensor value."""
        return self.entity_description.value_fn(self.purifier)
