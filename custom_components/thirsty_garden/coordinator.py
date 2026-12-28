"""Keeps the weather and the state of every plant up to date."""

from __future__ import annotations

from datetime import datetime
import logging
from typing import Any

from aiohttp import ClientError

from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import (
    CONF_HOSE_LPM,
    DEFAULT_HOSE_LPM,
    DOMAIN,
    PAST_DAYS,
    SUBENTRY_PLANT,
    UPDATE_INTERVAL,
)
from .model import (
    WATER_NEED_KC,
    Hour,
    Plant,
    Result,
    Watering,
    assess,
    warmth_factors,
)
from .weather import (
    choose_sensors,
    fetch_local,
    fetch_open_meteo,
    merge,
    summary,
    window_start,
)

_LOGGER = logging.getLogger(__name__)

MAX_LOG = 500  # waterings kept per plant

type GardenConfigEntry = ConfigEntry[GardenCoordinator]


def clock_to_hours(value: str) -> float:
    """'13:30:00' -> 13.5."""
    hour, minute = value.split(":")[:2]
    return int(hour) + int(minute) / 60


def plant_from_data(data: dict[str, Any]) -> Plant:
    """Build the model's plant from stored settings."""
    species = data["species"]
    need = data.get("water_need", "auto")
    return Plant(
        kc=species["kc"] if need == "auto" else WATER_NEED_KC[need],
        root_m=species["root_m"],
        p=species["p"],
        spread_cm=data["spread_cm"],
        evergreen=species.get("evergreen", False),
        sun_start=clock_to_hours(data["sun_start"]),
        sun_end=clock_to_hours(data["sun_end"]),
        shade=data["shade"],
        location=data["location"],
        pot_cm=data["pot_cm"],
        covered=data["covered"],
        soil=data["soil"],
        stage=data["stage"],
        mulch=data["mulch"],
    )


