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
COLD_C = 4.4  # 40 F, below which extension services advise against watering
FROZEN_SOIL_C = 0.5
SNOW_COVER_M = 0.02

# Dormancy: the last three weeks were cold, or cool while the days are short.
# A warm spell in January therefore does not wake a tree up.
DORMANT_C = 4.0
DORMANT_SHORT_DAYS_C = 7.0
SHORT_DAY_H = 11.5

# Winter watering, after Colorado State University Extension: about monthly in
# dry spells, twice a month for evergreens and new plants.
WINTER_DAYS = 28
WINTER_DAYS_TENDER = 15
WINTER_MM = 25.0
WINTER_RAIN_MM = 12.0  # rain or melted snow that replaces a winter watering
WINTER_TREE_L_PER_M = 56.0  # when the trunk is unknown, about 4.5 gal/ft of width
TRUNK_L_PER_CM = 37.854 / 2.54  # 10 gallons per inch of trunk diameter
NO_WINTER_WATER = {"vegetable", "annual", "herb", "tropical", "succulent"}
TREES = {"tree", "fruit tree"}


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
    sun_at: float = 0.0  # position in the day: 0 is sunrise, 1 is sunset
    sun_step: float = 1 / 12  # how far `sun_at` moves in this hour
    day_hours: float = 12.0  # length of the day
    snow_m: float = 0.0  # snow on the ground
    soil_c: float | None = None  # near-surface soil temperature


@dataclass(slots=True)
class Plant:
    """Everything the model needs to know about one plant."""

    kc: float
    root_m: float
    p: float
    spread_cm: float
    evergreen: bool = False
    category: str = "perennial"
    count: int = 1  # plants watered together as one group
    spacing_cm: float = 0.0  # trunk to trunk within a group; 0 if not touching
    trunk_cm: float = 0.0  # 0 if unknown
    # When direct sun starts and ends, as a share of the day (0 is sunrise, 1 is
    # sunset). A share, not a clock time, so that it holds in every season.
    sun_from: float = 0.0
    sun_to: float = 1.0
    shade: str = "open"
    location: str = "ground"  # ground, raised, pot
    pot_cm: float = 30.0
    covered: bool = False
    soil: str = "loam"
    stage: str = "established"
    mulch: bool = False

    @property
    def area_m2(self) -> float:
        """Soil area that supplies the plant, or the whole group."""
        pot = self.location == "pot"
        width = max(0.05, (self.pot_cm if pot else self.spread_cm) / 100)
        each = math.pi / 4 * width**2
        if pot or not 0 < self.spacing_cm / 100 < width:
            return each * self.count
        # Plants in a hedge share soil: a strip as wide as one plant, with
        # rounded ends, holds less than separate circles would.
        strip = (self.count - 1) * self.spacing_cm / 100 * width + each
        return min(each * self.count, strip)

    @property
    def trunk_l(self) -> float | None:
        """Rule of thumb for one deep watering of a tree or group, delivered."""
        if self.category not in TREES or self.trunk_cm <= 0:
            return None
        return TRUNK_L_PER_CM * self.trunk_cm * self.count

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
    def winter_water(self) -> bool:
        """Whether roots need water in a dry winter."""
        return self.category not in NO_WINTER_WATER or (
            self.evergreen and self.category == "herb"
        )

    @property
    def winter_days(self) -> int:
        """Longest dry spell while dormant."""
        tender = self.evergreen or self.stage != "established"
        return WINTER_DAYS_TENDER if tender else WINTER_DAYS

    @property
    def winter_l(self) -> float:
        """Water the roots should get from one winter watering, in litres."""
        amount = WINTER_MM * self.area_m2
        if self.category in TREES and self.location != "pot":
            if self.trunk_l:
                return self.trunk_l * DRIP_EFFICIENCY
            by_width = WINTER_TREE_L_PER_M * self.spread_cm / 100 * self.count
            amount = min(amount, by_width)
        return amount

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
    status: str  # ok, soon, water, urgent, dormant
    hold: str | None  # rain, cold, snow
    deficit_mm: float
    soil_percent: float
    need_l: float  # water the roots are short of
    drip_l: float
    hose_l: float
    next_ts: float | None  # when it will next need water
    et_24h_mm: float
    rain_24h_mm: float
    rain_expected_mm: float
    dormant: bool = False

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


def sun_share(hour: Hour, start: float, end: float) -> float:
    """How much of the hour's daylight falls within [start, end) of the day."""
    if end < start:  # wraps midnight
        return min(1.0, sun_share(hour, start, 1) + sun_share(hour, 0, end))
    up, down = max(0.0, hour.sun_at), min(1.0, hour.sun_at + hour.sun_step)
    if down <= up:
        return 0.0
    return max(0.0, min(down, end) - max(up, start)) / (down - up)


def plant_light(hour: Hour, plant: Plant) -> float:
    """Solar radiation reaching the plant, W/m2."""
    if hour.toa <= 0:
        return 0.0
    share = sun_share(hour, plant.sun_from, plant.sun_to)
    beam = share * SHADE_TRANSMISSION[plant.shade]
    sky = beam + (1 - beam) * SKY_VIEW_IN_SHADE
    return hour.direct * beam + hour.diffuse * sky


