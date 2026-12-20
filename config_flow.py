"""Config and options flow for IPTV EPG."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
import voluptuous as vol

from .const import CONF_CHANNELS, CONF_REFRESH_HOURS, CONF_URL, DEFAULT_CHANNELS, DEFAULT_REFRESH_HOURS, DOMAIN

_URL_SEL = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
_CH_SEL = TextSelector(TextSelectorConfig(multiline=True))
_HOURS_SEL = NumberSelector(
    NumberSelectorConfig(min=1, max=24, step=1, mode=NumberSelectorMode.BOX, unit_of_measurement="h")
)


def _valid_url(url: str) -> bool:
    return url.strip().lower().startswith(("http://", "https://"))


class IptvEpgConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            if not _valid_url(user_input[CONF_URL]):
                errors[CONF_URL] = "invalid_url"
            else:
                return self.async_create_entry(
                    title="IPTV EPG",
                    data={CONF_URL: user_input[CONF_URL].strip()},
                    options={
                        CONF_CHANNELS: user_input.get(CONF_CHANNELS, ""),
                        CONF_REFRESH_HOURS: user_input.get(CONF_REFRESH_HOURS, DEFAULT_REFRESH_HOURS),
                    },
                )
        schema = vol.Schema(
            {
                vol.Required(CONF_URL): _URL_SEL,
                vol.Optional(CONF_CHANNELS, default="\n".join(DEFAULT_CHANNELS)): _CH_SEL,
                vol.Optional(CONF_REFRESH_HOURS, default=DEFAULT_REFRESH_HOURS): _HOURS_SEL,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return IptvEpgOptionsFlow()


class IptvEpgOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            new_url = (user_input.pop(CONF_URL, "") or "").strip()
            if new_url and not _valid_url(new_url):
                errors[CONF_URL] = "invalid_url"
            else:
                if new_url:
                    self.hass.config_entries.async_update_entry(
                        self.config_entry, data={**self.config_entry.data, CONF_URL: new_url}
                    )
                return self.async_create_entry(data=user_input)
        opts = self.config_entry.options
        schema = vol.Schema(
            {
                vol.Optional(CONF_URL): _URL_SEL,
                vol.Optional(
                    CONF_CHANNELS, default=opts.get(CONF_CHANNELS) or "\n".join(DEFAULT_CHANNELS)
                ): _CH_SEL,
                vol.Optional(
                    CONF_REFRESH_HOURS, default=opts.get(CONF_REFRESH_HOURS, DEFAULT_REFRESH_HOURS)
                ): _HOURS_SEL,
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema, errors=errors)
