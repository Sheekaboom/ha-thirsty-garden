"""Soil water balance for garden plants. Pure Python, no Home Assistant imports.

Method: FAO Irrigation and Drainage Paper 56. Each plant is a "bucket" of soil
water. Hourly reference evapotranspiration (Penman-Monteith) scaled by the
plant's crop coefficient empties it; rain and watering refill it.
All depths are millimetres; 1 mm over 1 m2 is 1 litre.
"""

from __future__ import annotations

from dataclasses import dataclass
import math

HOUR = 3600

# Plant-available water, mm of water per metre of soil depth.
SOIL_MM_PER_M = {"sand": 80, "loam": 160, "clay": 150, "potting": 200}
WATER_NEED_KC = {
    "very_low": 0.15,
    "low": 0.25,
    "moderate": 0.5,
    "high": 0.8,
    "very_high": 1.1,
}
# Share of the direct beam that reaches the plant during its sun window.
SHADE_TRANSMISSION = {"open": 1.0, "light": 0.7, "dappled": 0.4, "none": 0.0}
SKY_VIEW_IN_SHADE = 0.7  # diffuse light reaching a plant when it is shaded
STAGE_ROOTS = {"seedling": 0.3, "new": 0.5, "established": 1.0}
STAGE_KC = {"seedling": 0.6, "new": 1.0, "established": 1.0}

RAISED_BED_DEPTH_M = 0.4
RAIN_EFFICIENCY = 0.8
DRIP_EFFICIENCY = 0.9
HOSE_EFFICIENCY = 0.75
MULCH_FACTOR = 0.85
RANGE = 0.2  # amounts are quoted as +/- 20 %

SOON = 0.6  # share of the easy-to-reach water used up
COLD_C = 4.0


@dataclass(slots=True)
class Hour:
    """Weather over one hour beginning at `start` (UTC epoch seconds)."""

    start: int
    temp: float  # degC
    rh: float  # %
    wind: float  # m/s at 10 m
    direct: float  # W/m2 on a horizontal surface
    diffuse: float  # W/m2
    toa: float  # W/m2 top of atmosphere
    rain: float = 0.0  # mm
    rain_prob: float = 100.0  # %
    uv: float = 0.0
    local_hour: float = 0.0  # local clock time at start, 0-24


@dataclass(slots=True)
class Plant:
    """Everything the model needs to know about one plant."""

    kc: float
    root_m: float
    p: float
    spread_cm: float
    evergreen: bool = False
    sun_start: float = 0.0
    sun_end: float = 24.0
    shade: str = "open"
    location: str = "ground"  # ground, raised, pot
    pot_cm: float = 30.0
    covered: bool = False
    soil: str = "loam"
    stage: str = "established"
    mulch: bool = False

    @property
    def area_m2(self) -> float:
        """Soil area that supplies the plant."""
        d = (self.pot_cm if self.location == "pot" else self.spread_cm) / 100
        return math.pi / 4 * max(d, 0.05) ** 2

    @property
    def depth_m(self) -> float:
        """Effective root depth."""
        if self.location == "pot":
            return max(0.05, 0.9 * self.pot_cm / 100)
        depth = self.root_m * STAGE_ROOTS[self.stage]
        if self.location == "raised":
            depth = min(depth, RAISED_BED_DEPTH_M)
        return max(depth, 0.08)

    @property
    def total_mm(self) -> float:
        """Total available water (TAW)."""
        soil = "potting" if self.location == "pot" else self.soil
        return SOIL_MM_PER_M[soil] * self.depth_m

    @property
    def ready_mm(self) -> float:
        """Water the plant can use before it is stressed (RAW)."""
        return self.total_mm * self.p

    @property
    def demand(self) -> float:
        """Multiplier from reference ET to this plant's water use."""
        value = self.kc * STAGE_KC[self.stage]
        if self.mulch:
            value *= MULCH_FACTOR
        if self.location == "pot":
            # Foliage usually overhangs the pot, so a small soil surface
            # has to feed a bigger canopy.
            value *= min(3.0, max(1.0, (self.spread_cm / max(self.pot_cm, 5)) ** 2))
        return value


