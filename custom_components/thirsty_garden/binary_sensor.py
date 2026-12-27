"""Needs-water sensor for each plant."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import GardenConfigEntry
from .entity import PlantEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GardenConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add one per plant."""
    for sub in entry.runtime_data.subentries.values():
        async_add_entities(
            [NeedsWater(entry.runtime_data, sub, "needs_water")],
            config_subentry_id=sub.subentry_id,
        )


class NeedsWater(PlantEntity, BinarySensorEntity):
    """On when the plant should be watered now."""

    @property
    def is_on(self) -> bool:
        """State."""
        return self.result.needs_water
