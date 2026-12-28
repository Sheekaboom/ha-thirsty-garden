"""The water model."""

from datetime import UTC, datetime

import pytest

from custom_components.thirsty_garden.model import (
    Hour, Plant, Watering, assess, hue, reference_et, seasons, sun_share,
)
from custom_components.thirsty_garden.season import summer_solstice, sun_day
from custom_components.thirsty_garden.weather import merge, parse_open_meteo, summary

TOMATO = dict(kc=1.15, root_m=0.7, p=0.4, spread_cm=60, category="vegetable")
APPLE = dict(kc=0.95, root_m=1.0, p=0.5, spread_cm=244, category="fruit tree")
DAY = 86400
JULY = datetime(2026, 7, 10, 18, tzinfo=UTC).timestamp()
JANUARY = datetime(2026, 1, 15, 18, tzinfo=UTC).timestamp()
HOME = dict(lat=40.0, lon=-100.0)


def run(plant, payload, days=3, waterings=(), now=JULY, **kw):
    hours = parse_open_meteo(payload(now, **{**HOME, **kw}), HOME["lat"], HOME["lon"])
    return assess(plant, hours, now, now - days * DAY, list(waterings))


def test_reference_et_matches_fao56_example_19():
    """N'Diaye, Senegal: 0.63 mm/h at 14-15 h and 0.00 at 02-03 h."""
    solar = 2.450 / 0.0036
    day, ratio = reference_et(38, 52, 3.3 / 0.748, solar, solar, 3.543 / 0.0036, 0.8)
    assert day == pytest.approx(0.63, abs=0.02)
    night, _ = reference_et(28, 90, 1.9 / 0.748, 0, 0, 0, 0.8)
    assert night == pytest.approx(0.0, abs=0.02)


def test_daily_use_is_realistic(payload):
    assert 5 < run(Plant(**TOMATO), payload, days=2).et_24h_mm < 11


def test_dries_out_then_soak_resets(payload):
    dry = run(Plant(**TOMATO), payload, days=12)
    assert dry.needs_water and dry.status in ("water", "urgent") and not dry.dormant
    wet = run(Plant(**TOMATO), payload, days=12, waterings=[Watering(JULY - 60)])
    # assess() is given the soak; the coordinator also moves the start to it
    assert wet.ratio < 0.05 and not wet.needs_water
    assert wet.next_ts > JULY + DAY


def test_partial_watering_is_credited(payload):
    plant = Plant(**TOMATO)
    before = run(plant, payload, days=5)
    after = run(plant, payload, days=5, waterings=[Watering(JULY - 60, liters=5)])
    assert before.need_l - after.need_l == pytest.approx(4.5, abs=0.05)


def test_shade_uses_less(payload):
    used = [
        run(Plant(**{**TOMATO, **extra}), payload).et_24h_mm
        for extra in ({}, {"sun_to": 0.5}, {"sun_to": 0.5, "shade": "dappled"}, {"shade": "none"})
    ]
    assert used == sorted(used, reverse=True) and used[-1] < 0.65 * used[0]


def test_water_wise_plants_last_longer(payload):
    lavender = Plant(kc=0.25, root_m=0.6, p=0.6, spread_cm=60)
    assert run(lavender, payload, days=12).ratio < run(Plant(**TOMATO), payload, days=12).ratio / 3


def test_rain_refills_unless_covered(payload):
    rain = {-h: 10.0 for h in range(3, 9)}
    assert run(Plant(**TOMATO), payload, days=6, rain=rain).ratio < 0.1
    assert run(Plant(**TOMATO, covered=True), payload, days=6, rain=rain).ratio > 0.5


def test_forecast_rain_holds_watering(payload):
    plant = Plant(**TOMATO)
    days = next(d for d in range(1, 20) if run(plant, payload, days=d).ratio >= 1)
    r = run(plant, payload, days=days, rain={h: 12.0 for h in range(6, 11)})
    assert r.hold == "rain" and not r.needs_water


def test_pot_needs_water_sooner(payload):
    pot = run(Plant(**TOMATO, location="pot", pot_cm=30), payload, days=2)
    assert pot.ratio > 1 and pot.need_l < 6


# --- seasons


def test_winter_garden_is_dormant(payload):
    """Cold winter: tomatoes are done, trees rest."""
    tomato = run(Plant(**TOMATO), payload, days=80, now=JANUARY, temp=0)
    assert tomato.status == "dormant" and not tomato.needs_water
    assert tomato.ratio == 0 and tomato.need_l == 0 and tomato.next_ts is None
    apple = run(Plant(**APPLE), payload, days=10, now=JANUARY, temp=0)
    assert apple.dormant and not apple.needs_water


def test_same_day_in_a_warm_climate_is_not_dormant(payload):
    r = run(Plant(**TOMATO), payload, days=20, now=JANUARY, temp=18)
    assert not r.dormant and r.needs_water