@dataclass(slots=True)
class Watering:
    """One watering. `liters` of None means a full soak."""

    ts: float
    liters: float | None = None
    efficiency: float = DRIP_EFFICIENCY


@dataclass(slots=True)
class Result:
    """What to tell the user about one plant."""

    ratio: float  # 0 = full, 1 = time to water
    status: str  # ok, soon, water, urgent
    hold: str | None  # rain, cold
    deficit_mm: float
    soil_percent: float
    need_l: float  # water the roots are short of
    drip_l: float
    hose_l: float
    next_ts: float | None  # when it will next need water
    et_24h_mm: float
    rain_24h_mm: float
    rain_expected_mm: float

    @property
    def needs_water(self) -> bool:
        """True when the plant should be watered now."""
        return self.ratio >= 1 and self.hold is None


def reference_et(
    temp: float,
    rh: float,
    wind10: float,
    solar: float,
    open_solar: float,
    toa: float,
    clear_ratio: float,
) -> tuple[float, float]:
    """Hourly reference ET in mm (FAO-56 eq. 53).

    `solar` is what reaches the plant; `open_solar` is the open-sky value, used
    only to judge cloudiness. Returns (et, clear_ratio) so that the last
    daytime cloudiness carries through the night.
    """
    rs = solar * 0.0036  # W/m2 -> MJ/m2/h
    ra = toa * 0.0036
    if ra > 0.2:
        clear_ratio = min(1.0, max(0.3, open_solar * 0.0036 / (0.75 * ra)))
    es = 0.6108 * math.exp(17.27 * temp / (temp + 237.3))
    ea = es * min(100.0, max(1.0, rh)) / 100
    slope = 4098 * es / (temp + 237.3) ** 2
    rnl = (
        2.043e-10
        * (temp + 273.16) ** 4
        * (0.34 - 0.14 * math.sqrt(ea))
        * (1.35 * clear_ratio - 0.35)
    )
    rn = 0.77 * rs - rnl
    ground = 0.1 * rn if toa > 0 else 0.5 * rn
    gamma = 0.0665
    u2 = max(0.5, wind10 * 0.748)
    et = (
        0.408 * slope * (rn - ground)
        + gamma * 37 / (temp + 273) * u2 * (es - ea)
    ) / (slope + gamma * (1 + 0.34 * u2))
    return max(0.0, et), clear_ratio


def window_overlap(hour: float, start: float, end: float) -> float:
    """Fraction of the clock hour beginning at `hour` inside [start, end)."""
    if start == end:
        return 0.0
    if end < start:  # wraps midnight
        return window_overlap(hour, start, 24) + window_overlap(hour, 0, end)
    return max(0.0, min(hour + 1, end) - max(hour, start))


def plant_light(hour: Hour, plant: Plant) -> float:
    """Solar radiation reaching the plant, W/m2."""
    if hour.toa <= 0:
        return 0.0
    share = window_overlap(hour.local_hour, plant.sun_start, plant.sun_end)
    beam = share * SHADE_TRANSMISSION[plant.shade]
    sky = beam + (1 - beam) * SKY_VIEW_IN_SHADE
    return hour.direct * beam + hour.diffuse * sky


def warmth_factors(hours: list[Hour]) -> list[float]:
    """Growth activity 0-1 from the trailing 7-day mean temperature."""
    out: list[float] = []
    total = 0.0
    for i, hour in enumerate(hours):
        total += hour.temp
        if i >= 168:
            total -= hours[i - 168].temp
        mean = total / min(i + 1, 168)
        out.append(min(1.0, max(0.0, (mean - 4) / 8)))
    return out


