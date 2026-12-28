"""The water model."""

import time

import pytest

from custom_components.thirsty_garden.model import (
    Plant, Watering, assess, hue, reference_et, window_overlap,
)
from custom_components.thirsty_garden.weather import merge, parse_open_meteo

TOMATO = dict(kc=1.15, root_m=0.7, p=0.4, spread_cm=60, sun_start=5, sun_end=19)
DAY = 86400


def run(plant, payload, days=3, waterings=(), **kw):
    now = time.time()
    hours = parse_open_meteo(payload(now, **kw))
    return assess(plant, hours, now, now - days * DAY, list(waterings))


def test_reference_et_matches_fao56_example_19():
    """N'Diaye, Senegal: 0.63 mm/h at 14-15 h and 0.00 at 02-03 h."""
    solar = 2.450 / 0.0036
    day, ratio = reference_et(38, 52, 3.3 / 0.748, solar, solar, 3.543 / 0.0036, 0.8)
    assert day == pytest.approx(0.63, abs=0.02)
    night, _ = reference_et(28, 90, 1.9 / 0.748, 0, 0, 0, 0.8)
    assert night == pytest.approx(0.0, abs=0.02)


def test_daily_use_is_realistic(payload):
    r = run(Plant(**TOMATO), payload, days=2)
    assert 5 < r.et_24h_mm < 11


def test_dries_out_then_soak_resets(payload):
    dry = run(Plant(**TOMATO), payload, days=12)
    assert dry.needs_water and dry.status in ("water", "urgent")
    wet = run(Plant(**TOMATO), payload, days=12, waterings=[Watering(time.time() - 60)])
    assert wet.ratio < 0.05 and not wet.needs_water
    assert wet.next_ts > time.time() + DAY


def test_partial_watering_is_credited(payload):
    plant = Plant(**TOMATO)
    before = run(plant, payload, days=5)
    after = run(plant, payload, days=5, waterings=[Watering(time.time() - 60, liters=5)])
    assert before.need_l - after.need_l == pytest.approx(4.5, abs=0.05)


def test_shade_uses_less(payload):
    used = [
        run(Plant(**{**TOMATO, **extra}), payload).et_24h_mm
        for extra in (
            {}, {"sun_end": 11}, {"sun_end": 11, "shade": "dappled"}, {"shade": "none"},
        )
    ]
    assert used == sorted(used, reverse=True) and used[-1] < 0.65 * used[0]


def test_water_wise_plants_last_longer(payload):
    lavender = Plant(kc=0.25, root_m=0.6, p=0.6, spread_cm=60, sun_start=5, sun_end=19)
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


def test_cold_holds_and_dormancy(payload):
    r = run(Plant(**TOMATO), payload, days=90, temp=-12)
    assert r.hold == "cold" and not r.needs_water


def test_pot_needs_water_sooner(payload):
    pot = run(Plant(**TOMATO, location="pot", pot_cm=30), payload, days=2)
    assert pot.ratio > 1 and pot.need_l < 6


def test_window_and_hue():
    assert window_overlap(8, 8.5, 12) == 0.5
    assert window_overlap(23, 22, 2) == 1 and window_overlap(1, 22, 2) == 1
    assert hue(0) == 120 and hue(1) == 15 and hue(3) == 0


def test_local_sensors_override(payload):
    hours = parse_open_meteo(payload())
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
    hours = parse_open_meteo(payload())
    cold, warm = hours[0], hours[1]
    cold.temp, cold.rain, warm.temp, warm.rain = -3, 2.0, 15, 2.0
    merge(hours, {"rain_sensor": {cold.start: 0.0, warm.start: 0.0}})
    assert cold.rain == 2.0 and warm.rain == 0.0
