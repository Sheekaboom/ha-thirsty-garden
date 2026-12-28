"""The integration inside Home Assistant."""

from datetime import timedelta
import re
from unittest.mock import Mock

import pytest
from homeassistant.config_entries import ConfigEntryDisabler
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.thirsty_garden import weather
from custom_components.thirsty_garden.const import DOMAIN
from custom_components.thirsty_garden.plants import PlantDatabase, build_profile

METEO = re.compile(r"https://api\.open-meteo\.com/.*")
INAT = re.compile(r"https://api\.inaturalist\.org/v1/taxa/autocomplete.*")


@pytest.fixture
async def entry(hass, aioclient_mock, payload):
    await hass.config.async_set_time_zone("UTC")
    hass.config.latitude = hass.config.longitude = 0
    hass.config.units = US_CUSTOMARY_SYSTEM
    aioclient_mock.get(METEO, json=payload(lat=0, lon=0))
    aioclient_mock.get(INAT, json={"results": [
        {"id": 77, "name": "Echinacea angustifolia", "rank": "species",
         "iconic_taxon_name": "Plantae", "preferred_common_name": "narrow-leaved coneflower"},
        {"id": 5, "name": "Danaus", "rank": "genus", "iconic_taxon_name": "Insecta"}]})
    aioclient_mock.get("https://api.inaturalist.org/v1/taxa/77", json={"results": [
        {"id": 77, "ancestors": [{"rank": "family", "name": "Asteraceae"}],
         "wikipedia_url": "http://en.wikipedia.org/wiki/x",
         "default_photo": {"license_code": None, "medium_url": "https://x/y.jpg"}}]})
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"hose_flow": 6})
    await hass.async_block_till_done()
    assert result["type"] == "create_entry"
    return result["result"]


async def add(hass, entry, query, pick=None, **details):
    flows = hass.config_entries.subentries
    r = await flows.async_init((entry.entry_id, "plant"), context={"source": "user"})
    r = await flows.async_configure(r["flow_id"], {"query": query})
    options = [o["value"] for o in r["data_schema"].schema["match"].config["options"]]
    r = await flows.async_configure(r["flow_id"], {"match": pick or options[0]})
    assert r["step_id"] == "details", r
    defaults = r["data_schema"]({})
    r = await flows.async_configure(r["flow_id"], {**defaults, **details})
    await hass.async_block_till_done()
    return r, options


def eid(hass, title, key, platform="sensor"):
    dev = next(d for d in dr.async_get(hass).devices if d.name == title)
    return next(
        e.entity_id for e in er.async_get(hass).entities.values()
        if e.device_id == dev.id and e.translation_key == key and e.domain == platform
    ), dev.id


async def test_add_plant_and_log_water(hass, entry):
    assert hass.states.get("sensor.garden_plants_needing_water").state == "0"
    r, _ = await add(hass, entry, "tomato", name="Bed tomato", days_since_water=14,
                     emitters=2, emitter_flow=1)
    assert r["type"] == "create_entry"
    sensor, device = eid(hass, "Bed tomato", "dryness")
    a = hass.states.get(sensor).attributes
    assert a["needs_water"] and a["hue"] <= 15
    lo, hi = a["drip_gallons"]
    assert 0 < lo < hi
    # 2 emitters at 1 gal/h: minutes = gallons * 30
    assert a["drip_minutes"][1] == pytest.approx(hi * 30, abs=1)
    # hose loses more than drip: 0.9 / 0.75, at 6 gal/min
    assert a["hose_minutes"][1] == pytest.approx(hi * 1.2 / 6, abs=0.02)
    amount = hass.states.get(eid(hass, "Bed tomato", "water_amount")[0])
    assert amount.attributes["unit_of_measurement"] == "gal"
    assert float(amount.state) == pytest.approx((lo + hi) / 2, abs=0.02)
    total = hass.states.get("sensor.garden_plants_needing_water")
    assert total.state == "1" and total.attributes["plants"] == ["Bed tomato"]

    needs = eid(hass, "Bed tomato", "needs_water", "binary_sensor")[0]
    assert hass.states.get(needs).state == "on"
    button = eid(hass, "Bed tomato", "watered", "button")[0]
    await hass.services.async_call("button", "press", {"entity_id": button}, blocking=True)
    assert hass.states.get(needs).state == "off"
    assert float(hass.states.get(sensor).state) < 5
    await hass.services.async_call(DOMAIN, "undo_watering", {"device_id": [device]}, blocking=True)
    assert hass.states.get(needs).state == "on"
    before = float(hass.states.get(sensor).state)
    await hass.services.async_call(
        DOMAIN, "log_watering", {"device_id": device, "gallons": 1}, blocking=True)
    assert float(hass.states.get(sensor).state) < before
    # survives a restart of the integration
    kept = float(hass.states.get(sensor).state)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert float(hass.states.get(sensor).state) == pytest.approx(kept, abs=2)


