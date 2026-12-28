# Coway Integration for Home Assistant

<!-- ha-marketplace:exclude-start -->
[![hacs_badge](https://img.shields.io/badge/HACS-Integration-41BDF5.svg)](https://hacs.xyz/)
[![GitHub manifest version](https://img.shields.io/github/manifest-json/v/Antonio112009/ha-coway?filename=custom_components%2Fha_coway%2Fmanifest.json)](https://github.com/Antonio112009/ha-coway/releases)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2026.12%2B-18BCF2?logo=homeassistant&logoColor=white)](https://www.home-assistant.io/)
[![CI](https://github.com/Antonio112009/ha-coway/actions/workflows/ci.yml/badge.svg)](https://github.com/Antonio112009/ha-coway/actions/workflows/ci.yml)
[![GitHub License](https://img.shields.io/github/license/Antonio112009/ha-coway)](LICENSE)

<!-- ha-marketplace:exclude-end -->

Custom [Home Assistant](https://www.home-assistant.io/) integration for [Coway](https://www.coway.com/) air purifiers connected through the IoCare+ cloud service.

This integration adds your Coway purifiers as Home Assistant devices, with support for fan control, preset modes, filter-life sensors, air-quality metrics, timer controls, and model-specific features such as light modes and button lock.

> [!IMPORTANT]
> **Update, December 2026: Coway has a new sign-in, and version 2.0 supports it.**
>
> Coway introduced a new sign-in for integrations and documented a device API
> for them. Version 2.0 uses both and works with Home Assistant 2026.12 and newer.
>
> **Still on version 1.x?** Update before **December 30, 2026, 15:00 UTC**.
> Coway shuts down the old login then, and every 1.x installation disconnects.
> After the update, sign in once. Your devices and automations stay as they
> are. See [Upgrading to 2.0](#upgrading-to-20).

<p align="center">
  <img src="https://raw.githubusercontent.com/Antonio112009/ha-coway/main/docs/images/setup.png" alt="Coway sign-in window in Home Assistant with a countdown, a short code, a QR code and a link" width="420"><br>
  <sub><b>The new sign-in</b>: scan the QR code or open the link, check the code and approve. No password in Home Assistant.</sub>
</p>

## What works and what doesn't

| Supported in 2.0 | |
|---|---|
| ✅ Sign-in | Coway ID with a QR code or a link |
| ✅ Control | Power, three speeds, preset modes, off timer, lights, button lock, smart mode sensitivity, pre-filter wash frequency |
| ✅ Air quality | The purifier's own grade, plus PM2.5, PM10 and CO2 on models that measure them |
| ✅ Status | Filter life, light level, time left on the timer, connection and firmware version |

| Not supported | |
|---|---|
| ❌ Password login | Coway is shutting it down. Only version 1.x used it |
| ❌ PM2.5 and PM10 on the 400S, 300S, Mighty S and C-Mighty | Their sensor has no real µg/m³ values. Use `Indoor air quality` |
| ❌ VOC and air quality index | Removed in 2.0 |
| ❌ Instant updates | Coway allows one request a minute, so a button pressed on the purifier can take a minute or more to show |
| ❌ Firmware updates | Home Assistant shows the version but can't install updates |

Controls differ between models. See [Supported models](#supported-models).
Version 2.0 was tested on a real Airmega 400S. The other models follow Coway's
documentation, so please [open an issue](https://github.com/Antonio112009/ha-coway/issues)
if something is off on yours.

> [!NOTE]
> This is an unofficial community integration. It is not affiliated with or endorsed by Coway Co., Ltd. Coway, IoCare+ and Airmega are trademarks of their respective owner.

<p align="center">
  <img src="https://raw.githubusercontent.com/Antonio112009/ha-coway/main/docs/images/device-page.png" alt="Coway Airmega 400S device page in Home Assistant, showing controls, air-quality sensors, configuration and filter life" width="900">
</p>

> [!IMPORTANT]
> Your purifiers must be registered with the **IoCare+** app before they can be used with this integration.

## Highlights

- Native Home Assistant config flow
- Home Assistant Marketplace and HACS installation by repository link
- Multiple purifiers supported under one Coway account
- Configurable cloud polling interval from 60 to 600 seconds
- Model-aware entities so unsupported controls are not created

## Screenshots

<table>
  <tr>
    <td align="center" valign="top" width="50%">
      <img src="https://raw.githubusercontent.com/Antonio112009/ha-coway/main/docs/images/fan-control.png" alt="Fan dialog with High, Medium and Low speeds and the Auto and Night preset modes" width="400"><br>
      <sub><b>Fan control</b>: three speeds plus the model's preset modes</sub>
    </td>
    <td align="center" valign="top" width="50%">
      <img src="https://raw.githubusercontent.com/Antonio112009/ha-coway/main/docs/images/air-quality.png" alt="Indoor air quality history showing Good and Moderate periods over a day" width="400"><br>
      <sub><b>Indoor air quality</b>: the purifier's own Good / Moderate / Unhealthy grade, with history</sub>
    </td>
  </tr>
  <tr>
    <td align="center" valign="top" colspan="2">
      <img src="https://raw.githubusercontent.com/Antonio112009/ha-coway/main/docs/images/integration.png" alt="Coway integration page with one account hub and one Airmega 400S purifier" width="400"><br>
      <sub><b>One hub per Coway account</b>: every purifier on the account is added as its own device</sub>
    </td>
  </tr>
</table>

## Upgrading to 2.0

Coway replaced the password login for integrations with a sign-in that you
approve on your phone or in a browser. Version 2.0 uses it.

> [!WARNING]
> Coway is switching the old login off, and version 1.x stops working with it:
> - **Since December 23, 2026, 15:00 UTC** new password logins are blocked. Version 1.x can fail after a restart of Home Assistant.
> - **On December 30, 2026, 15:00 UTC** the old login shuts down completely and every 1.x installation disconnects.

- **Sign in once after the update.** Home Assistant shows a **Sign in to
  Coway again** prompt. Follow it, approve the request, and the integration
  continues with your existing devices, entity IDs and automations.
- **Your password is no longer stored.** The saved username and password are
  removed from Home Assistant when you sign in.
- **Illuminance is now Light level.** Coway reports a relative number from 0 to
  1023, not lux, so the sensor no longer has a unit. It keeps its entity ID.
  Home Assistant may ask you once to confirm the unit change in its statistics.
  The 300S and Mighty S have no light reading.
- **Some values are gone.** The **VOC** and **Air quality index** sensors are
  removed.
- **No PM numbers on some models.** On the Airmega 400S, 300S, Mighty S and
  C-Mighty the **PM2.5** and **PM10** sensors are removed, because those
  numbers were never real concentrations. Use **Indoor air quality** in
  automations instead. See [Supported models](#supported-models).
- **Polling is at least 60 seconds.** A shorter interval you set earlier is
  raised to 60.

Home Assistant installs [pycoway 5.0.0](https://pypi.org/project/pycoway/5.0.0/)
automatically when you update the integration and restart.

## Requirements

- Home Assistant 2026.12 or newer
- A Coway account that can sign in to the IoCare+ app
- A phone or a browser to approve the sign-in
- At least one purifier already registered in IoCare+

> [!NOTE]
> This is a cloud-polling integration. Commands are sent immediately, then the integration refreshes device state from Coway shortly after.

<!-- ha-marketplace:exclude-start -->
## Installation

### Home Assistant Marketplace

[Add Coway to your Marketplace](https://my.home-assistant.io/redirect/marketplace_repository/?owner=Antonio112009&repository=ha-coway&category=integration)

Open the link, confirm the repository owner is **Antonio112009**, install Coway
and restart Home Assistant. The link adds this custom repository directly.
You can also use the [HACS repository link](https://my.home-assistant.io/redirect/hacs_repository/?owner=Antonio112009&repository=ha-coway&category=integration).

### Manual

1. Download and copy `custom_components/ha_coway` into your Home Assistant `config/custom_components/` directory.
2. Restart Home Assistant.

> [!WARNING]
> Manual installations don't receive update notifications. You can watch this repository or subscribe to [releases](https://github.com/Antonio112009/ha-coway/releases) to stay informed.

<!-- ha-marketplace:exclude-end -->

## Setup

[![Open your Home Assistant instance and start setting up a new integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=ha_coway)

Or manually: go to **Settings** > **Devices & Services** > **Add Integration** and search for **Coway**.

Setup signs you in with Coway ID. You never type your Coway password into
Home Assistant:

1. Home Assistant shows a QR code, a link and a short code.
2. Scan the QR code with your phone, or open the link, and sign in to Coway.
3. Check that the page shows the same short code, then approve the request.
4. Home Assistant continues by itself and adds your purifiers.

The code is valid for ten minutes, and the window counts them down. If it runs
out, start the setup again. If Coway says it has expired while there is time
left, open the link in a private window.

> [!NOTE]
> A Coway account keeps up to five sign-ins of this integration. A sixth one
> replaces the oldest. Deleting the integration in Home Assistant signs it out.

After setup, you can adjust the polling interval from **Settings** > **Devices & Services** > **Coway** > **Configure**. The default is `60` seconds, and the allowed range is `60` to `600` seconds. Coway allows one request per purifier per minute.

<p align="center">
  <img src="https://raw.githubusercontent.com/Antonio112009/ha-coway/main/docs/images/options.png" alt="Coway options dialog with the polling interval set to 60 seconds" width="420">
</p>

To sign in again, or to move the integration to another Coway account, use **Reconfigure** from the integration menu. Purifiers added to your Coway account later appear on the next poll without a reload, and a purifier that is no longer in your account can be deleted from its device page.

## Removing the integration

1. Go to **Settings** > **Devices & Services** > **Coway**, open the integration menu and select **Delete**. This also signs Home Assistant out of your Coway account.
2. If you installed it from the Marketplace or HACS, uninstall Coway there as well. For a manual installation, delete `config/custom_components/ha_coway`.
3. Restart Home Assistant.

## Entities

Each purifier is exposed as a device in Home Assistant. The exact entity set depends on the model and on which values the Coway API reports for that device.

| Category | Entities |
|----------|----------|
| `Fan` | The purifier itself, named after the device, with power, speed control, and preset modes |
| `Select` | `Off timer`, `Smart mode sensitivity`, `Pre-filter wash frequency`, `Light mode` |
| `Switch` | `Light`, `Button lock` |
| `Sensor` | `Indoor air quality`, `PM2.5`, `PM10`, `CO2`, `Light level`, filter-life sensors, `Timer remaining` |
| `Binary sensor` | `Network` |

### Supported models

The integration detects the model family and only creates the controls that model actually has.

| Model | Preset modes | Light control | Button lock | Filter-life sensors |
|-------|--------------|---------------|:-----------:|---------------------|
| Airmega 400S | `Auto`, `Night`, `Auto (Eco)`¹ | `Light` switch | — | `Pre-filter`, `MAX2 filter` |
| Airmega 300S | `Auto`, `Night`, `Auto (Eco)`¹ | `Light` switch | — | `Pre-filter`, `MAX2 filter` |
| Airmega 450S | `Auto`, `Night`, `Rapid` (Turbo), `Eco` | `Light` switch | — | `Pre-filter`, `MAX2 filter` |
| Airmega IconS | `Auto`, `Night`, `Auto (Eco)`¹ | `Light mode` select: On, Off, AQI off, Half off | — | `Pre-filter`, `MAX2 filter` |
| Airmega 250S | `Auto`, `Night`, `Rapid`, `Auto (Eco)`¹ | `Light mode` select: On, Off, AQI off | ✅ | `Pre-filter`, `MAX2 filter` |
| Mighty S (AP-1512HHS, AP-1519P) | `Auto`, `Eco` | `Light` switch | — | `Pre-filter`, `MAX2 filter` |
| AP-1512HHS UK/EU | `Auto`, `Eco` | `Light` switch | — | `Charcoal filter`, `HEPA filter`² |
| Other models (default behavior) | `Auto`, `Night`, `Auto (Eco)`¹ | `Light` switch | — | `Pre-filter`, `MAX2 filter` |

¹ `Auto (Eco)` is listed only while the purifier runs in eco. It enters eco by itself in auto mode, so the mode cannot be chosen.<br>
² UK/EU variants of the AP-1512HHS also have no `Pre-filter wash frequency` select. Neither does the 450S.

`PM2.5` and `PM10` are not created for the Airmega 400S (AP-2015E), 300S (AP-1515G), Mighty S (AP-1512HHS, AP-1519P) and C-Mighty. Their particle sensor reports relative values, not µg/m³, so Coway asks integrations to show only the grade the purifier calculates. That grade is the `Indoor air quality` sensor, and it matches the indicator light on the purifier.

> [!NOTE]
> Only supported entities are created. If the Coway API does not provide a value for a given sensor or control, that entity is omitted automatically.

### Example dashboard card

A ready-made card for a purifier: power, speed and preset modes on one tile, with air quality and filter life underneath. Paste it into a dashboard with **Edit dashboard** > **Add card** > **Manual**.

Entity IDs are based on the purifier's name, so replace `living_room_purifier` with yours (for example, a purifier named *Bedroom Airmega* becomes `fan.bedroom_airmega`). The exact IDs are listed on the purifier's device page under **Settings** > **Devices & Services**. If your model has different preset modes or filter sensors, adjust them using the [Supported models](#supported-models) table.

```yaml
type: vertical-stack
cards:
  - type: tile
    entity: fan.living_room_purifier
    features:
      - type: fan-preset-modes
        style: icons
        preset_modes:
          - auto
          - night
      - type: fan-speed
  - type: grid
    columns: 2
    square: false
    cards:
      - type: tile
        entity: sensor.living_room_purifier_indoor_air_quality
      - type: tile
        entity: sensor.living_room_purifier_pm10
      - type: tile
        entity: sensor.living_room_purifier_pre_filter
      - type: tile
        entity: sensor.living_room_purifier_max2_filter
```

## Troubleshooting

### Sign-in fails

- Confirm that you can sign in to the IoCare+ app with the same account.
- Approve the request before the code runs out, and check that the code on the Coway page matches the one in Home Assistant.
- If Home Assistant later asks you to sign in again, follow the prompt. This happens when the sign-in has expired, was removed from the account, or was replaced by a newer one.
- When you sign in again, use the same Coway account. To switch accounts, use **Reconfigure**.

### Some entities are missing

- This is usually model-specific behavior rather than an error.
- A purifier newly added to your Coway account appears on the next poll. If it does not, reload the integration.
- Check whether the missing control is one of the model-specific differences listed above.

### Filter readings after a reset

Filter details are cached for up to ten minutes. A physical filter reset can
take that long to appear. If a single purifier fails to respond, the others
continue to update.

### Timer remaining moves in steps

A purifier sends its status to Coway only when something changes. While an off
timer is running, the integration asks it to report every ten minutes, which is
the most Coway allows, so `Timer remaining` can be up to about ten minutes behind.

### Updates feel slow

- The shortest polling interval is 60 seconds. Coway does not accept more frequent requests, and purifiers report their state to Coway less often than once a minute.
- After a command from Home Assistant the state is refreshed a few seconds later, without waiting for the next poll.

## Support

If you find a bug or a device-specific incompatibility, open an issue on [GitHub](https://github.com/Antonio112009/ha-coway/issues).

If possible, attach Home Assistant diagnostics for the Coway integration with the report. This integration supports diagnostics export, and sensitive fields such as your sign-in tokens and device identifiers are redacted automatically.

To download diagnostics in Home Assistant, open `Settings > Devices & Services > Coway`, then use the integration menu to download diagnostics before filing the issue.

You do not need to enable anything extra in Home Assistant to make diagnostics available. The Diagnostics integration is built in and enabled by default.

## License

This project is licensed under the MIT License. See `LICENSE`.

## Acknowledgements

This integration was developed independently from scratch, but was inspired by the work of **Dr. Drinovac** ([@RobertD502](https://github.com/RobertD502)) and his [IoCare Home Assistant integration](https://github.com/RobertD502/home-assistant-iocare). While both integrations share the same idea of bringing Coway purifiers to Home Assistant, they are built on different libraries — this one uses [pycoway](https://github.com/Antonio112009/pycoway), while the original uses [cowayaio](https://github.com/RobertD502/cowayaio).

Robert collects donations for a local animal rescue. If you'd like to support his work:

<a href="https://www.buymeacoffee.com/RobertD502" target="_blank"><img src="https://cdn.buymeacoffee.com/buttons/default-orange.png" alt="Buy Me A Coffee" height="100" width="424"></a>
<a href="https://liberapay.com/RobertD502/donate"><img alt="Donate using Liberapay" src="https://liberapay.com/assets/widgets/donate.svg" height="100" width="300"></a>
