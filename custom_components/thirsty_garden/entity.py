"""Base entity for a plant."""

from __future__ import annotations

from homeassistant.config_entries import ConfigSubentry
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import GardenCoordinator, plant_settings
from .model import Result


class PlantEntity(CoordinatorEntity[GardenCoordinator]):
    """An entity that belongs to one plant."""

    _attr_has_entity_name = True

    def __init__(
        self, coordinator: GardenCoordinator, subentry: ConfigSubentry, key: str
    ) -> None:
        """Set up."""
        super().__init__(coordinator)
        self.plant_id = subentry.subentry_id
        self.settings = plant_settings(subentry)
        self._attr_translation_key = key
        self._attr_unique_id = f"{subentry.subentry_id}_{key}"
        species = subentry.data["species"]
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, subentry.subentry_id)},
            name=subentry.title,
            manufacturer=species["name"],
            model=species.get("scientific") or None,
            entry_type=DeviceEntryType.SERVICE,
            configuration_url=species.get("url"),
        )

    @property
    def result(self) -> Result:
        """Latest assessment."""
        return self.coordinator.data[self.plant_id]

    @property
    def available(self) -> bool:
        """Whether there is an assessment."""
        return super().available and self.plant_id in (self.coordinator.data or {})