class GardenCoordinator(DataUpdateCoordinator[dict[str, Result]]):
    """One weather feed shared by all plants."""

    config_entry: GardenConfigEntry

    def __init__(self, hass: HomeAssistant, entry: GardenConfigEntry) -> None:
        """Set up."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
        )
        self.hours: list[Hour] = []
        self.warmth: list[float] = []
        self.weather: dict[str, float] = {}
        self.sensors: dict[str, str] = {}
        self.local_hours: dict[str, int] = {}
        self._store: Store[dict[str, list[dict]]] = Store(
            hass, 1, f"{DOMAIN}.{entry.entry_id}"
        )
        self._log: dict[str, list[dict]] = {}
        self._revision = 0

    @property
    def subentries(self) -> dict[str, ConfigSubentry]:
        """All plants."""
        return {
            key: sub
            for key, sub in self.config_entry.subentries.items()
            if sub.subentry_type == SUBENTRY_PLANT
        }

    @property
    def hose_lpm(self) -> float:
        """Hose flow in litres per minute."""
        return self.config_entry.options.get(CONF_HOSE_LPM, DEFAULT_HOSE_LPM)

    async def _async_setup(self) -> None:
        """Load the watering log."""
        stored = await self._store.async_load() or {}
        self._log = {k: v for k, v in stored.items() if k in self.subentries}

    async def _async_update_data(self) -> dict[str, Result]:
        """Fetch weather and re-assess every plant."""
        config = self.hass.config
        try:
            hours = await fetch_open_meteo(
                async_get_clientsession(self.hass), config.latitude, config.longitude
            )
        except (ClientError, TimeoutError, KeyError, TypeError, ValueError) as err:
            # The error text holds the request URL, and so the home location.
            # Report the kind of error only, and do not chain it.
            reason = type(err).__name__
            if status := getattr(err, "status", None):
                reason += f" (HTTP {status})"
            if not self.hours:
                raise UpdateFailed(f"Could not get weather: {reason}") from None
            # The last download still holds a week of forecast; keep going.
            _LOGGER.warning("Weather refresh failed, using the last one: %s", reason)
            hours = self.hours
        else:
            # Looked up each time, so Backyard Weather is picked up when added.
            self.sensors = choose_sensors(self.hass, self.config_entry.options)
            local = await fetch_local(
                self.hass, self.sensors, window_start(dt_util.utcnow())
            )
            # Backyard Weather has a sensor for every reading, even ones the
            # station lacks. Once some have history, leave out those without.
            found = {
                key for key in self.sensors if not self.config_entry.options.get(key)
            }
            if any(local.get(key) for key in found):
                self.sensors = {
                    key: entity_id
                    for key, entity_id in self.sensors.items()
                    if key not in found or local.get(key)
                }
            merge(hours, local)
            day_ago = dt_util.utcnow().timestamp() - 25 * 3600
            self.local_hours = {
                key: sum(stamp >= day_ago for stamp in rows)
                for key, rows in local.items()
            }
        self.hours = hours
        self.warmth = warmth_factors(hours)
        self.weather = summary(hours, dt_util.utcnow().timestamp())
        while True:
            revision = self._revision
            jobs = {
                key: (plant_from_data(dict(sub.data)), *self._history(key))
                for key, sub in self.subentries.items()
            }
            result = await self.hass.async_add_executor_job(self._assess_all, jobs)
            # Start over if a watering was logged while the numbers were running.
            if revision == self._revision:
                return result

    def _assess_all(self, jobs: dict[str, tuple]) -> dict[str, Result]:
        now = dt_util.utcnow().timestamp()
        return {
            key: assess(plant, self.hours, now, start, events, self.warmth)
            for key, (plant, start, events) in jobs.items()
        }

    def _history(self, plant_id: str) -> tuple[float, list[Watering]]:
        """When the simulation starts, and what was watered since."""
        start = self.subentries[plant_id].data["baseline_ts"]
        events = [
            Watering(item["ts"], item.get("liters"), item.get("eff", 0.9))
            for item in self._log.get(plant_id, [])
        ]
        # A full soak resets everything before it.
        soaks = [e.ts for e in events if e.liters is None]
        return max([start, *soaks]), events

    def last_watered(self, plant_id: str) -> datetime:
        """Latest logged watering, or the date given when the plant was added."""
        stamps = [item["ts"] for item in self._log.get(plant_id, [])]
        stamps.append(self.subentries[plant_id].data["baseline_ts"])
        return dt_util.utc_from_timestamp(max(stamps))

    def last_amount(self, plant_id: str) -> float | None:
        """Litres in the latest logged watering, or None for a full soak."""
        items = self._log.get(plant_id)
        return max(items, key=lambda i: i["ts"]).get("liters") if items else None

    async def async_log(
        self,
        plant_id: str,
        liters: float | None = None,
        efficiency: float = 0.9,
        when: datetime | None = None,
    ) -> None:
        """Record a watering. No amount means a full soak."""
        now = dt_util.utcnow().timestamp()
        stamp = min(now, when.timestamp()) if when else now
        items = self._log.setdefault(plant_id, [])
        items.append({"ts": stamp, "liters": liters, "eff": efficiency})
        cutoff = now - (PAST_DAYS + 1) * 86400
        self._log[plant_id] = [i for i in items if i["ts"] >= cutoff][-MAX_LOG:]
        await self._async_changed(plant_id)

    async def async_undo(self, plant_id: str) -> bool:
        """Remove the watering that was logged last."""
        if not self._log.get(plant_id):
            return False
        self._log[plant_id].pop()
        await self._async_changed(plant_id)
        return True

    async def _async_changed(self, plant_id: str) -> None:
        self._revision += 1
        await self._store.async_save(self._log)
        self._async_recalculate(plant_id)

    @callback
    def _async_recalculate(self, plant_id: str) -> None:
        plant = plant_from_data(dict(self.subentries[plant_id].data))
        results = self._assess_all({plant_id: (plant, *self._history(plant_id))})
        self.async_set_updated_data({**(self.data or {}), **results})
