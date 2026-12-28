"""Set-up screens: the garden itself, and adding or editing plants."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from typing import Any, override

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    OptionsFlow,
    SubentryFlowResult,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import selector as sel
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM

from .const import (
    BACKYARD_UNIQUE_IDS,
    CONF_BACKYARD,
    CONF_SIDEBAR,
    CM_PER_INCH,
    CONF_HOSE_FLOW,
    CONF_HOSE_LPM,
    CONF_PERENUAL_KEY,
    CONF_RAIN,
    CONF_TEMP,
    CONF_HUMIDITY,
    CONF_SOLAR,
    CONF_UV,
    CONF_WIND,
    DEFAULT_HOSE_LPM,
    DOMAIN,
    LITERS_PER_GALLON,
    SENSOR_KEYS,
    SUBENTRY_PLANT,
)
from .coordinator import PLANT_DEFAULTS, longest_day
from .model import SHADE_TRANSMISSION, STAGE_ROOTS, TREES, WATER_NEED_KC
from .plants import (
    PlantDatabase,
    build_profile,
    clean_profile,
    inaturalist_details,
    perenual_details,
    search_inaturalist,
    search_perenual,
)
from .weather import find_backyard_weather, rain_statistic_type

DEVICE_CLASSES = {
    CONF_TEMP: ["temperature"],
    CONF_HUMIDITY: ["humidity"],
    CONF_WIND: ["wind_speed"],
    CONF_RAIN: ["precipitation", "precipitation_intensity"],
    CONF_UV: None,  # UV index has no device class
    CONF_SOLAR: ["irradiance"],
}


def _is_us(hass: HomeAssistant) -> bool:
    return hass.config.units is US_CUSTOMARY_SYSTEM


def _number(minimum: float, maximum: float, step: float, unit: str | None):
    config: dict[str, Any] = {
        "min": minimum, "max": maximum, "step": step, "mode": "box",
    }
    if unit:
        config["unit_of_measurement"] = unit
    return sel.NumberSelector(config)


def _choice(options: list[str], key: str) -> sel.SelectSelector:
    return sel.SelectSelector(
        {"options": options, "translation_key": key, "mode": "dropdown"}
    )


def _garden_schema(hass: HomeAssistant, current: dict[str, Any]) -> vol.Schema:
    """Sensors, hose flow and API key."""
    us = _is_us(hass)
    fields: dict[Any, Any] = {
        vol.Required(
            CONF_SIDEBAR, default=current.get(CONF_SIDEBAR, True)
        ): sel.BooleanSelector()
    }
    if find_backyard_weather(hass):
        fields[
            vol.Optional(
                CONF_BACKYARD, default=current.get(CONF_BACKYARD, list(SENSOR_KEYS))
            )
        ] = sel.SelectSelector(
            {
                "options": list(BACKYARD_UNIQUE_IDS),
                "multiple": True,
                "mode": "list",
                "translation_key": CONF_BACKYARD,
            }
        )
    for key in SENSOR_KEYS:
        config: dict[str, Any] = {"domain": "sensor"}
        if classes := DEVICE_CLASSES[key]:
            config["device_class"] = classes
        fields[
            vol.Optional(key, description={"suggested_value": current.get(key)})
        ] = sel.EntitySelector(config)
    flow = current.get(CONF_HOSE_LPM, DEFAULT_HOSE_LPM)
    fields[
        vol.Required(
            CONF_HOSE_FLOW, default=round(flow / LITERS_PER_GALLON if us else flow, 1)
        )
    ] = _number(0.2, 100, 0.1, "gal/min" if us else "L/min")
    fields[
        vol.Optional(
            CONF_PERENUAL_KEY,
            description={"suggested_value": current.get(CONF_PERENUAL_KEY)},
        )
    ] = sel.TextSelector({"type": "password"})
    return vol.Schema(fields)


def _garden_options(
    hass: HomeAssistant, user_input: dict[str, Any], current: Mapping[str, Any]
) -> tuple[dict[str, Any], dict[str, str]]:
    """Validate and convert to stored units."""
    errors: dict[str, str] = {}
    options = {k: v for k, v in user_input.items() if v and k != CONF_HOSE_FLOW}
    options[CONF_SIDEBAR] = user_input[CONF_SIDEBAR]
    # Unticking everything is a choice, unlike the field not being shown.
    for source in (user_input, current):
        if CONF_BACKYARD in source:
            options[CONF_BACKYARD] = source[CONF_BACKYARD]
            break
    flow = user_input[CONF_HOSE_FLOW]
    options[CONF_HOSE_LPM] = flow * LITERS_PER_GALLON if _is_us(hass) else flow
    for key in SENSOR_KEYS:
        if not (entity_id := options.get(key)):
            continue
        state = hass.states.get(entity_id)
        if state is None or not state.attributes.get("state_class"):
            errors[key] = "no_history"
    if (rain := options.get(CONF_RAIN)) and CONF_RAIN not in errors:
        state = hass.states.get(rain)
        if state is None or rain_statistic_type(state.attributes) is None:
            errors[CONF_RAIN] = "rain_sensor_unsupported"
    return options, errors


class GardenConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up the garden."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Only screen."""
        errors: dict[str, str] = {}
        if user_input is not None:
            options, errors = _garden_options(self.hass, user_input, {})
            if not errors:
                return self.async_create_entry(title="Garden", data={}, options=options)
        schema = _garden_schema(self.hass, {})
        if user_input:
            schema = self.add_suggested_values_to_schema(schema, user_input)
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    @staticmethod
    @callback
    @override
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Settings screen."""
        return GardenOptionsFlow()

    @classmethod
    @callback
    @override
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        """Plants."""
        return {SUBENTRY_PLANT: PlantFlow}


class GardenOptionsFlow(OptionsFlow):
    """Change garden settings."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Only screen."""
        errors: dict[str, str] = {}
        if user_input is not None:
            options, errors = _garden_options(
                self.hass, user_input, self.config_entry.options
            )
            if not errors:
                return self.async_create_entry(data=options)
        schema = _garden_schema(self.hass, dict(self.config_entry.options))
        if user_input:
            schema = self.add_suggested_values_to_schema(schema, user_input)
        return self.async_show_form(step_id="init", data_schema=schema, errors=errors)