def test_january_warm_spell_does_not_wake_plants():
    def day(temp):
        return [Hour(0, temp, 40, 2, 0, 0, 0, day_hours=9.6)] * 24
    assert seasons(day(1) * 20 + day(15) * 5)[-1] == (0.0, True)
    # the same temperatures with long days are spring
    spring = [Hour(0, 15, 40, 2, 0, 0, 0, day_hours=13)] * 24 * 25
    assert seasons(spring)[-1] == (1.0, False)


def test_growth_starts_gradually_in_spring():
    cool = [Hour(0, 8, 40, 2, 0, 0, 0, day_hours=13)] * 24 * 25
    assert seasons(cool)[-1] == (0.5, False)


@pytest.mark.parametrize(("extra", "days"), [({}, 28), ({"evergreen": True}, 15), ({"stage": "new"}, 15)])
def test_dry_winter_needs_an_occasional_drink(payload, extra, days):
    """CSU Extension: monthly, or twice a month for evergreens and new plants."""
    plant = Plant(**APPLE, **extra)
    mild = dict(now=JANUARY, temp=2)  # reaches 9 C in the afternoon
    before, after = (run(plant, payload, days=d, **mild) for d in (days - 1, days + 1))
    assert before.dormant and not before.needs_water
    assert after.dormant and after.needs_water
    # CSU: 10 gallons per inch of trunk. An 8 ft wide tree is 2 to 4 inches.
    assert 20 < after.drip_l / 3.785 < 45


def test_winter_drink_amounts_for_shrubs(payload):
    """CSU Extension: 5 gallons below 3 ft, 18 gallons above 6 ft."""
    for feet, gallons in ((3, 5), (6, 18)):
        shrub = Plant(kc=0.5, root_m=0.6, p=0.5, spread_cm=feet * 30.5, category="shrub")
        r = run(shrub, payload, days=40, now=JANUARY, temp=2)
        assert r.drip_l / 3.785 == pytest.approx(gallons, rel=0.15)


def test_winter_moisture_counts(payload):
    plant, mild = Plant(**APPLE), dict(days=60, now=JANUARY, temp=2)
    assert run(plant, payload, **mild).needs_water
    assert not run(plant, payload, rain={-200: 13.0}, **mild).needs_water
    assert run(plant, payload, rain={-200: 3.0}, **mild).needs_water  # a dusting
    enough = Watering(JANUARY - 5 * DAY, liters=plant.winter_l)
    assert not run(plant, payload, waterings=[enough], **mild).needs_water
    splash = Watering(JANUARY - 5 * DAY, liters=5)
    assert run(plant, payload, waterings=[splash], **mild).needs_water


@pytest.mark.parametrize(("weather", "hold"), [
    ({"temp": -9}, "cold"), ({"temp": 2, "snow": 0.1}, "snow"), ({"temp": 2, "soil": -1}, "cold"),
    ({"temp": 2, "rain": {h: 6.0 for h in range(5, 9)}}, "rain"),
])
def test_winter_watering_waits_for_a_suitable_day(payload, weather, hold):
    r = run(Plant(**APPLE), payload, days=60, now=JANUARY, **weather)
    assert r.hold == hold and not r.needs_water and r.ratio >= 1


def test_cold_is_not_mentioned_when_nothing_is_due(payload):
    r = run(Plant(**APPLE), payload, days=2, now=JANUARY, temp=-9)
    assert r.hold is None and r.status == "ok"


# --- daylight


def test_daylight():
    noon, hours = summer_solstice(2026, 40, -100)
    assert hours == pytest.approx(15.01, abs=0.03)  # checked against astral
    assert datetime.fromtimestamp(noon, UTC).strftime("%m-%d %H") == "06-21 18"
    assert summer_solstice(2026, -33.9, 151.2)[1] == pytest.approx(14.41, abs=0.03)
    assert sun_day(JANUARY, 40, -100)[1] == pytest.approx(9.6, abs=0.1)
    assert summer_solstice(2026, 80, 0)[1] == 24 and sun_day(JANUARY, 80, 0)[1] == 0


def test_sun_window_follows_the_season(payload):
    """Morning sun stays morning sun in winter, whatever the clock says."""
    for now in (JULY, JANUARY):
        hours = parse_open_meteo(payload(now, **HOME), HOME["lat"], HOME["lon"])
        lit = [h for h in hours if h.toa > 0]
        morning = [h for h in lit if sun_share(h, 0, 0.5) == 1]
        assert morning and all(h.sun_at < 0.5 for h in morning)
        assert len(morning) == pytest.approx(len(lit) / 2, rel=0.15)
        assert all(sun_share(h, 0, 1) == pytest.approx(1) for h in lit if 0 < h.sun_at < 0.9)


