"""Constants for Thirsty Garden."""

from __future__ import annotations

from datetime import timedelta

DOMAIN = "thirsty_garden"
VERSION = "0.2.0"
SUBENTRY_PLANT = "plant"
UPDATE_INTERVAL = timedelta(minutes=30)

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
INATURALIST_URL = "https://api.inaturalist.org/v1"
PERENUAL_URL = "https://perenual.com/api/v2"

PAST_DAYS = 92
FORECAST_DAYS = 8

# Hub settings
CONF_TEMP = "temperature_sensor"
CONF_HUMIDITY = "humidity_sensor"
CONF_WIND = "wind_sensor"
CONF_RAIN = "rain_sensor"
CONF_UV = "uv_sensor"
CONF_SOLAR = "solar_sensor"
CONF_HOSE_LPM = "hose_lpm"
CONF_HOSE_FLOW = "hose_flow"  # form field, in the user's unit
CONF_PERENUAL_KEY = "perenual_key"
SENSOR_KEYS = (CONF_TEMP, CONF_HUMIDITY, CONF_WIND, CONF_RAIN, CONF_UV, CONF_SOLAR)

DEFAULT_HOSE_LPM = 18.9  # 5 US gallons per minute

LITERS_PER_GALLON = 3.785411784
CM_PER_INCH = 2.54
