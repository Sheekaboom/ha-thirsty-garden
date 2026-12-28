"""An update must never lose plants, their settings or the watering log.

tests/saved holds what each released version really stored, captured from a
running Home Assistant by tests/live/upgrade.py --save. Never edit those files.
If one of these tests fails, fix the code: people have that data at home.
"""

from copy import deepcopy
import json
from pathlib import Path

import pytest
from homeassistant.config_entries import ConfigSubentryData
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.thirsty_garden.const import DOMAIN
from custom_components.thirsty_garden.coordinator import PLANT_DEFAULTS

from .test_integration import METEO

SAVED = sorted((Path(__file__).parent / "saved").glob("*.json"))
KEYS = ("needs_water", "watered", "dryness", "water_amount", "hose_time", "next_watering")


def restore(hass, hass_storage, saved):
    """Put stored data back the way a restart finds it."""
    entry = saved["entry"]
    hass_storage[f"{DOMAIN}.{entry['entry_id']}"] = deepcopy(saved["log"])
    mock = MockConfigEntry(
        domain=DOMAIN, entry_id=entry["entry_id"], title=entry["title"], version=entry["version"],
        minor_version=entry["minor_version"], data=entry["data"], options=entry["options"],
        subentries_data=[ConfigSubentryData(**sub) for sub in entry["subentries"]])
    mock.add_to_hass(hass)
    return mock


@pytest.fixture
async def ready(hass, aioclient_mock, payload, enable_custom_integrations, entry_mocks):
    hass.config.units = US_CUSTOMARY_SYSTEM
    aioclient_mock.get(METEO, json=payload())
    return hass


@pytest.fixture
def entry_mocks(hass, monkeypatch):
    from unittest.mock import AsyncMock, Mock

    hass.config.components.update({"frontend", "http", "panel_custom"})
    hass.http = Mock(async_register_static_paths=AsyncMock())
    monkeypatch.setattr("custom_components.thirsty_garden.add_extra_js_url", Mock())


def test_every_release_is_covered():
    assert {"0.2.0", "0.3.0", "0.3.1", "0.4.0", "0.5.0"} <= {p.stem for p in SAVED}


@pytest.mark.parametrize("path", SAVED, ids=lambda p: p.stem)
async def test_update_keeps_everything(ready, hass_storage, path):
    hass, saved = ready, json.loads(path.read_text())
    entry = restore(hass, hass_storage, saved)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    plants = {s["subentry_id"]: s for s in saved["entry"]["subentries"]}
    assert len(plants) == 3
    assert {k: (s.title, dict(s.data)) for k, s in entry.subentries.items()} == {
        k: (s["title"], s["data"]) for k, s in plants.items()}
    assert dict(entry.options) == saved["entry"]["options"]

    # the same identities, so history, automations and dashboards still match
    registry = er.async_get(hass)
    ids = {e.unique_id for e in er.async_entries_for_config_entry(registry, entry.entry_id)}
    assert {f"{plant}_{key}" for plant in plants for key in KEYS} <= ids
    names = {d.name for d in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)}
    assert {s["title"] for s in plants.values()} <= names
    assert set(entry.runtime_data.data) == set(plants)

    # the log survives, also after something new is written to it
    log = saved["log"]["data"]
    plant = next(iter(log))
    count = len(log[plant])
    assert entry.runtime_data._log[plant] == log[plant]
    await entry.runtime_data.async_log(plant, 1)
    stored = hass_storage[f"{DOMAIN}.{entry.entry_id}"]["data"][plant]
    assert len(stored) >= 1 and len(entry.runtime_data._log[plant]) in (count + 1, 1)


async def test_changing_settings_or_reloading_keeps_plants(ready, hass_storage):
    hass, saved = ready, json.loads(SAVED[0].read_text())
    entry = restore(hass, hass_storage, saved)
    await hass.config_entries.async_setup(entry.entry_id)
    before = deepcopy({k: dict(s.data) for k, s in entry.subentries.items()})
    r = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(r["flow_id"], {"sidebar": False, "hose_flow": 3})
    await hass.async_block_till_done()
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert {k: dict(s.data) for k, s in entry.subentries.items()} == before


@pytest.mark.parametrize("missing", sorted(PLANT_DEFAULTS))
async def test_plant_without_a_newer_setting_still_works(ready, hass_storage, missing):
    saved = json.loads(SAVED[0].read_text())
    for sub in saved["entry"]["subentries"]:
        sub["data"].pop(missing, None)
    entry = restore(ready, hass_storage, saved)
    assert await ready.config_entries.async_setup(entry.entry_id)
    await ready.async_block_till_done()
    assert len(entry.runtime_data.data) == 3
    assert entry.state.value == "loaded"


@pytest.mark.parametrize("setting", ["soil", "sun_start", "spread_cm", "species"])
async def test_one_unreadable_plant_does_not_hide_the_rest(ready, hass_storage, setting):
    saved = json.loads(SAVED[0].read_text())
    saved["entry"]["subentries"][0]["data"][setting] = None
    entry = restore(ready, hass_storage, saved)
    assert await ready.config_entries.async_setup(entry.entry_id)
    await ready.async_block_till_done()
    assert len(entry.runtime_data.data) == 2
    assert len(entry.subentries) == 3  # still there to be corrected
    shown = [s for s in ready.states.async_all("sensor") if s.entity_id.endswith("_dryness")]
    assert len([s for s in shown if s.state != "unavailable"]) == 2
