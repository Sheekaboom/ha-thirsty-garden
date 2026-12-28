"""Hourly weather: Open-Meteo, overridden by the user's own sensors."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta
import logging
from typing import Any

from aiohttp import ClientSession, ClientTimeout

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .const import (
    BACKYARD_DOMAIN,
    BACKYARD_UNIQUE_IDS,
    CONF_BACKYARD,
    CONF_HUMIDITY,
    CONF_RAIN,
    CONF_SOLAR,
    CONF_TEMP,
    CONF_UV,
    CONF_WIND,
    FORECAST_DAYS,
    OPEN_METEO_URL,
    PAST_DAYS,
    SENSOR_KEYS,
)
from .model import HOUR, Hour, reference_et
from .season import sun_day

_LOGGER = logging.getLogger(__name__)

VARIABLES = (
    "temperature_2m",
    "relative_humidity_2m",
    "wind_speed_10m",
    "direct_radiation",
    "diffuse_radiation",
    "terrestrial_radiation",
    "precipitation",
    "precipitation_probability",
    "uv_index",
)
# Nice to have: left out of the result if Open-Meteo has no value.
OPTIONAL = ("snow_depth", "soil_temperature_6cm")
SNOW_C = 1.5
UNITS = {
    CONF_TEMP: {"temperature": "°C"},
    CONF_WIND: {"speed": "m/s"},
    CONF_RAIN: {"distance": "mm", "speed": "mm/h"},
}


async def fetch_open_meteo(
    session: ClientSession, latitude: float, longitude: float
) -> list[Hour]:
    """Get the past three months and the coming week, hour by hour."""
    params = {
        # Two decimals is about 1 km: finer than the forecast grid needs,
        # and it keeps the exact home address out of the request.
        "latitude": f"{latitude:.2f}",
        "longitude": f"{longitude:.2f}",
        "hourly": ",".join(VARIABLES + OPTIONAL),
        "past_days": str(PAST_DAYS),
        "forecast_days": str(FORECAST_DAYS),
        "timeformat": "unixtime",
        "timezone": "GMT",
        "wind_speed_unit": "ms",
    }
    async with session.get(
        OPEN_METEO_URL, params=params, timeout=ClientTimeout(total=30)
    ) as response:
        response.raise_for_status()
        payload = await response.json()
    return parse_open_meteo(payload, latitude, longitude)


def parse_open_meteo(
    payload: dict[str, Any], latitude: float, longitude: float
) -> list[Hour]:
    """Turn the API payload into hours, skipping any with missing basics."""
    data = payload["hourly"]
    columns = [data[name] for name in VARIABLES]
    nothing = [None] * len(data["time"])
    columns += [data.get(name) or nothing for name in OPTIONAL]
    hours: list[Hour] = []
    for stamp, *values in zip(data["time"], *columns, strict=True):
        temp, rh, wind, direct, diffuse, toa, rain, prob, uv, snow, soil = values
        if None in (temp, rh, wind, direct, diffuse, toa):
            continue
        # Radiation and rain are for the hour *ending* at the timestamp.
        start = int(stamp) - HOUR
        noon, day_hours = sun_day(start, latitude, longitude)
        step = 1 / max(day_hours, 0.01)
        hours.append(
            Hour(
                start=start,
                temp=temp,
                rh=rh,
                wind=wind,
                direct=direct,
                diffuse=diffuse,
                toa=toa,
                rain=rain or 0.0,
                rain_prob=100.0 if prob is None else prob,
                uv=uv or 0.0,
                sun_at=0.5 + (start - noon) / HOUR * step,
                sun_step=step,
                day_hours=day_hours,
                snow_m=snow or 0.0,
                soil_c=soil,
            )
        )
    if not hours:
        raise ValueError("Open-Meteo returned no usable hours")
    return hours


def find_backyard_weather(hass: HomeAssistant) -> dict[str, str]:
    """Entities of the Backyard Weather integration, if it is set up."""
    if not hass.config_entries.async_entries(
        BACKYARD_DOMAIN, include_ignore=False, include_disabled=False
    ):
        return {}
    registry = er.async_get(hass)
    found = {}
    for key, unique_id in BACKYARD_UNIQUE_IDS.items():
        entity_id = registry.async_get_entity_id("sensor", BACKYARD_DOMAIN, unique_id)
        entity = registry.async_get(entity_id) if entity_id else None
        if entity and not entity.disabled_by:
            found[key] = entity.entity_id
    return found


def choose_sensors(hass: HomeAssistant, conf: Mapping[str, Any]) -> dict[str, str]:
    """Which sensor to use for each reading.

    A sensor picked by hand wins, then Backyard Weather unless that reading was
    unticked. Readings missing from the result come from Open-Meteo.
    """
    allowed = conf.get(CONF_BACKYARD, SENSOR_KEYS)
    chosen = {k: v for k, v in find_backyard_weather(hass).items() if k in allowed}
    chosen.update({k: conf[k] for k in SENSOR_KEYS if conf.get(k)})
    return chosen


def rain_statistic_type(attributes: Mapping[str, Any]) -> str | None:
    """How to read a rain sensor: running total, rate, or not usable."""
    if attributes.get("state_class") in ("total", "total_increasing"):
        return "change"
    unit = attributes.get("unit_of_measurement") or ""
    if attributes.get("state_class") == "measurement" and unit.endswith("/h"):
        return "mean"
    return None


async def fetch_local(
    hass: HomeAssistant, conf: Mapping[str, Any], start: datetime
) -> dict[str, dict[int, float]]:
    """Read hourly long-term statistics for each configured sensor."""
    if "recorder" not in hass.config.components:
        return {}
    # pylint: disable-next=import-outside-toplevel
    from homeassistant.components.recorder import get_instance
    from homeassistant.components.recorder.statistics import statistics_during_period

    out: dict[str, dict[int, float]] = {}
    for key in SENSOR_KEYS:
        if not (entity_id := conf.get(key)):
            continue
        kind = "mean"
        if key == CONF_RAIN:
            state = hass.states.get(entity_id)
            kind = (rain_statistic_type(state.attributes) if state else None) or "change"
        rows = await get_instance(hass).async_add_executor_job(
            statistics_during_period,
            hass,
            start,
            None,
            {entity_id},
            "hour",
            UNITS.get(key),
            {kind},
        )
        out[key] = {
            int(row["start"]): float(row[kind])
            for row in rows.get(entity_id, [])
            if row.get(kind) is not None
        }
        if not out[key]:
            _LOGGER.debug("No hourly statistics yet for %s", entity_id)
    return out


def merge(hours: list[Hour], local: Mapping[str, Mapping[int, float]]) -> None:
    """Overwrite modelled weather with local readings where they exist."""
    temp = local.get(CONF_TEMP, {})
    humidity = local.get(CONF_HUMIDITY, {})
    wind = local.get(CONF_WIND, {})
    rain = local.get(CONF_RAIN, {})
    uv = local.get(CONF_UV, {})
    solar = local.get(CONF_SOLAR, {})
    for hour in hours:
        at = hour.start
        if at in temp:
            hour.temp = temp[at]
        if at in humidity:
            hour.rh = min(100.0, max(0.0, humidity[at]))
        if at in wind:
            hour.wind = max(0.0, wind[at])
        if at in rain:
            measured = max(0.0, rain[at])
            # Rain gauges miss most snow, so near freezing keep the larger value.
            hour.rain = max(measured, hour.rain) if hour.temp < SNOW_C else measured
            hour.rain_prob = 100.0
        scale = None
        total = hour.direct + hour.diffuse
        if at in solar and total > 20:
            scale = max(0.0, solar[at]) / total
        elif at in uv and hour.uv >= 1:
            # A UV reading above or below the model means a clearer or
            # cloudier hour than modelled, so scale sunlight to match.
            scale = max(0.0, uv[at]) / hour.uv
        if at in uv:
            hour.uv = max(0.0, uv[at])
        if scale is not None:
            scale = min(1.6, max(0.15, scale))
            hour.direct *= scale
            hour.diffuse *= scale


def summary(
    hours: list[Hour], now: float, season: list[tuple[float, bool]]
) -> dict[str, Any]:
    """The measurements that matter most, for the page and for automations."""

    def between(start: float, end: float) -> list[Hour]:
        return [h for h in hours if start <= h.start and h.start + HOUR <= end]

    recent = between(now - 24 * HOUR, now)
    if not recent:
        return {}
    # Two extra days settle the cloudiness that nights are estimated from.
    evaporation, clear = 0.0, 0.7
    for h in between(now - 72 * HOUR, now):
        et, clear = reference_et(
            h.temp, h.rh, h.wind, h.direct + h.diffuse, h.direct + h.diffuse, h.toa, clear
        )
        if h.start >= recent[0].start:
            evaporation += et
    last = recent[-1]
    three_weeks = between(now - 504 * HOUR, now)
    ahead = [h for h in hours if now < h.start + HOUR <= now + 48 * HOUR]
    return {
        "high_c": round(max(h.temp for h in recent), 1),
        "low_c": round(min(h.temp for h in recent), 1),
        "humidity": round(sum(h.rh for h in recent) / len(recent)),
        "wind_ms": round(sum(h.wind for h in recent) / len(recent), 1),
        "uv_max": round(max(h.uv for h in recent), 1),
        "evaporation_mm": round(evaporation, 1),
        "rain_mm": round(sum(h.rain for h in recent), 1),
        "rain_7d_mm": round(sum(h.rain for h in between(now - 168 * HOUR, now)), 1),
        "rain_next_48h_mm": round(sum(h.rain * h.rain_prob / 100 for h in ahead), 1),
        "soil_c": None if last.soil_c is None else round(last.soil_c, 1),
        "snow_cm": round(last.snow_m * 100, 1),
        "day_hours": round(last.day_hours, 1),
        "mean_3_weeks_c": round(sum(h.temp for h in three_weeks) / len(three_weeks), 1),
        "dormant": season[hours.index(last)][1],
    }


def window_start(now: datetime) -> datetime:
    """Earliest hour worth reading from the recorder."""
    return now - timedelta(days=PAST_DAYS)
