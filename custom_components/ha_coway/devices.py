"""Model-specific device configuration for Coway purifiers."""

from pycoway import DeviceAttributes, LightMode, capabilities_for

# ── Model identification ──────────────────────────────────────────────
#
# Coway's device list carries the product model (for example "AP-2015E").
# Families are detected by scanning the identity fields for a distinctive
# fragment.

FAMILY_AP_1512HHS = "ap_1512hhs"
FAMILY_250S = "250s"
FAMILY_ICONS = "icons"

_FAMILY_PATTERNS: tuple[tuple[str, str], ...] = (
    ("1512", FAMILY_AP_1512HHS),
    ("ap-1519p", FAMILY_AP_1512HHS),
    ("250", FAMILY_250S),
    ("ap-1720g", FAMILY_250S),
    ("icon", FAMILY_ICONS),
    ("ap-1022k", FAMILY_ICONS),
)


def detect_family(attr: DeviceAttributes) -> str | None:
    """Return the model family, or None for models with default behavior."""
    for value in (attr.model, attr.model_code):
        if not value:
            continue
        lowered = value.lower()
        for pattern, family in _FAMILY_PATTERNS:
            if pattern in lowered:
                return family
    return None


# Retail names of the product models Coway's API guide lists.
_MODEL_NAMES: dict[str, str] = {
    "AP-2015E": "Airmega 400S",
    "AP-1515G": "Airmega 300S",
    "AP-1519P": "Airmega Mighty S",
    "AP-1720G": "Airmega 250S",
    "AP-2524C": "Airmega 450S",
    "AP-1022K": "Airmega IconS",
}


def model_name(attr: DeviceAttributes) -> str | None:
    """Return the model shown in the device registry."""
    if attr.model:
        return attr.model
    code = attr.model_code
    if code and (name := _MODEL_NAMES.get(code.upper())):
        return f"{name} ({code})"
    return code


def uses_light_mode_select(attr: DeviceAttributes) -> bool:
    """Multi-mode light models get a select instead of an on/off switch."""
    return len(capabilities_for(attr).light_modes) > 2


# AP-1512HHS UK/EU device codes — these lack a pre-filter wash setting
# and use different filter names (Charcoal / HEPA instead of Pre / MAX2).
AP_1512HHS_UK_EU_CODES: frozenset[str] = frozenset({"02FMG", "02FMF", "02FWN"})

# ── Fan preset modes ─────────────────────────────────────────────────

PRESET_AUTO = "auto"
PRESET_ECO = "eco"
PRESET_NIGHT = "night"
PRESET_RAPID = "rapid"
PRESET_AUTO_ECO = "auto_eco"

# Fan speed the 250S reports in smart eco.
MODEL_250S_AUTO_ECO_SPEED: int = 9

# ── Light mode configuration ─────────────────────────────────────────

LIGHT_MODE_TO_API: dict[str, LightMode] = {
    "on": LightMode.ON,
    "off": LightMode.OFF,
    "aqi_off": LightMode.AQI_OFF,
    "half_off": LightMode.HALF_OFF,
}

API_TO_LIGHT_MODE: dict[int, str] = {int(v): k for k, v in LIGHT_MODE_TO_API.items()}
