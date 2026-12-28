"""Tests for the Coway sensor platform."""

from __future__ import annotations

import pytest
from homeassistant.core import HomeAssistant

from custom_components.ha_coway.const import DOMAIN
from custom_components.ha_coway.sensor import (
    AQ_GRADE_MAP,
    _get_sensor_descriptions,
)

from .conftest import make_purifier, make_purifier_data, setup_coway_integration

SENSOR_PREFIX = "sensor.living_room_purifier"


# ── _get_sensor_descriptions unit tests ───────────────────────────────


def test_concentration_model_has_particle_sensors() -> None:
    """A model that reports real concentrations gets PM2.5 and PM10."""
    keys = [d.key for d in _get_sensor_descriptions(make_purifier())]
    assert "pm2_5" in keys
    assert "pm10" in keys


@pytest.mark.parametrize(
    "model_code", ["AP-2015E", "AP-1515G", "AP-1512HHS", "AP-1519P"]
)
def test_grade_only_model_has_no_particle_sensors(model_code: str) -> None:
    """Relative particle readings are never shown; the grade sensor remains."""
    purifier = make_purifier(model=None, model_code=model_code)
    keys = [d.key for d in _get_sensor_descriptions(purifier)]
    assert "pm2_5" not in keys
    assert "pm10" not in keys
    assert "indoor_aq" in keys


def test_uk_eu_uses_charcoal_and_hepa_filters() -> None:
    """AP-1512HHS UK/EU models use charcoal/hepa filter names."""
    purifier = make_purifier(code="02FMG")
    descs = _get_sensor_descriptions(purifier)
    translation_keys = [d.translation_key for d in descs]
    assert "charcoal_filter" in translation_keys
    assert "hepa_filter" in translation_keys
    assert "pre_filter" not in translation_keys
    assert "max2_filter" not in translation_keys


def test_standard_model_uses_pre_and_max2_filters() -> None:
    """Standard models use pre_filter and max2_filter names."""
    purifier = make_purifier(code="100100")
    descs = _get_sensor_descriptions(purifier)
    translation_keys = [d.translation_key for d in descs]
    assert "pre_filter" in translation_keys
    assert "max2_filter" in translation_keys
    assert "charcoal_filter" not in translation_keys


@pytest.mark.parametrize(
    ("model_code", "reading", "expected"),
    [
        ("AP-2015E", 300, 300),
        ("AP-1720G", 300, 722),
        ("AP-1720G", 1023, 0),
        ("AP-1720G", None, None),
    ],
)
def test_light_level(
    model_code: str, reading: int | None, expected: int | None
) -> None:
    """The raw reading is shown; the 250S counts the other way round."""
    purifier = make_purifier(model=None, model_code=model_code, light_sensor=reading)
    (desc,) = [d for d in _get_sensor_descriptions(purifier) if d.key == "lux"]
    assert desc.value_fn(purifier) == expected
    assert desc.native_unit_of_measurement is None
    assert desc.device_class is None


@pytest.mark.parametrize("model_code", ["AP-1515G", "AP-1512HHS"])
def test_no_light_level_without_a_sensor(model_code: str) -> None:
    """The 300S and Mighty S have no light reading."""
    purifier = make_purifier(model=None, model_code=model_code)
    assert "lux" not in [d.key for d in _get_sensor_descriptions(purifier)]


def test_common_descriptions_always_present() -> None:
    """CO2, odor_filter, timer_remaining and indoor_aq are always included."""
    purifier = make_purifier()
    descs = _get_sensor_descriptions(purifier)
    keys = {d.key for d in descs}
    for expected in (
        "co2",
        "odor_filter",
        "timer_remaining",
        "indoor_aq",
    ):
        assert expected in keys, f"{expected} missing from sensor descriptions"


# ── AQ grade mapping ─────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("grade", "label"),
    [(1, "good"), (2, "moderate"), (3, "unhealthy"), (4, "very_unhealthy")],
)
def test_aq_grade_map(grade: int, label: str) -> None:
    """Air quality grade maps to the correct label."""
    assert AQ_GRADE_MAP[grade] == label


def test_aq_grade_unknown_returns_none() -> None:
    """Unknown AQ grade returns None."""
    assert AQ_GRADE_MAP.get(99) is None


# ── Sensor value functions ────────────────────────────────────────────


def test_sensor_value_functions_return_correct_data() -> None:
    """Each sensor value_fn returns the correct purifier attribute."""
    purifier = make_purifier(
        particulate_matter_2_5=42,
        particulate_matter_10=88,
        carbon_dioxide=600,
        pre_filter_pct=60,
        max2_pct=80,
        odor_filter_pct=55,
        timer_remaining=30,
        aq_grade=2,
    )
    descs = _get_sensor_descriptions(purifier)
    values = {d.key: d.value_fn(purifier) for d in descs}

    assert values["pm2_5"] == 42
    assert values["pm10"] == 88
    assert values["co2"] == 600
    assert values["pre_filter"] == 60
    assert values["max2_filter"] == 80
    assert values["odor_filter"] == 55
    assert values["timer_remaining"] == 30
    assert values["indoor_aq"] == "moderate"


