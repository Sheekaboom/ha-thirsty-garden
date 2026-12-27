"""Shared fixtures."""

import math
import time
from unittest.mock import patch

import pytest


@pytest.fixture(autouse=True)
def _custom(request):
    if "entry" in request.fixturenames:
        request.getfixturevalue("enable_custom_integrations")


@pytest.fixture(autouse=True)
def _frontend(request):
    """The real frontend is not needed to test the integration."""
    from unittest.mock import AsyncMock, Mock

    if "entry" not in request.fixturenames:
        yield
        return
    hass = request.getfixturevalue("hass")
    hass.config.components.update({"frontend", "http"})
    hass.http = Mock(async_register_static_paths=AsyncMock())
    with patch("custom_components.thirsty_garden.add_extra_js_url"):
        yield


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


@pytest.fixture
def payload():
    return make_payload
