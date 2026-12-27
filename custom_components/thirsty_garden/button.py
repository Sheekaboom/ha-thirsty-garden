"""'I watered it' button for each plant."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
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
            [WateredButton(entry.runtime_data, sub, "watered")],
            config_subentry_id=sub.subentry_id,
        )


class WateredButton(PlantEntity, ButtonEntity):
    """Logs a full watering."""

    async def async_press(self) -> None:
        """Handle the press."""
        await self.coordinator.async_log(self.plant_id)