def _simulate(
    plant: Plant,
    hours: list[Hour],
    warmth: list[float],
    now: float,
    start_ts: float,
    waterings: list[Watering],
) -> tuple[float, float | None, float, float]:
    """Return (deficit now, next due ts, ET last 24 h, rain last 24 h)."""
    total, ready = plant.total_mm, plant.ready_mm
    demand, area = plant.demand, plant.area_m2
    dormant = 0.6 if plant.evergreen else 0.3
    events = sorted(waterings, key=lambda w: w.ts)
    index = 0
    deficit = 0.0
    now_deficit: float | None = None
    et24 = rain24 = 0.0
    clear = 0.7

    def apply(until: float, value: float) -> float:
        nonlocal index
        while index < len(events) and events[index].ts <= until:
            event = events[index]
            index += 1
            if event.ts < start_ts:
                continue
            if event.liters is None:
                value = 0.0
            else:
                value = max(0.0, value - event.liters * event.efficiency / area)
        return value

    for i, hour in enumerate(hours):
        end = hour.start + HOUR
        future = end > now
        if future and now_deficit is None:
            deficit = apply(now, deficit)
            now_deficit = deficit
            if deficit >= ready:
                return deficit, now, et24, rain24
        light = plant_light(hour, plant)
        et0, clear = reference_et(
            hour.temp, hour.rh, hour.wind, light,
            hour.direct + hour.diffuse, hour.toa, clear,
        )
        if end <= start_ts:
            continue
        active = dormant + (1 - dormant) * warmth[i]
        # Past the easy-to-reach water, plants slow down (FAO-56 Ks).
        stress = 1.0
        if deficit > ready:
            stress = max(0.0, (total - deficit) / (total - ready))
        use = et0 * demand * active * stress
        rain = 0.0
        if not plant.covered:
            rain = hour.rain * RAIN_EFFICIENCY
            if future:
                rain *= hour.rain_prob / 100
        deficit = min(total, max(0.0, deficit + use - rain))
        if not future:
            deficit = apply(end, deficit)
            if hour.start >= now - 25 * HOUR:
                et24 += use
                rain24 += rain
        elif deficit >= ready:
            return now_deficit or 0.0, end, et24, rain24
    if now_deficit is None:
        now_deficit = apply(now, deficit)
    return now_deficit, None, et24, rain24


def assess(
    plant: Plant,
    hours: list[Hour],
    now: float,
    start_ts: float,
    waterings: list[Watering],
    warmth: list[float] | None = None,
) -> Result:
    """Work out how dry a plant is and how much water it wants."""
    warmth = warmth if warmth is not None else warmth_factors(hours)
    deficit, due, et24, rain24 = _simulate(
        plant, hours, warmth, now, start_ts, waterings
    )
    total, ready = plant.total_mm, plant.ready_mm
    ratio = deficit / ready

    ahead = [h for h in hours if now < h.start + HOUR <= now + 48 * HOUR]
    expected = 0.0
    if not plant.covered:
        expected = sum(h.rain * h.rain_prob / 100 * RAIN_EFFICIENCY for h in ahead)

    if deficit >= ready + 0.5 * (total - ready):
        status = "urgent"
    elif ratio >= 1:
        status = "water"
    elif ratio >= SOON:
        status = "soon"
    else:
        status = "ok"

    hold = None
    if ahead and max(h.temp for h in ahead[:24]) < COLD_C:
        hold = "cold"
    elif status != "urgent" and ratio >= SOON and expected >= 0.5 * deficit:
        hold = "rain"

    need = deficit * plant.area_m2
    return Result(
        ratio=ratio,
        status=status,
        hold=hold,
        deficit_mm=deficit,
        soil_percent=100 * (1 - deficit / total),
        need_l=need,
        drip_l=need / DRIP_EFFICIENCY,
        hose_l=need / HOSE_EFFICIENCY,
        next_ts=due,
        et_24h_mm=et24,
        rain_24h_mm=rain24,
        rain_expected_mm=expected,
    )


def hue(ratio: float) -> int:
    """Colour hue: 120 is green (just watered), 0 is red (overdue)."""
    return round(max(0.0, 120 - 105 * ratio))