async def test_bad_device(hass, entry):
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "log_watering", {"device_id": "nope"}, blocking=True)


async def test_online_match(hass, entry):
    _, options = await add(hass, entry, "coneflower", pick="inaturalist:77", name="Prairie")
    assert "inaturalist:5" not in options  # butterflies are not plants
    species = next(iter(entry.subentries.values())).data["species"]
    assert species["kc"] == 0.35 and "Coneflower" in species["basis"]
    assert "photo" not in species  # not openly licensed


async def test_edit_and_remove(hass, entry):
    await add(hass, entry, "rose", name="Rose")
    sub = next(iter(entry.subentries.values()))
    base = sub.data["baseline_ts"]
    flows = hass.config_entries.subentries
    r = await flows.async_init(
        (entry.entry_id, "plant"),
        context={"source": "reconfigure", "subentry_id": sub.subentry_id})
    same = r["data_schema"]({})
    bad = await flows.async_configure(r["flow_id"], {**same, "sun_end": same["sun_start"]})
    assert bad["errors"]
    r = await flows.async_configure(r["flow_id"], {**same, "name": "Red rose", "location": "pot"})
    await hass.async_block_till_done()
    assert r["reason"] == "reconfigure_successful"
    sub = entry.subentries[sub.subentry_id]
    assert sub.title == "Red rose" and sub.data["location"] == "pot"
    assert sub.data["baseline_ts"] == base
    hass.config_entries.async_remove_subentry(entry, sub.subentry_id)
    await hass.async_block_till_done()
    assert not [e for e in er.async_get(hass).entities.values() if e.translation_key == "dryness"]


async def test_lookup_offline_still_works(hass, entry, aioclient_mock):
    aioclient_mock.clear_requests()
    aioclient_mock.get(INAT, exc=TimeoutError())
    flows = hass.config_entries.subentries
    r = await flows.async_init((entry.entry_id, "plant"), context={"source": "user"})
    r = await flows.async_configure(r["flow_id"], {"query": "xyzzy"})
    options = r["data_schema"].schema["match"].config["options"]
    assert options and all(o["value"].startswith("generic") for o in options)


async def test_weather_outage(hass, entry, aioclient_mock):
    await add(hass, entry, "tomato", name="T")
    aioclient_mock.clear_requests()
    aioclient_mock.get(METEO, status=500)
    await entry.runtime_data.async_refresh()
    assert entry.runtime_data.last_update_success
    entry2 = MockConfigEntry(domain=DOMAIN)
    await hass.config_entries.async_unload(entry.entry_id)
    entry2.add_to_hass(hass)
    await hass.config_entries.async_setup(entry2.entry_id)
    assert entry2.state.value == "setup_retry"


