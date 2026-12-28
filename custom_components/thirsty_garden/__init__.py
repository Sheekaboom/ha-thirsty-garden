"""Thirsty Garden: which plants need water, and how much."""

from __future__ import annotations

from datetime import datetime, timedelta
import logging
from math import isfinite
from pathlib import Path

import voluptuous as vol

from homeassistant.components.frontend import add_extra_js_url, async_remove_panel
from homeassistant.components.http import StaticPathConfig
from homeassistant.components.panel_custom import async_register_panel
from homeassistant.const import ATTR_DEVICE_ID, Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.helpers.storage import Store
from homeassistant.helpers.typing import ConfigType
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .const import (
    CONF_SIDEBAR,
    DOMAIN,
    LITERS_PER_GALLON,
    PANEL_ELEMENT,
    PANEL_PATH,
    VERSION,
)
from .coordinator import (
    GardenConfigEntry,
    GardenCoordinator,
    drip_flow,
    plant_settings,
)
from .model import DRIP_EFFICIENCY, HOSE_EFFICIENCY

FILES = Path(__file__).parent / "www"
PLATFORMS = [Platform.BINARY_SENSOR, Platform.BUTTON, Platform.SENSOR]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


def _finite(value: float) -> float:
    if not isfinite(value):
        raise vol.Invalid("must be a normal number")
    return value


PAGE_ADDED: HassKey[bool] = HassKey(f"{DOMAIN}_page_added")
_LOGGER = logging.getLogger(__name__)

CARD_URL = f"/{DOMAIN}/thirsty-garden-card.js"
PANEL_URL = f"/{DOMAIN}/thirsty-garden-panel.js"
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
            StaticPathConfig(url, str(FILES / url.rsplit("/", 1)[1]), False)
            for url in (CARD_URL, PANEL_URL)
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
                flow = drip_flow(plant_settings(coordinator.subentries[plant_id]))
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
    await _async_add_page(hass, entry)
    # Fires for changed options and for plants added, edited or removed.
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def _async_add_page(hass: HomeAssistant, entry: GardenConfigEntry) -> None:
    """Put the Gardening page in the sidebar."""
    # The page stays while the integration reloads, which happens whenever a plant
    # is added or edited. Taking it away would throw anyone viewing it out.
    if not entry.options.get(CONF_SIDEBAR, True):
        _remove_page(hass)
        return
    if hass.data.get(PAGE_ADDED):
        return
    try:
        await async_register_panel(
            hass,
            frontend_url_path=PANEL_PATH,
            webcomponent_name=PANEL_ELEMENT,
            sidebar_title="Gardening",
            sidebar_icon="mdi:sprout",
            module_url=f"{PANEL_URL}?v={VERSION}",
        )
    except ValueError:
        # Someone already has a page at this address. Leave theirs alone.
        _LOGGER.warning(
            "Another page already uses /%s, so the Gardening page was not added."
            " The dashboard card still works",
            PANEL_PATH,
        )
        return
    hass.data[PAGE_ADDED] = True


def _remove_page(hass: HomeAssistant) -> None:
    """Take the page away, if it is ours."""
    if hass.data.pop(PAGE_ADDED, False):
        async_remove_panel(hass, PANEL_PATH, warn_if_unknown=False)


async def _async_reload(hass: HomeAssistant, entry: GardenConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: GardenConfigEntry) -> bool:
    """Stop."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded and entry.disabled_by:
        _remove_page(hass)
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: GardenConfigEntry) -> None:
    """Delete the watering log and the page."""
    _remove_page(hass)
    await Store(hass, 1, f"{DOMAIN}.{entry.entry_id}").async_remove()
