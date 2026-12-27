"""Thirsty Garden: which plants need water, and how much."""

from __future__ import annotations

from datetime import datetime, timedelta
from math import isfinite
from pathlib import Path

import voluptuous as vol

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.const import ATTR_DEVICE_ID, Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.helpers.storage import Store
from homeassistant.helpers.typing import ConfigType
from homeassistant.util import dt as dt_util

from .const import DOMAIN, LITERS_PER_GALLON, VERSION
from .coordinator import GardenConfigEntry, GardenCoordinator
from .model import DRIP_EFFICIENCY, HOSE_EFFICIENCY

PLATFORMS = [Platform.BINARY_SENSOR, Platform.BUTTON, Platform.SENSOR]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


def _finite(value: float) -> float:
    if not isfinite(value):
        raise vol.Invalid("must be a normal number")
    return value


CARD_URL = f"/{DOMAIN}/thirsty-garden-card.js"
# The upper bound also rejects "inf", and the explicit check rejects "nan".
POSITIVE = vol.All(vol.Coerce(float), vol.Range(min=0.001, max=100000), _finite)
DEVICES = vol.All(cv.ensure_list, [cv.string])
LOG_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_DEVICE_ID): DEVICES,
        vol.Exclusive("gallons", "amount"): POSITIVE,
        vol.Exclusive("liters", "amount"): POSITIVE,
        vol.Exclusive("hose_minutes", "amount"): POSITIVE,
        vol.Exclusive("drip_minutes", "amount"): POSITIVE,
        vol.Optional("watered_at"): cv.datetime,
    }
)
UNDO_SCHEMA = vol.Schema({vol.Required(ATTR_DEVICE_ID): DEVICES})


def _future(when: datetime) -> bool:
    return when > dt_util.utcnow() + timedelta(minutes=5)


def _resolve(hass: HomeAssistant, call: ServiceCall) -> list[tuple[GardenCoordinator, str]]:
    """Turn device ids into plants."""
    registry = dr.async_get(hass)
    found = []
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    for device_id in call.data[ATTR_DEVICE_ID]:
        device = registry.async_get(device_id)
        ids = {i[1] for i in device.identifiers if i[0] == DOMAIN} if device else set()
        for entry in entries:
            for plant_id in entry.runtime_data.subentries:
                if plant_id in ids:
                    found.append((entry.runtime_data, plant_id))
                    break
            else:
                continue
            break
        else:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="not_a_plant"
            )
    return found


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the dashboard card and the actions."""
    await hass.http.async_register_static_paths(
        [
            StaticPathConfig(
                CARD_URL,
                str(Path(__file__).parent / "www" / "thirsty-garden-card.js"),
                False,
            )
        ]
    )
    add_extra_js_url(hass, f"{CARD_URL}?v={VERSION}")

    async def log_watering(call: ServiceCall) -> None:
        when = call.data.get("watered_at")
        if when is not None:
            when = dt_util.as_utc(when)  # naive times are local
            if _future(when):
                raise ServiceValidationError(
                    translation_domain=DOMAIN, translation_key="future"
                )
        for coordinator, plant_id in _resolve(hass, call):
            liters, efficiency = None, DRIP_EFFICIENCY
            if "gallons" in call.data:
                liters = call.data["gallons"] * LITERS_PER_GALLON
            elif "liters" in call.data:
                liters = call.data["liters"]
            elif "hose_minutes" in call.data:
                liters = call.data["hose_minutes"] * coordinator.hose_lpm
                efficiency = HOSE_EFFICIENCY
            elif "drip_minutes" in call.data:
                data = coordinator.subentries[plant_id].data
                flow = data["emitters"] * data["emitter_lph"]
                if not flow:
                    raise ServiceValidationError(
                        translation_domain=DOMAIN, translation_key="no_emitters"
                    )
                liters = call.data["drip_minutes"] / 60 * flow
            await coordinator.async_log(plant_id, liters, efficiency, when)

    async def undo_watering(call: ServiceCall) -> None:
        for coordinator, plant_id in _resolve(hass, call):
            await coordinator.async_undo(plant_id)

    hass.services.async_register(DOMAIN, "log_watering", log_watering, LOG_SCHEMA)
    hass.services.async_register(DOMAIN, "undo_watering", undo_watering, UNDO_SCHEMA)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: GardenConfigEntry) -> bool:
    """Start the coordinator."""
    coordinator = GardenCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    # Fires for changed options and for plants added, edited or removed.
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def _async_reload(hass: HomeAssistant, entry: GardenConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: GardenConfigEntry) -> bool:
    """Stop."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: GardenConfigEntry) -> None:
    """Delete the watering log."""
    await Store(hass, 1, f"{DOMAIN}.{entry.entry_id}").async_remove()
