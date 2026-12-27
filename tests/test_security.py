"""Privacy and bad-input checks. Each one guards against a found weakness."""

import json
import logging
from pathlib import Path
import re

import pytest
import voluptuous as vol
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.thirsty_garden import LOG_SCHEMA
from custom_components.thirsty_garden.const import DOMAIN
from custom_components.thirsty_garden.plants import (
    PlantDatabase, build_profile, inaturalist_details, search_inaturalist, search_perenual,
)

from .test_integration import METEO, add, eid, entry  # noqa: F401

LAT, LON = 12.345678, -98.765432


def session(hass):
    from homeassistant.helpers.aiohttp_client import async_get_clientsession
    return async_get_clientsession(hass)


async def test_location_is_coarse_and_never_logged(hass, entry, aioclient_mock, caplog):
    hass.config.latitude, hass.config.longitude = LAT, LON
    caplog.set_level(logging.DEBUG)
    aioclient_mock.clear_requests()
    aioclient_mock.get(METEO, status=500)
    await entry.runtime_data.async_refresh()
    await hass.config_entries.async_unload(entry.entry_id)
    fresh = MockConfigEntry(domain=DOMAIN)
    fresh.add_to_hass(hass)
    await hass.config_entries.async_setup(fresh.entry_id)
    sent = aioclient_mock.mock_calls[0][1]
    assert (sent.query["latitude"], sent.query["longitude"]) == ("12.35", "-98.77")
    ours = [r.getMessage() for r in caplog.records if DOMAIN in r.name or DOMAIN in r.getMessage()]
    assert any("HTTP 500" in m for m in ours)
    assert not any("98.7" in m or "12.3" in m for m in ours)
    assert "98.7" not in str(fresh.reason)


async def test_api_key_is_never_logged(hass, aioclient_mock, caplog):
    caplog.set_level(logging.DEBUG, logger="custom_components")
    url = re.compile(r"https://perenual\.com/.*")
    for failure in ({"status": 401}, {"exc": TimeoutError("key=SECRET")}, {"text": "junk"}):
        aioclient_mock.clear_requests()
        aioclient_mock.get(url, **failure)
        assert await search_perenual(session(hass), "SECRET", "rose") == []
    assert "SECRET" not in caplog.text


async def test_no_location_or_key_in_states(hass, entry, aioclient_mock):
    aioclient_mock.get(re.compile(r"https://perenual\.com/.*"), json={"data": []})
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, "perenual_key": "SECRET"})
    await hass.async_block_till_done()
    await add(hass, entry, "tomato", name="T")
    everything = json.dumps([s.as_dict() for s in hass.states.async_all()], default=str)
    assert "SECRET" not in everything
    assert "latitude" not in everything


@pytest.mark.parametrize("bad", ["nan", "inf", "-inf", -1, 0, 1e300, "x", None])
def test_amounts_must_be_sane(bad):
    with pytest.raises(vol.Invalid):
        LOG_SCHEMA({"device_id": "x", "gallons": bad})


def test_only_one_amount():
    with pytest.raises(vol.Invalid):
        LOG_SCHEMA({"device_id": "x", "gallons": 1, "liters": 1})


async def test_future_watering_is_refused(hass, entry):
    from homeassistant.exceptions import ServiceValidationError
    await add(hass, entry, "tomato", name="T")
    device = eid(hass, "T", "dryness")[1]
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "log_watering", {
            "device_id": device, "watered_at": "2999-01-01T00:00:00+00:00"}, blocking=True)


async def test_log_is_bounded(hass, entry):
    await add(hass, entry, "tomato", name="T")
    coordinator = entry.runtime_data
    plant = next(iter(coordinator.subentries))
    coordinator._log[plant] = [
        {"ts": dt_util.utcnow().timestamp(), "liters": 0.1, "eff": 0.9}] * 5000
    await coordinator.async_log(plant, 1)
    assert len(coordinator._log[plant]) == 500


async def test_watering_during_refresh_is_not_lost(hass, entry):
    await add(hass, entry, "tomato", name="T", days_since_water=10)
    coordinator = entry.runtime_data
    plant = next(iter(coordinator.subentries))
    original, calls = coordinator._assess_all, []

    def slow(jobs):
        result = original(jobs)
        if not calls:
            calls.append(1)
            import asyncio
            asyncio.run_coroutine_threadsafe(coordinator.async_log(plant), hass.loop).result()
        return result

    coordinator._assess_all = slow
    await coordinator.async_refresh()
    assert coordinator.data[plant].ratio < 0.05