def test_window_edges_and_hue():
    hour = Hour(0, 20, 50, 2, 1, 1, 1, sun_at=0.4, sun_step=0.1)
    assert sun_share(hour, 0.45, 1) == pytest.approx(0.5)
    assert sun_share(hour, 0.6, 1) == 0
    assert sun_share(hour, 0.9, 0.45) == pytest.approx(0.5)  # wraps midnight
    assert hue(0) == 120 and hue(1) == 15 and hue(3) == 0


# --- readings


def test_local_sensors_override(payload):
    hours = parse_open_meteo(payload(JULY), 0, 0)
    noon = max(hours, key=lambda h: h.direct)
    before = noon.direct
    merge(hours, {
        "temperature_sensor": {noon.start: 40.0},
        "rain_sensor": {noon.start: 3.0},
        "uv_sensor": {noon.start: noon.uv / 2},
    })
    assert noon.temp == 40 and noon.rain == 3
    assert noon.direct == pytest.approx(before / 2)


def test_gauge_does_not_erase_snow(payload):
    """A gauge reads zero while it snows; keep the modelled amount then."""
    hours = parse_open_meteo(payload(), 0, 0)
    cold, warm = hours[0], hours[1]
    cold.temp, cold.rain, warm.temp, warm.rain = -3, 2.0, 15, 2.0
    merge(hours, {"rain_sensor": {cold.start: 0.0, warm.start: 0.0}})
    assert cold.rain == 2.0 and warm.rain == 0.0


def test_snow_and_soil_values_are_optional(payload):
    data = payload(JULY)
    del data["hourly"]["snow_depth"]
    data["hourly"]["soil_temperature_6cm"] = [None] * len(data["hourly"]["time"])
    hour = parse_open_meteo(data, 0, 0)[0]
    assert hour.snow_m == 0 and hour.soil_c is None


# --- groups and trunks


def test_group_multiplies_amounts_but_not_dryness(payload):
    one, nine = (run(Plant(**APPLE, count=n), payload, days=10) for n in (1, 9))
    assert nine.ratio == pytest.approx(one.ratio)
    assert nine.need_l == pytest.approx(9 * one.need_l)


def test_group_watering_is_shared(payload):
    """The same share of the need has the same effect, whatever the group size."""
    results = []
    for n in (1, 9):
        plant = Plant(**APPLE, count=n)
        half = run(plant, payload, days=10).drip_l / 2
        results.append(run(plant, payload, days=10, waterings=[Watering(JULY - 60, half)]).ratio)
    assert results[0] == pytest.approx(results[1])


def test_hedge_shares_soil():
    alone = Plant(**APPLE).area_m2
    row = {gap: Plant(**APPLE, count=9, spacing_cm=gap).area_m2 for gap in (0, 60, 122, 244, 500)}
    # 8 gaps of 1.22 m, 2.44 m wide, plus one full circle for the two ends
    assert row[122] == pytest.approx(8 * 1.22 * 2.44 + alone)
    assert alone < row[60] < row[122] < row[244] == row[500] == row[0] == pytest.approx(9 * alone)
    pots = Plant(**TOMATO, location="pot", count=4, spacing_cm=5)
    assert pots.area_m2 == pytest.approx(4 * Plant(**TOMATO, location="pot").area_m2)


def test_trunk_sets_the_winter_amount(payload):
    """CSU Extension: 10 gallons per inch of trunk diameter."""
    mild = dict(days=60, now=JANUARY, temp=2)
    for inches in (2, 5):
        r = run(Plant(**APPLE, trunk_cm=inches * 2.54), payload, **mild)
        assert r.needs_water and r.drip_l / 3.785 == pytest.approx(10 * inches, rel=0.01)
    nine = run(Plant(**APPLE, trunk_cm=2.54, count=9), payload, **mild)
    assert nine.drip_l / 3.785 == pytest.approx(90, rel=0.01)
    shrub = Plant(kc=0.5, root_m=0.6, p=0.5, spread_cm=90, category="shrub", trunk_cm=10)
    assert shrub.trunk_l is None


def test_trunk_does_not_change_the_growing_season(payload):
    plain, measured = (run(Plant(**APPLE, trunk_cm=t), payload, days=10) for t in (0, 8))
    assert plain == measured


def test_weather_summary(payload):
    hours = parse_open_meteo(
        payload(JULY, rain={-3: 2.0, -50: 5.0, -400: 9.0, 10: 4.0}, **HOME), 40, -100)
    w = summary(hours, JULY, seasons(hours))
    assert (w["rain_mm"], w["rain_7d_mm"], w["rain_next_48h_mm"]) == (2, 7, 4)
    assert 5 < w["evaporation_mm"] < 10 and w["day_hours"] == pytest.approx(14.8, abs=0.2)
    assert w["low_c"] < 20 < w["high_c"] and w["humidity"] == 40 and w["dormant"] is False
    assert summary([], JULY, []) == {}
