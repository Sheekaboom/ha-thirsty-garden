"""Made-up Open-Meteo data."""

import math
import time


def make_payload(now=None, temp=26.0, rain=None, past=92, ahead=8, lat=0.0, lon=0.0, snow=0.0, soil=None):
    """Clear days with the sun where it really is. `rain` maps hours from now to mm."""
    now = now or time.time()
    midnight = int(now // 86400 * 86400)
    out = {k: [] for k in (
        "time", "temperature_2m", "relative_humidity_2m", "wind_speed_10m",
        "direct_radiation", "diffuse_radiation", "terrestrial_radiation",
        "precipitation", "precipitation_probability", "uv_index",
        "snow_depth", "soil_temperature_6cm")}
    for i in range(-past * 24, ahead * 24):
        stamp = midnight + i * 3600
        middle = stamp - 1800  # values cover the hour that ends at the stamp
        day = time.gmtime(middle).tm_yday
        tilt = math.radians(23.44) * math.sin(2 * math.pi * (284 + day) / 365)
        clock = (middle / 3600 + lon / 15) % 24
        north = math.radians(lat)
        sun = max(0.0, math.sin(north) * math.sin(tilt)
                  + math.cos(north) * math.cos(tilt) * math.cos(math.pi * (clock - 12) / 12))
        out["time"].append(stamp)
        out["temperature_2m"].append(temp + 7 * math.sin(math.pi * (clock - 9) / 12))
        out["relative_humidity_2m"].append(40)
        out["wind_speed_10m"].append(2.5)
        out["direct_radiation"].append(850 * sun)
        out["diffuse_radiation"].append(110 * sun)
        out["terrestrial_radiation"].append(1361 * sun)
        out["precipitation"].append((rain or {}).get(round((stamp - now) / 3600), 0.0))
        out["precipitation_probability"].append(100)
        out["uv_index"].append(11 * sun)
        out["snow_depth"].append(snow)
        out["soil_temperature_6cm"].append(temp if soil is None else soil)
    return {"hourly": out}