async def test_options_and_rain_validation(hass, entry):
    hass.states.async_set("sensor.plain", "20", {"device_class": "temperature"})
    r = await hass.config_entries.options.async_init(entry.entry_id)
    r = await hass.config_entries.options.async_configure(
        r["flow_id"], {"hose_flow": 4, "temperature_sensor": "sensor.plain"})
    assert r["errors"] == {"temperature_sensor": "no_history"}
    hass.states.async_set("sensor.rain", "3", {
        "device_class": "precipitation", "state_class": "measurement", "unit_of_measurement": "mm"})
    r = await hass.config_entries.options.async_init(entry.entry_id)
    r = await hass.config_entries.options.async_configure(
        r["flow_id"], {"hose_flow": 4, "rain_sensor": "sensor.rain"})
    assert r["errors"] == {"rain_sensor": "rain_sensor_unsupported"}
    hass.states.async_set("sensor.rain", "3", {
        "device_class": "precipitation", "state_class": "total_increasing", "unit_of_measurement": "mm"})
    r = await hass.config_entries.options.async_configure(
        r["flow_id"], {"hose_flow": 4, "rain_sensor": "sensor.rain"})
    await hass.async_block_till_done()
    assert entry.options["hose_lpm"] == pytest.approx(15.14, abs=0.01)
    source = hass.states.get("sensor.garden_weather_source")
    assert source.state == "waiting"  # chosen, but no history recorded yet
    assert "sensor.rain (0 of" in source.attributes["rain"]
    assert source.attributes["temperature"] == "Open-Meteo"


async def test_recorder_statistics(recorder_mock, hass):
    """Rain in inches and temperature in F arrive in mm and C."""
    from homeassistant.components.recorder.models import StatisticMeanType
    from homeassistant.components.recorder.statistics import async_import_statistics
    from pytest_homeassistant_custom_component.components.recorder.common import (
        async_wait_recording_done)

    start = dt_util.utcnow().replace(minute=0, second=0, microsecond=0) - timedelta(hours=5)

    def meta(eid, unit, cls, total):
        return {"statistic_id": eid, "source": "recorder", "name": None,
                "unit_of_measurement": unit, "unit_class": cls, "has_sum": total,
                "mean_type": StatisticMeanType.NONE if total else StatisticMeanType.ARITHMETIC}

    async_import_statistics(hass, meta("sensor.t", "°F", "temperature", False),
        [{"start": start, "mean": 68.0, "min": 60.0, "max": 70.0}])
    async_import_statistics(hass, meta("sensor.r", "in", "distance", True),
        [{"start": start + timedelta(hours=i), "state": s, "sum": s} for i, s in enumerate((1.0, 1.5))])
    await async_wait_recording_done(hass)
    out = await weather.fetch_local(
        hass, {"temperature_sensor": "sensor.t", "rain_sensor": "sensor.r"},
        start - timedelta(hours=1))
    assert out["temperature_sensor"][int(start.timestamp())] == pytest.approx(20)
    assert out["rain_sensor"][int(start.timestamp()) + 3600] == pytest.approx(12.7)


def test_database(tmp_path):
    (tmp_path / "thirsty_garden_plants.json").write_text('[{"name": "Tomato", "kc": 0.9}]')
    db = PlantDatabase.load(str(tmp_path))
    assert db.search("tomato")[0]["kc"] == 0.9
    db = PlantDatabase.load("/nowhere")
    top = lambda q: db.search(q)[0]["name"]
    assert top("lemon") == "Citrus tree"
    assert top("brandywine tomato") == "Tomato"
    assert top("Echinacea purpurea") == "Coneflower"
    p = build_profile(db, "X", "Mammillaria grahamii", "iNaturalist", {"family": "Cactaceae"})
    assert p["kc"] == 0.12
    for plant in db.plants + db.generic + list(db.families.values()):
        assert 0.05 < plant["kc"] < 1.3 and 0.1 <= plant["p"] < 0.8 and plant["sun"] in ("full", "part", "shade")