def test_bad_plant_file_is_skipped(tmp_path, caplog):
    rows = [
        {"name": "Good", "kc": 0.4}, {"name": "Zero", "p": 0}, {"name": "Text", "kc": "0.5"},
        {"name": "Nan", "kc": float("nan")}, {"name": "Sun", "sun": "loads"},
        {"name": "Alias", "aliases": "x"}, {"name": 5}, "junk", None,
    ]
    file = tmp_path / "thirsty_garden_plants.json"
    file.write_text(json.dumps(rows))
    db = PlantDatabase.load(str(tmp_path))
    own = [p["name"] for p in db.plants if p["basis"] == "your plant file"]
    assert own == ["Good"]
    file.write_text('{"name": "not a list"}')
    PlantDatabase.load(str(tmp_path))
    file.write_text("not json")
    PlantDatabase.load(str(tmp_path))


async def test_hostile_online_results(hass, aioclient_mock):
    base = {"iconic_taxon_name": "Plantae", "rank": "species"}
    aioclient_mock.get(re.compile(r".*autocomplete.*"), json={"results": [
        None, {**base}, {**base, "id": "../../x", "name": "A b"},
        {**base, "id": 3, "name": ["list"]}, {**base, "id": 4, "name": "Rosa " + "x" * 9999}]})
    found = await search_inaturalist(session(hass), "x")
    assert [f["id"] for f in found] == [4] and len(found[0]["name"]) <= 200
    aioclient_mock.get("https://api.inaturalist.org/v1/taxa/4", json={"results": [{
        "wikipedia_url": "javascript:alert(1)",
        "default_photo": {"license_code": "cc-by", "medium_url": "data:text/html,x"}}]})
    details = await inaturalist_details(session(hass), 4)
    assert details["url"] == "https://www.inaturalist.org/taxa/4" and "photo" not in details
    profile = build_profile(PlantDatabase.load("/nowhere"), "X", "Rosa x", "t", {
        "url": "http://user:pw@host/", "photo": "http://ok.example/p.jpg"})
    assert "url" not in profile and profile["photo"] == "https://ok.example/p.jpg"


def test_repository_holds_no_private_data():
    """Guards against committing a real config, key, database or address."""
    root = Path(__file__).parent.parent
    skip = {".git", "__pycache__", ".pytest_cache", "node_modules", ".venv", "venv"}
    banned_names = {"secrets.yaml", "configuration.yaml", ".storage", ".env"}
    patterns = [
        r"eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,}",  # Home Assistant tokens
        r"gh[pousr]_[A-Za-z0-9]{30,}", r"sk-[A-Za-z0-9-]{20,}",
        r"-----BEGIN [A-Z ]*PRIVATE KEY",
        r"\b(?:192\.168|10\.\d+)\.\d+\.\d+\b",
        r"\b[\w.+-]+@(?:gmail|yahoo|outlook|hotmail|icloud|proton)\.\w+",
        r"/(?:home|Users)/[a-z]\w+/",
    ]
    problems = []
    for path in root.rglob("*"):
        if skip & set(path.parts):
            continue
        if path.name in banned_names or path.suffix in {".db", ".log", ".pem", ".key"}:
            problems.append(str(path))
        if path.is_file() and path.suffix not in {".png"} and path != Path(__file__):
            text = path.read_text("utf-8")
            problems += [f"{path}: {p}" for p in patterns if re.search(p, text)]
    assert not problems


def test_versions_match():
    """The card is cached by version, so both must change together."""
    from custom_components.thirsty_garden.const import VERSION
    manifest = Path(__file__).parent.parent / "custom_components/thirsty_garden/manifest.json"
    assert json.loads(manifest.read_text())["version"] == VERSION


def test_documentation_links_work():
    """Every relative link in the docs points at a file that exists."""
    root = Path(__file__).parent.parent
    for page in [root / "README.md", *(root / "docs").glob("*.md")]:
        for link in re.findall(r'(?:\]\(|src=")([^)"#]+)', page.read_text("utf-8")):
            if not link.startswith("http"):
                assert (page.parent / link).exists(), f"{page.name}: {link}"
