# Contributing to Coway

Branch from development and target development in pull requests. Use Python
3.14 and install requirements-dev.txt in a clean virtual environment.

    python -m pip install -r requirements-dev.txt
    ruff check .
    ruff format --check .
    mypy
    python -m pytest

Keep device protocol changes in pycoway. Test with anonymized fixtures and
include the model, Home Assistant version and any remaining hardware checks.
Never attach raw account data or login URLs.

## Working with pycoway 4

The coordinator uses `await client.devices.refresh()` once per polling cycle.
Use `self._device` in entities to bind commands to the latest state of that
purifier. This reuses the coordinator snapshot without a second discovery call.
Send commands through `_async_send_command` to preserve serialization, translated
errors and delayed refreshes. Pass typed values such as `set_speed(2)` and
`set_button_lock(True)`. The library handles wire encoding and model checks.

## Release checklist

- Publish the tested pycoway release first. Update its exact version in
  manifest.json and requirements-test.txt together, then repeat the checks.
- Verify upgrades preserve config entries, entity IDs and automations.
- Check HACS validation and hassfest on the release commit. After publishing,
  verify the Marketplace link and submit the released version for catalog
  review at https://contributors.home-assistant.io/marketplace/guides/catalog/.
- Keep password login until Coway supplies its integration guide. Confirm
  the grant, public client registration, scopes and token lifecycle before
  switching flows. Reauthenticate the same account and remove password fields
  only after successful migration.