async def test_action_descriptions_are_valid(hass, entry):
    """An invalid services.yaml stops the whole frontend from loading."""
    from homeassistant.helpers.service import async_get_all_descriptions

    described = await async_get_all_descriptions(hass)
    assert set(described[DOMAIN]) == {"log_watering", "undo_watering"}
    assert "gallons" in described[DOMAIN]["log_watering"]["fields"]


@pytest.mark.parametrize(("typed", "name"), [
    ("grannie smith", "Granny Smith apple"),
    ("Granny Smith apple tree", "Granny Smith apple"),
    ("honeycrisp", "Honeycrisp apple"),
    ("honey crisp apple", "Honeycrisp apple"),
    ("prairifire crab apple", "Prairifire crabapple"),
    ("prairiefire crabapple", "Prairifire crabapple"),
    ("crab apple", "Crabapple"),
    ("American plum", "American plum"),
    ("chokecherry", "Chokecherry"),
    ("choke cherry tree", "Chokecherry"),
    ("apple", "Apple tree"),
    ("tomatoe", "Tomato"),
])
def test_tree_search(typed, name):
    assert PlantDatabase.load("/nowhere").search(typed)[0]["name"] == name


async def test_log_actual_amounts(hass, entry):
    """Less than recommended, early, backdated, and by drip or hose time."""
    await add(hass, entry, "honeycrisp", name="Honey", days_since_water=10,
              emitters=4, emitter_flow=2)
    sensor, device = eid(hass, "Honey", "dryness")

    async def log(**data):
        await hass.services.async_call(
            DOMAIN, "log_watering", {"device_id": device, **data}, blocking=True)
        s = hass.states.get(sensor)
        return float(s.state), s.attributes

    async def undo():
        await hass.services.async_call(
            DOMAIN, "undo_watering", {"device_id": device}, blocking=True)

    start = float(hass.states.get(sensor).state)
    need = sum(hass.states.get(sensor).attributes["drip_gallons"]) / 2
    half, attrs = await log(gallons=need / 2)
    assert half == pytest.approx(start / 2, abs=1)
    assert attrs["last_amount_liters"] == pytest.approx(need / 2 * 3.785, rel=0.01)
    # early and far too much: full, never "better than full"
    assert (await log(gallons=need * 5))[0] == 0
    await undo()
    await undo()
    assert float(hass.states.get(sensor).state) == pytest.approx(start, abs=0.5)
    # 4 emitters x 2 gal/h for 60 min is 8 gallons
    drip, attrs = await log(drip_minutes=60)
    assert attrs["last_amount_liters"] == pytest.approx(8 * 3.785, rel=0.01)
    await undo()
    assert (await log(gallons=8))[0] == pytest.approx(drip, abs=0.1)
    await undo()
    # a soak three days ago has partly been used since
    soak, _ = await log(watered_at=(dt_util.utcnow() - timedelta(days=3)).isoformat())
    assert 5 < soak < start


async def test_drip_minutes_needs_emitters(hass, entry):
    await add(hass, entry, "tomato", name="T")
    device = eid(hass, "T", "dryness")[1]
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN, "log_watering", {"device_id": device, "drip_minutes": 5}, blocking=True)


BACKYARD = {
    "temperature": "wx_temperature", "humidity": "wx_humidity", "wind": "wx_wind_speed",
    "rain": "wx_rain_today", "uv": "wx_uv", "solar": "wx_solar",
}


def install_backyard_weather(hass):
    """The entities Backyard Weather creates, one of them renamed by the user."""
    other = MockConfigEntry(domain="backyard_weather")
    other.add_to_hass(hass)
    registry = er.async_get(hass)
    for name, unique_id in BACKYARD.items():
        registry.async_get_or_create(
            "sensor", "backyard_weather", unique_id, config_entry=other,
            suggested_object_id=f"my_{name}" if name == "rain" else unique_id)
    return other


