"""Daylight through the year. Pure Python, no Home Assistant imports."""

from __future__ import annotations

from datetime import UTC, datetime
from functools import lru_cache
import math

DAY = 86400


@lru_cache(maxsize=1024)
def _solar_day(day: int, latitude: float, longitude: float) -> tuple[float, float]:
    """(solar noon as a UTC timestamp, hours of daylight) for a local solar day."""
    number = datetime.fromtimestamp(day * DAY, UTC).timetuple().tm_yday
    tilt = math.radians(23.44) * math.sin(2 * math.pi * (284 + number) / 365)
    angle = 2 * math.pi * (number - 81) / 365
    clock_error = 9.87 * math.sin(2 * angle) - 7.53 * math.cos(angle) - 1.5 * math.sin(angle)
    noon = day * DAY + DAY / 2 - longitude * 240 - clock_error * 60
    lat = math.radians(max(-89.9, min(89.9, latitude)))
    # The sun counts as up from 0.83 degrees below the horizon.
    cosine = (math.sin(math.radians(-0.833)) - math.sin(lat) * math.sin(tilt)) / (
        math.cos(lat) * math.cos(tilt)
    )
    return noon, 24 / math.pi * math.acos(max(-1.0, min(1.0, cosine)))


def sun_day(ts: float, latitude: float, longitude: float) -> tuple[float, float]:
    """(solar noon, hours of daylight) for the day that `ts` falls in."""
    return _solar_day(int((ts + longitude * 240) // DAY), latitude, longitude)


def summer_solstice(year: int, latitude: float, longitude: float) -> tuple[float, float]:
    """(solar noon, hours of daylight) on the longest day of the year."""
    month = 6 if latitude >= 0 else 12
    return sun_day(
        datetime(year, month, 21, 12, tzinfo=UTC).timestamp() - longitude * 240,
        latitude,
        longitude,
    )
