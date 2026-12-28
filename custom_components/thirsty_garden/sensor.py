"""Sensors for each plant and for the garden as a whole."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    MATCH_ALL,
    PERCENTAGE,
    EntityCategory,
    UnitOfTime,
    UnitOfVolume,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .const import DOMAIN, LITERS_PER_GALLON, SENSOR_KEYS
from .coordinator import (
    GardenConfigEntry,
    GardenCoordinator,
    clock_to_hours,
    drip_flow,
    longest_day,
    plant_from_data,
)
from .entity import PlantEntity
from .model import RANGE, Result, hue

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class PlantSensorDescription(SensorEntityDescription):
    """Describes a plant sensor."""

    value: Callable[[Result, GardenCoordinator], float | datetime | None]


SENSORS = (
    PlantSensorDescription(
        key="dryness",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value=lambda r, c: round(r.ratio * 100, 1),
    ),
    PlantSensorDescription(
        key="water_amount",
        device_class=SensorDeviceClass.VOLUME,
        native_unit_of_measurement=UnitOfVolume.LITERS,
        suggested_display_precision=1,
        value=lambda r, c: round(r.drip_l, 2),
    ),
    PlantSensorDescription(
        key="hose_time",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        suggested_display_precision=1,
        value=lambda r, c: round(r.hose_l / c.hose_lpm, 2),
    ),
    PlantSensorDescription(
        key="next_watering",
        device_class=SensorDeviceClass.TIMESTAMP,
        value=lambda r, c: (
            dt_util.utc_from_timestamp(r.next_ts) if r.next_ts else None
        ),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GardenConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the sensors."""
    coordinator = entry.runtime_data
    async_add_entities([ThirstyCount(coordinator), WeatherSource(coordinator)])
    for sub in coordinator.readable:
        async_add_entities(
            [
                (DrynessSensor if d.key == "dryness" else PlantSensor)(
                    coordinator, sub, d
                )
                for d in SENSORS
            ],
            config_subentry_id=sub.subentry_id,
        )


class PlantSensor(PlantEntity, SensorEntity):
    """A number about one plant."""

    entity_description: PlantSensorDescription

    def __init__(self, coordinator, subentry, description) -> None:
        """Set up."""
        super().__init__(coordinator, subentry, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> float | datetime | None:
        """State."""
        return self.entity_description.value(self.result, self.coordinator)


def _band(value: float, digits: int = 2) -> list[float]:
    return [round(value * (1 - RANGE), digits), round(value * (1 + RANGE), digits)]


class DrynessSensor(PlantSensor):
    """Dryness, with everything the dashboard card shows as attributes."""

    # Keep the bulky details out of the history database.
    _unrecorded_attributes = frozenset({MATCH_ALL})

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Details for the card."""
        r, data = self.result, self.settings
        species = data["species"]
        lpm = self.coordinator.hose_lpm
        emitters = drip_flow(data)
        guide = plant_from_data(data, longest_day(self.hass)).trunk_l
        sun = longest_day(self.hass).sun_hours(
            clock_to_hours(data["sun_start"]), clock_to_hours(data["sun_end"])
        )
        return {
            "status": r.status,
            "hold": r.hold,
            "dormant": r.dormant,
            "needs_water": r.needs_water,
            "hue": hue(r.ratio),
            "count": data["count"],
            "trunk_cm": round(data["trunk_cm"], 1) if guide else None,
            "trunk_guide_liters": round(guide, 1) if guide else None,
            "soil_water_percent": round(r.soil_percent),
            "drip_gallons": _band(r.drip_l / LITERS_PER_GALLON),
            "drip_liters": _band(r.drip_l),
            "drip_minutes": _band(r.drip_l / emitters * 60, 0) if emitters else None,
            "hose_minutes": _band(r.hose_l / lpm),
            "next_watering": (
                dt_util.utc_from_timestamp(r.next_ts).isoformat() if r.next_ts else None
            ),
            "last_watered": self.coordinator.last_watered(self.plant_id).isoformat(),
            "last_amount_liters": self.coordinator.last_amount(self.plant_id),
            "has_emitters": bool(emitters),
            "used_24h_mm": round(r.et_24h_mm, 1),
            "rain_24h_mm": round(r.rain_24h_mm, 1),
            "rain_expected_48h_mm": round(r.rain_expected_mm, 1),
            "species": species["name"],
            "scientific_name": species.get("scientific"),
            "category": species.get("category"),
            "prefers_sun": species.get("sun"),
            "sun_hours": round(sun, 1),
            "sun_window": f"{data['sun_start'][:5]}-{data['sun_end'][:5]}",
            "water_use_basis": species.get("basis"),
            "photo": species.get("photo"),
            "photo_credit": species.get("photo_credit"),
            "info_url": species.get("url"),
        }


class GardenSensor(CoordinatorEntity[GardenCoordinator], SensorEntity):
    """A sensor about the garden as a whole."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: GardenCoordinator) -> None:
        """Set up."""
        super().__init__(coordinator)
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_{self._attr_translation_key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)},
            name="Garden",
            entry_type=DeviceEntryType.SERVICE,
        )


class ThirstyCount(GardenSensor):
    """How many plants or groups need water, driest first."""

    _unrecorded_attributes = frozenset({"weather_24h"})

    _attr_translation_key = "plants_needing_water"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def _ranked(self) -> list[tuple[str, Result]]:
        subs = self.coordinator.subentries
        data = self.coordinator.data or {}
        found = [(subs[k].title, r) for k, r in data.items() if k in subs]
        return sorted(found, key=lambda item: -item[1].ratio)

    @property
    def native_value(self) -> int:
        """State."""
        return sum(r.needs_water for _, r in self._ranked())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Names for notifications, plus the weather behind the numbers."""
        return {
            "plants": [name for name, r in self._ranked() if r.needs_water],
            "weather_24h": self.coordinator.weather,
        }


class WeatherSource(GardenSensor):
    """Shows whether the chosen local sensors are really being used."""

    _attr_translation_key = "weather_source"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["online", "local", "waiting"]
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def native_value(self) -> str:
        """State."""
        chosen = self.coordinator.sensors
        if not chosen:
            return "online"
        used = self.coordinator.local_hours
        return "local" if all(used.get(k) for k in chosen) else "waiting"

    @property
    def extra_state_attributes(self) -> dict[str, str]:
        """Where each reading came from over the last day."""
        out = {}
        for key in SENSOR_KEYS:
            name = key.removesuffix("_sensor")
            if entity_id := self.coordinator.sensors.get(key):
                hours = min(24, self.coordinator.local_hours.get(key, 0))
                out[name] = f"{entity_id} ({hours} of the last 24 hours)"
            else:
                out[name] = "Open-Meteo"
        return out