async def test_backyard_weather_is_the_default(hass, entry):
    coordinator = entry.runtime_data
    assert coordinator.sensors == {}
    other = install_backyard_weather(hass)
    await coordinator.async_refresh()  # noticed without any setting changed
    assert len(coordinator.sensors) == 6
    assert coordinator.sensors["rain_sensor"] == "sensor.my_rain"

    # untick UV, and replace temperature with another sensor
    hass.states.async_set("sensor.shed", "70", {"state_class": "measurement"})
    flows = hass.config_entries.options
    r = await flows.async_init(entry.entry_id)
    shown = r["data_schema"]({})
    assert len(shown["backyard_readings"]) == 6 and shown["sidebar"] is True
    r = await flows.async_configure(r["flow_id"], {
        **shown, "temperature_sensor": "sensor.shed",
        "backyard_readings": [k for k in shown["backyard_readings"] if k != "uv_sensor"]})
    await hass.async_block_till_done()
    sensors = entry.runtime_data.sensors
    assert sensors["temperature_sensor"] == "sensor.shed"
    assert "uv_sensor" not in sensors and "solar_sensor" in sensors

    # unticking everything means Open-Meteo, and stays that way
    r = await flows.async_init(entry.entry_id)
    r = await flows.async_configure(r["flow_id"], {"sidebar": True, "hose_flow": 5, "backyard_readings": []})
    await hass.async_block_till_done()
    assert entry.runtime_data.sensors == {}
    assert hass.states.get("sensor.garden_weather_source").state == "online"

    # removed: the field goes, and the choice is remembered
    await hass.config_entries.async_remove(other.entry_id)
    r = await flows.async_init(entry.entry_id)
    assert "backyard_readings" not in r["data_schema"]({})
    r = await flows.async_configure(r["flow_id"], {"sidebar": True, "hose_flow": 5})
    assert entry.options["backyard_readings"] == []


async def test_disabled_backyard_entity_is_skipped(hass, entry):
    install_backyard_weather(hass)
    er.async_get(hass).async_update_entity(
        "sensor.wx_uv", disabled_by=er.RegistryEntryDisabler.USER)
    await entry.runtime_data.async_refresh()
    assert "uv_sensor" not in entry.runtime_data.sensors


async def test_sidebar_page(hass, entry):
    def page():
        return hass.data.get("frontend_panels", {}).get("gardening")

    first = page()
    assert first.sidebar_title == "Gardening"
    # Adding a plant reloads the integration. The page must not blink out, or
    # Home Assistant sends whoever is viewing it to the Overview.
    seen = []
    hass.bus.async_listen("panels_updated", lambda _event: seen.append(page()))
    await add(hass, entry, "tomato", name="T")
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert page() is first and not seen

    flows = hass.config_entries.options
    for wanted in (False, True):
        r = await flows.async_init(entry.entry_id)
        await flows.async_configure(r["flow_id"], {"sidebar": wanted, "hose_flow": 5})
        await hass.async_block_till_done()
        assert bool(page()) is wanted
    await hass.config_entries.async_set_disabled_by(entry.entry_id, ConfigEntryDisabler.USER)
    assert page() is None
    await hass.config_entries.async_set_disabled_by(entry.entry_id, None)
    assert page()
    await hass.config_entries.async_remove(entry.entry_id)
    assert page() is None


async def test_page_of_someone_else_is_left_alone(hass, entry):
    await hass.config_entries.async_remove(entry.entry_id)
    mine = Mock(component_name="x")
    hass.data["frontend_panels"]["gardening"] = mine
    other = MockConfigEntry(domain=DOMAIN)
    other.add_to_hass(hass)
    assert await hass.config_entries.async_setup(other.entry_id)
    await hass.async_block_till_done()
    assert hass.data["frontend_panels"]["gardening"] is mine
    await hass.config_entries.async_remove(other.entry_id)
    assert hass.data["frontend_panels"]["gardening"] is mine