class PlantFlow(ConfigSubentryFlow):
    """Add a plant: search, pick the match, describe where it grows."""

    def __init__(self) -> None:
        """Set up."""
        self._db: PlantDatabase | None = None
        self._matches: dict[str, dict[str, Any]] = {}
        self._species: dict[str, Any] = {}

    async def _database(self) -> PlantDatabase:
        if self._db is None:
            self._db = await self.hass.async_add_executor_job(
                PlantDatabase.load, self.hass.config.config_dir
            )
        return self._db

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Search by name."""
        if user_input is not None:
            await self._search(user_input["query"].strip())
            return await self.async_step_pick()
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({vol.Required("query"): sel.TextSelector()}),
        )

    async def _search(self, query: str) -> None:
        """Look in the local list and online at the same time."""
        db = await self._database()
        session = async_get_clientsession(self.hass)
        key = self._get_entry().options.get(CONF_PERENUAL_KEY)
        jobs = [search_inaturalist(session, query)]
        if key:
            jobs.append(search_perenual(session, key, query))
        inat, *rest = await asyncio.gather(*jobs)

        self._matches = {}
        seen = set()
        for i, plant in enumerate(db.search(query)):
            self._matches[f"local:{i}"] = {**plant, "source": "Built-in list"}
            seen.add(plant["scientific"].lower())
        online = [("Perenual", p) for p in (rest[0] if rest else [])]
        online += [("iNaturalist", p) for p in inat]
        for source, plant in online:
            if plant["scientific"].lower() in seen:
                continue
            seen.add(plant["scientific"].lower())
            self._matches[f"{source.lower()}:{plant['id']}"] = {**plant, "source": source}
        for i, plant in enumerate(db.generic):
            self._matches[f"generic:{i}"] = {**plant, "source": "Built-in list"}

    async def async_step_pick(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Choose the right match."""
        if user_input is not None:
            choice = user_input["match"]
            self._species = await self._resolve(choice, self._matches[choice])
            return await self.async_step_details()
        options = []
        for value, plant in self._matches.items():
            label = plant["name"]
            if plant["scientific"]:
                label += f" ({plant['scientific']})"
            if not value.startswith("generic"):
                label += f" - {plant['source']}"
            options.append({"value": value, "label": label})
        return self.async_show_form(
            step_id="pick",
            data_schema=vol.Schema(
                {
                    vol.Required("match", default=options[0]["value"]): (
                        sel.SelectSelector({"options": options, "mode": "list"})
                    )
                }
            ),
        )

    async def _resolve(self, choice: str, plant: dict[str, Any]) -> dict[str, Any]:
        """Turn a match into the figures stored with the plant."""
        kind, _, number = choice.partition(":")
        session = async_get_clientsession(self.hass)
        if kind == "inaturalist":
            details = await inaturalist_details(session, int(number))
        elif kind == "perenual":
            key = self._get_entry().options[CONF_PERENUAL_KEY]
            details = await perenual_details(session, key, int(number))
        else:
            return clean_profile(plant)
        return build_profile(
            await self._database(),
            plant["name"],
            plant["scientific"],
            plant["source"],
            details,
        )

    def _details_schema(
        self, data: dict[str, Any], title: str, species: dict[str, Any], new: bool
    ) -> vol.Schema:
        us = _is_us(self.hass)
        length = "in" if us else "cm"
        scale = CM_PER_INCH if us else 1
        drip = "gal/h" if us else "L/h"
        drip_scale = LITERS_PER_GALLON if us else 1
        trunk = {}
        if species.get("category") in TREES:
            trunk[vol.Required("trunk", default=round(data["trunk_cm"] / scale, 1))] = (
                _number(0, 200, 0.1, length)
            )
        fields: dict[Any, Any] = {
            vol.Required("name", default=title): sel.TextSelector(),
            vol.Required("count", default=data["count"]): _number(1, 500, 1, None),
            vol.Required("sun_start", default=data["sun_start"]): sel.TimeSelector(),
            vol.Required("sun_end", default=data["sun_end"]): sel.TimeSelector(),
            vol.Required("shade", default=data["shade"]): _choice(
                list(SHADE_TRANSMISSION), "shade"
            ),
            vol.Required("location", default=data["location"]): _choice(
                ["ground", "raised", "pot"], "location"
            ),
            vol.Required(
                "spread", default=round(data["spread_cm"] / scale)
            ): _number(1, 2000, 1, length),
            vol.Required(
                "spacing", default=round(data["spacing_cm"] / scale)
            ): _number(0, 2000, 1, length),
            **trunk,
            vol.Required("pot", default=round(data["pot_cm"] / scale)): _number(
                1, 300, 1, length
            ),
            vol.Required("soil", default=data["soil"]): _choice(
                ["sand", "loam", "clay"], "soil"
            ),
            vol.Required("stage", default=data["stage"]): _choice(
                list(STAGE_ROOTS), "stage"
            ),
            vol.Required("water_need", default=data["water_need"]): _choice(
                ["auto", *WATER_NEED_KC], "water_need"
            ),
            vol.Required("mulch", default=data["mulch"]): sel.BooleanSelector(),
            vol.Required("covered", default=data["covered"]): sel.BooleanSelector(),
            vol.Required("emitters", default=data["emitters"]): _number(0, 100, 1, None),
            vol.Required(
                "emitter_flow", default=round(data["emitter_lph"] / drip_scale, 2)
            ): _number(0.1, 200, 0.1, drip),
        }
        if new:
            fields[vol.Required("days_since_water", default=1)] = _number(
                0, 60, 1, "days"
            )
        return vol.Schema(fields)

    def _to_data(self, user_input: dict[str, Any]) -> dict[str, Any]:
        us = _is_us(self.hass)
        length = CM_PER_INCH if us else 1
        drip = LITERS_PER_GALLON if us else 1
        same = (
            "sun_start", "sun_end", "shade", "location", "soil", "stage",
            "water_need", "mulch", "covered",
        )
        return {
            **{key: user_input[key] for key in same},
            "spread_cm": user_input["spread"] * length,
            "pot_cm": user_input["pot"] * length,
            "count": int(user_input["count"]),
            "spacing_cm": user_input["spacing"] * length,
            "trunk_cm": user_input.get("trunk", 0) * length,
            "emitters": int(user_input["emitters"]),
            "emitter_lph": user_input["emitter_flow"] * drip,
        }

    def _placeholders(self, species: dict[str, Any]) -> dict[str, str]:
        day = longest_day(self.hass)

        def clock(hours: float) -> str:
            minutes = round(hours * 60) % 1440
            hour, minute = divmod(minutes, 60)
            if not _is_us(self.hass):
                return f"{hour:02}:{minute:02}"
            return f"{(hour - 1) % 12 + 1}:{minute:02} {'AM' if hour < 12 else 'PM'}"

        return {
            "max_hours": f"{day.hours:.1f}",
            "solstice": f"{day.date:%B} {day.date.day}",
            "sunrise": clock(day.sunrise),
            "sunset": clock(day.sunset),
            "plant": species["name"],
            "scientific": species.get("scientific") or "generic entry",
            "need": f"{round(species['kc'] * 100)}%",
            "sun": {"full": "full sun", "part": "part shade", "shade": "shade"}[
                species["sun"]
            ],
            "basis": species.get("basis", "estimate"),
        }

    async def async_step_details(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Sun, soil and size for a new plant."""
        species = self._species
        errors: dict[str, str] = {}
        if user_input is not None:
            if user_input["sun_start"] == user_input["sun_end"]:
                errors["sun_end"] = "empty_sun_window"
            else:
                days = user_input["days_since_water"]
                data = self._to_data(user_input)
                data["species"] = species
                data["baseline_ts"] = int(dt_util.utcnow().timestamp() - days * 86400)
                return self.async_create_entry(title=user_input["name"], data=data)
        window = {"full": (8, 18), "part": (8, 12), "shade": (8, 10)}[species["sun"]]
        defaults = {
            **PLANT_DEFAULTS,
            "sun_start": f"{window[0]:02}:00:00",
            "sun_end": f"{window[1]:02}:00:00",
            "spread_cm": species["spread_cm"],
            "emitter_lph": LITERS_PER_GALLON if _is_us(self.hass) else 4,
        }
        schema = self._details_schema(
            defaults, species["name"].replace(" (generic)", ""), species, True
        )
        if user_input:
            schema = self.add_suggested_values_to_schema(schema, user_input)
        return self.async_show_form(
            step_id="details",
            data_schema=schema,
            errors=errors,
            description_placeholders=self._placeholders(species),
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Edit a plant."""
        subentry = self._get_reconfigure_subentry()
        errors: dict[str, str] = {}
        if user_input is not None:
            if user_input["sun_start"] == user_input["sun_end"]:
                errors["sun_end"] = "empty_sun_window"
            else:
                return self.async_update_and_abort(
                    self._get_entry(),
                    subentry,
                    title=user_input["name"],
                    data_updates=self._to_data(user_input),
                )
        schema = self._details_schema(
            {**PLANT_DEFAULTS, **subentry.data},
            subentry.title,
            subentry.data["species"],
            False,
        )
        if user_input:
            schema = self.add_suggested_values_to_schema(schema, user_input)
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=schema,
            errors=errors,
            description_placeholders=self._placeholders(subentry.data["species"]),
        )
