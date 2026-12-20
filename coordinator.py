"""Coordinator: refresh the guide every few hours, recompute 'now' every minute."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import CONF_CHANNELS, CONF_REFRESH_HOURS, CONF_URL, DEFAULT_CHANNELS, DEFAULT_REFRESH_HOURS, DOMAIN
from .guide import Guide, build_guide

_LOGGER = logging.getLogger(__name__)


def _hhmm(value: datetime) -> str:
    return dt_util.as_local(value).strftime("%H:%M")


class EpgCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Holds the parsed guide and the current snapshot."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(minutes=1),
        )
        self.entry = entry
        self.guide: Guide | None = None
        self.last_error: str | None = None
        self._next_fetch: datetime = datetime.min.replace(tzinfo=timezone.utc)

    @property
    def _opts(self) -> dict[str, Any]:
        return {**self.entry.data, **self.entry.options}

    @property
    def channel_lines(self) -> list[str]:
        raw = self._opts.get(CONF_CHANNELS)
        if not raw:
            return list(DEFAULT_CHANNELS)
        return str(raw).splitlines()

    async def async_force_fetch(self) -> None:
        self._next_fetch = datetime.min.replace(tzinfo=timezone.utc)
        await self.async_refresh()

    async def _async_update_data(self) -> dict[str, Any]:
        now = datetime.now(timezone.utc)
        if now >= self._next_fetch:
            hours = float(self._opts.get(CONF_REFRESH_HOURS, DEFAULT_REFRESH_HOURS))
            try:
                self.guide = await self.hass.async_add_executor_job(
                    build_guide, self._opts[CONF_URL], self.channel_lines
                )
                self.last_error = None
                self._next_fetch = now + timedelta(hours=hours)
            except Exception as err:  # noqa: BLE001 - report any download/parse error
                # Never put the URL (it holds the password) into the message.
                self.last_error = f"{type(err).__name__}: {str(err).split('?')[0][:200]}"
                _LOGGER.warning("Could not refresh the EPG: %s", self.last_error)
                self._next_fetch = now + timedelta(minutes=15)
                if self.guide is None:
                    raise UpdateFailed(self.last_error) from err
        return self._snapshot(now)

    def _snapshot(self, now: datetime) -> dict[str, Any]:
        guide = self.guide
        canais: dict[str, Any] = {}
        if guide:
            for label, progs in guide.programmes.items():
                cur = next((p for p in progs if p.start <= now < p.stop), None)
                nxt = next((p for p in progs if p.start >= (cur.stop if cur else now)), None)
                if cur is None and nxt is None:
                    continue
                item: dict[str, Any] = {}
                if cur:
                    total = (cur.stop - cur.start).total_seconds() or 1
                    item.update(
                        agora=cur.title,
                        inicio=_hhmm(cur.start),
                        fim=_hhmm(cur.stop),
                        progresso=round(100 * (now - cur.start).total_seconds() / total),
                    )
                if nxt:
                    item.update(proximo=nxt.title, proximo_inicio=_hhmm(nxt.start))
                canais[label] = item
        return {
            "canais": canais,
            "casados": {
                label: hits[0][1] for label, hits in (guide.matched.items() if guide else [])
            },
            "nao_encontrados": list(guide.unmatched) if guide else [],
            "canais_no_guia": len(guide.channels) if guide else 0,
            "guia_baixado_em": dt_util.as_local(guide.fetched_at).isoformat() if guide else None,
            "erro": self.last_error,
        }
