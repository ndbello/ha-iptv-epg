"""Sensor with what is on now for each configured channel."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import EpgCoordinator


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: EpgCoordinator = entry.runtime_data
    async_add_entities([EpgNowSensor(coordinator, entry)])


class EpgNowSensor(CoordinatorEntity[EpgCoordinator], SensorEntity):
    """State: number of channels with a programme now. Attributes: the guide."""

    _attr_has_entity_name = True
    _attr_translation_key = "programacao_agora"
    _attr_icon = "mdi:television-guide"
    _attr_native_unit_of_measurement = "canais"
    _unrecorded_attributes = frozenset({"canais", "casados", "nao_encontrados"})

    def __init__(self, coordinator: EpgCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_agora"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="IPTV EPG",
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def native_value(self) -> int | None:
        data = self.coordinator.data
        if not data:
            return None
        return sum(1 for v in data["canais"].values() if "agora" in v)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return dict(self.coordinator.data or {})
