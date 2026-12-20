"""IPTV EPG: what is on now, from your provider's XMLTV guide."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType
import voluptuous as vol

from .const import DOMAIN
from .coordinator import EpgCoordinator
from .guide import normalize

PLATFORMS = [Platform.SENSOR]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the services."""

    def _coordinators() -> list[EpgCoordinator]:
        return [
            e.runtime_data
            for e in hass.config_entries.async_loaded_entries(DOMAIN)
            if isinstance(getattr(e, "runtime_data", None), EpgCoordinator)
        ]

    async def buscar_canal(call: ServiceCall) -> ServiceResponse:
        text = normalize(call.data["texto"])
        found = []
        for coord in _coordinators():
            if coord.guide is None:
                continue
            for cid, name in coord.guide.channels:
                if text in normalize(name) or text in normalize(cid):
                    found.append({"id": cid, "nome": name})
                    if len(found) >= 60:
                        break
        return {"canais": found}

    async def atualizar(call: ServiceCall) -> None:
        for coord in _coordinators():
            await coord.async_force_fetch()

    hass.services.async_register(
        DOMAIN,
        "buscar_canal",
        buscar_canal,
        schema=vol.Schema({vol.Required("texto"): cv.string}),
        supports_response=SupportsResponse.ONLY,
    )
    hass.services.async_register(DOMAIN, "atualizar", atualizar)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    coordinator = EpgCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_reload))
    return True


async def _reload(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