# ── Integration-level sensor tests ────────────────────────────────────


async def test_sensors_are_created(hass: HomeAssistant) -> None:
    """Sensors are registered when the integration is set up."""
    data = make_purifier_data(make_purifier())
    await setup_coway_integration(hass, data)

    # Check a few key sensors exist
    assert hass.states.get(f"{SENSOR_PREFIX}_pm2_5") is not None
    assert hass.states.get(f"{SENSOR_PREFIX}_pm10") is not None
    assert hass.states.get(f"{SENSOR_PREFIX}_co2") is not None


async def test_sensor_values_match_purifier_data(hass: HomeAssistant) -> None:
    """Sensor states reflect the purifier data values."""
    data = make_purifier_data(
        make_purifier(particulate_matter_2_5=42, carbon_dioxide=600)
    )
    await setup_coway_integration(hass, data)

    pm25 = hass.states.get(f"{SENSOR_PREFIX}_pm2_5")
    assert pm25 is not None
    assert pm25.state == "42"

    co2 = hass.states.get(f"{SENSOR_PREFIX}_co2")
    assert co2 is not None
    assert co2.state == "600"


async def test_sensor_with_none_value_not_created(hass: HomeAssistant) -> None:
    """Sensors whose value_fn returns None are not created."""
    data = make_purifier_data(make_purifier(carbon_dioxide=None))
    await setup_coway_integration(hass, data)

    # CO2 has None value so should not exist
    assert hass.states.get(f"{SENSOR_PREFIX}_co2") is None


async def test_registered_sensor_survives_transient_none(
    hass: HomeAssistant,
) -> None:
    """An already-registered sensor is kept when its value is transiently None."""
    from unittest.mock import AsyncMock, patch

    from homeassistant.helpers import entity_registry as er
    from pytest_homeassistant.common import MockConfigEntry

    from .conftest import MOCK_ENTRY_DATA

    entry = MockConfigEntry(domain=DOMAIN, data=MOCK_ENTRY_DATA)
    entry.add_to_hass(hass)

    # The sensor was created in a previous run, while the value was present.
    ent_reg = er.async_get(hass)
    ent_reg.async_get_or_create(
        domain="sensor",
        platform=DOMAIN,
        unique_id="ABC123_co2",
        config_entry=entry,
        suggested_object_id="living_room_purifier_co2",
    )

    # This run, the device reports None (e.g. it is off or unreachable).
    data = make_purifier_data(make_purifier(carbon_dioxide=None))
    with patch(
        "custom_components.ha_coway.coordinator.CowayClient",
    ) as mock_client_class:
        mock_client = AsyncMock()
        mock_client.devices.refresh = AsyncMock(return_value=data)
        mock_client_class.return_value = mock_client
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    # Registry entry must survive and the entity must exist (state unknown).
    assert ent_reg.async_get_entity_id("sensor", DOMAIN, "ABC123_co2") is not None
    state = hass.states.get(f"{SENSOR_PREFIX}_co2")
    assert state is not None
    assert state.state == "unknown"


async def test_indoor_aq_enum_value(hass: HomeAssistant) -> None:
    """indoor_aq sensor reports the grade label."""
    data = make_purifier_data(make_purifier(aq_grade=3))
    await setup_coway_integration(hass, data)

    state = hass.states.get(f"{SENSOR_PREFIX}_indoor_air_quality")
    assert state is not None
    assert state.state == "unhealthy"


async def test_particle_sensors_of_a_grade_only_model_are_removed(
    hass: HomeAssistant,
) -> None:
    """Sensors created before Coway's rule are removed, with VOC and AQI."""
    from homeassistant.helpers import entity_registry as er
    from pytest_homeassistant.common import MockConfigEntry

    from .conftest import MOCK_ENTRY_DATA

    entry = MockConfigEntry(domain=DOMAIN, data=MOCK_ENTRY_DATA, version=3)
    entry.add_to_hass(hass)
    ent_reg = er.async_get(hass)
    old = [
        ent_reg.async_get_or_create(
            "sensor", DOMAIN, f"ABC123_{key}", config_entry=entry
        ).entity_id
        for key in ("pm10", "pm2_5", "voc", "aqi")
    ]
    kept = ent_reg.async_get_or_create(
        "sensor", DOMAIN, "ABC123_indoor_aq", config_entry=entry
    ).entity_id

    purifier = make_purifier(
        model=None,
        model_code="AP-2015E",
        particulate_matter_2_5=None,
        particulate_matter_10=None,
    )
    await setup_coway_integration(hass, make_purifier_data(purifier), entry=entry)

    assert [ent_reg.async_get(entity_id) for entity_id in old] == [None] * 4
    assert ent_reg.async_get(kept) is not None
    assert hass.states.get(kept).state == "good"
