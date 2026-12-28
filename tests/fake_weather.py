"""Made-up Open-Meteo data."""

import math
import time


def make_payload(now=None, temp=26.0, rain=None, past=92, ahead=8):
    """Open-Meteo style payload: sunny summer days, UTC solar time."""
    now = now or time.time()
    midnight = int(now // 86400 * 86400)
    out = {k: [] for k in (
        "time", "temperature_2m", "relative_humidity_2m", "wind_speed_10m",
        "direct_radiation", "diffuse_radiation", "terrestrial_radiation",
        "precipitation", "precipitation_probability", "uv_index")}
    for i in range(-past * 24, ahead * 24):
        stamp = midnight + i * 3600
        clock = ((stamp - 3600) // 3600) % 24 + 0.5
        sun = max(0.0, math.sin(math.pi * (clock - 5) / 14)) if 5 < clock < 19 else 0.0
        out["time"].append(stamp)
        out["temperature_2m"].append(temp + 7 * math.sin(math.pi * (clock - 9) / 12))
        out["relative_humidity_2m"].append(40)
        out["wind_speed_10m"].append(2.5)
        out["direct_radiation"].append(700 * sun)
        out["diffuse_radiation"].append(110 * sun)
        out["terrestrial_radiation"].append(1150 * sun)
        out["precipitation"].append((rain or {}).get(round((stamp - now) / 3600), 0.0))
        out["precipitation_probability"].append(100)
        out["uv_index"].append(9 * sun)
    return {"hourly": out}