def seasons(hours: list[Hour]) -> list[tuple[float, bool]]:
    """(growth activity 0-1, dormant) for each hour, from past weather only."""
    out: list[tuple[float, bool]] = []
    week = weeks = 0.0
    for i, hour in enumerate(hours):
        week += hour.temp
        weeks += hour.temp
        if i >= 168:
            week -= hours[i - 168].temp
        if i >= 504:
            weeks -= hours[i - 504].temp
        week_mean = week / min(i + 1, 168)
        weeks_mean = weeks / min(i + 1, 504)
        dormant = weeks_mean < DORMANT_C or (
            hour.day_hours < SHORT_DAY_H and weeks_mean < DORMANT_SHORT_DAYS_C
        )
        activity = 0.0 if dormant else min(1.0, max(0.0, (week_mean - 4) / 8))
        out.append((activity, dormant))
    return out


def _simulate(
    plant: Plant,
    hours: list[Hour],
    season: list[tuple[float, bool]],
    now: float,
    start_ts: float,
    waterings: list[Watering],
) -> tuple[float, float | None, float, float]:
    """Return (deficit now, next due ts, ET last 24 h, rain last 24 h)."""
    total, ready = plant.total_mm, plant.ready_mm
    demand, area = plant.demand, plant.area_m2
    resting = 0.6 if plant.evergreen else 0.3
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
        active = resting + (1 - resting) * season[i][0]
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


def _winter_dryness(
    plant: Plant,
    hours: list[Hour],
    now: float,
    start_ts: float,
    waterings: list[Watering],
) -> float:
    """Dry spell so far as a share of the longest one allowed (0 to 1.3).

    Goes back in time until rain, snow and watering add up to one winter
    watering. Asking for 60 % of it allows for rounding and light estimates.
    """
    credits = [(start_ts, 1.0)]  # known to be well watered then
    for item in waterings:
        amount = 1.0
        if item.liters is not None:
            amount = item.liters * item.efficiency / (0.6 * plant.winter_l)
        credits.append((item.ts, amount))
    if not plant.covered:
        credits += [
            (h.start, h.rain / WINTER_RAIN_MM)
            for h in hours
            if h.rain and h.start + HOUR <= now
        ]
    total = 0.0
    for ts, amount in sorted(credits, reverse=True):
        total += amount
        if total >= 0.999:
            return min(1.3, max(0.0, now - ts) / 86400 / plant.winter_days)
    return 1.3


def _hold(
    ahead: list[Hour], current: Hour | None, expected: float, enough: float, urgent: bool
) -> str | None:
    """Reason to wait although the plant is dry."""
    if ahead and max(h.temp for h in ahead[:24]) < COLD_C:
        return "cold"
    if current:
        if current.snow_m >= SNOW_COVER_M:
            return "snow"
        if current.soil_c is not None and current.soil_c < FROZEN_SOIL_C:
            return "cold"
    if not urgent and expected >= enough:
        return "rain"
    return None


def assess(
    plant: Plant,
    hours: list[Hour],
    now: float,
    start_ts: float,
    waterings: list[Watering],
    season: list[tuple[float, bool]] | None = None,
) -> Result:
    """Work out how dry a plant is and how much water it wants."""
    season = season if season is not None else seasons(hours)
    deficit, due, et24, rain24 = _simulate(
        plant, hours, season, now, start_ts, waterings
    )
    total, ready = plant.total_mm, plant.ready_mm
    ratio = deficit / ready
    need = deficit * plant.area_m2

    index = next((i for i, h in enumerate(hours) if h.start + HOUR > now), None)
    current = hours[index] if index is not None else None
    dormant = season[index if index is not None else -1][1] if hours else False
    ahead = [h for h in hours if now < h.start + HOUR <= now + 48 * HOUR]
    expected = 0.0
    if not plant.covered:
        expected = sum(h.rain * h.rain_prob / 100 * RAIN_EFFICIENCY for h in ahead)
    enough = 0.5 * deficit

    if dormant and not plant.winter_water:
        ratio, need, due = 0.0, 0.0, None
    elif dormant:
        dry = _winter_dryness(plant, hours, now, start_ts, waterings)
        if dry >= ratio:
            ratio = dry
            due = now + max(0.0, 1 - dry) * plant.winter_days * 86400
            enough = 0.6 * WINTER_RAIN_MM
        # A dormant plant needs its roots kept alive, not a full refill, unless
        # the soil itself has become too dry.
        need = plant.winter_l if deficit < ready else max(need, plant.winter_l)

    urgent = need > 0 and deficit >= ready + 0.5 * (total - ready)
    if dormant and not plant.winter_water:
        status = "dormant"
    elif urgent:
        status = "urgent"
    elif ratio >= 1:
        status = "water"
    elif ratio >= SOON:
        status = "soon"
    else:
        status = "ok"
    hold = None
    if status in ("soon", "water", "urgent"):
        hold = _hold(ahead, current, expected, enough, urgent)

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
        dormant=dormant,
    )


def hue(ratio: float) -> int:
    """Colour hue: 120 is green (just watered), 0 is red (overdue)."""
    return round(max(0.0, 120 - 105 * ratio))