async def test_station_without_uv_sensor(hass, entry, monkeypatch):
    """A reading the station never reports comes from Open-Meteo, quietly."""
    install_backyard_weather(hass)
    now = int(dt_util.utcnow().timestamp()) // 3600 * 3600

    async def local(_hass, sensors, _start):
        return {k: {} if k == "uv_sensor" else {now - 7200: 1.0} for k in sensors}

    monkeypatch.setattr("custom_components.thirsty_garden.coordinator.fetch_local", local)
    await entry.runtime_data.async_refresh()
    source = hass.states.get("sensor.garden_weather_source")
    assert source.state == "local"
    assert source.attributes["uv"] == "Open-Meteo"
    assert source.attributes["temperature"] == "sensor.wx_temperature (1 of the last 24 hours)"


async def test_form_explains_midsummer_sun(hass, entry):
    hass.config.latitude, hass.config.longitude = 40, -100
    await hass.config.async_set_time_zone("America/Chicago")
    flows = hass.config_entries.subentries
    r = await flows.async_init((entry.entry_id, "plant"), context={"source": "user"})
    r = await flows.async_configure(r["flow_id"], {"query": "tomato"})
    r = await flows.async_configure(r["flow_id"], {"match": "local:0"})
    text = r["description_placeholders"]
    assert text["max_hours"] == "15.0" and text["solstice"] == "June 21"
    assert text["sunrise"] == "6:11 AM" and text["sunset"] == "9:11 PM"
    # southern summer
    hass.config.latitude = -34
    r = await flows.async_configure(r["flow_id"], {**r["data_schema"]({}), "sun_end": "08:00:00"})
    assert r["errors"] and r["description_placeholders"]["solstice"] == "December 21"


async def test_group_of_trees(hass, entry):
    """Nine plums in a hedge are one entry, watered and logged together."""
    await add(hass, entry, "american plum", name="Plum hedge", days_since_water=30, count=9,
              spread=96, spacing=48, trunk=2, emitters=2, emitter_flow=1)
    data = next(iter(entry.subentries.values())).data
    assert data["count"] == 9 and data["spacing_cm"] == pytest.approx(121.92)
    assert data["trunk_cm"] == pytest.approx(5.08)
    sensor, device = eid(hass, "Plum hedge", "dryness")
    a = hass.states.get(sensor).attributes
    assert a["count"] == 9 and a["trunk_guide_liters"] == pytest.approx(9 * 20 * 3.785, rel=0.01)
    # 18 emitters at 1 gal/h
    assert a["drip_minutes"][1] == pytest.approx(a["drip_gallons"][1] / 18 * 60, abs=1)
    await hass.services.async_call(
        DOMAIN, "log_watering", {"device_id": device, "drip_minutes": 60}, blocking=True)
    assert hass.states.get(sensor).attributes["last_amount_liters"] == pytest.approx(18 * 3.785, rel=0.01)

    # change the group later
    sub = next(iter(entry.subentries.values()))
    flows = hass.config_entries.subentries
    r = await flows.async_init(
        (entry.entry_id, "plant"), context={"source": "reconfigure", "subentry_id": sub.subentry_id})
    same = r["data_schema"]({})
    assert (same["count"], same["spacing"], same["trunk"]) == (9, 48, 2)
    await flows.async_configure(r["flow_id"], {**same, "count": 8})
    await hass.async_block_till_done()
    assert hass.states.get(sensor).attributes["count"] == 8


async def test_trunk_is_only_asked_for_trees(hass, entry):
    flows = hass.config_entries.subentries
    for query, asked in (("tomato", False), ("honeycrisp", True), ("chokecherry", True)):
        r = await flows.async_init((entry.entry_id, "plant"), context={"source": "user"})
        r = await flows.async_configure(r["flow_id"], {"query": query})
        r = await flows.async_configure(r["flow_id"], {"match": "local:0"})
        assert ("trunk" in r["data_schema"]({})) is asked


async def test_measurements_for_the_page(hass, entry):
    w = hass.states.get("sensor.garden_plants_needing_water").attributes["weather_24h"]
    assert w["evaporation_mm"] > 0 and w["measured"] == []
