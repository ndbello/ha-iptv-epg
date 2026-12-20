"""Download and parse an XMLTV guide, and match channel names to it."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import gzip
import logging
import os
import re
import tempfile
import unicodedata
import xml.etree.ElementTree as ET

import requests

_LOGGER = logging.getLogger(__name__)

DOWNLOAD_TIMEOUT = 180
KEEP_AHEAD = timedelta(hours=30)

# Tokens that only describe quality/format and never the channel itself.
_NOISE = {
    "hd", "fhd", "sd", "uhd", "4k", "8k", "h265", "h264", "hevc", "fullhd",
    "1080p", "720p", "1080", "720", "60fps", "50fps", "fps", "alt", "backup",
    "br", "bra", "hdr", "vip", "fhd²", "hd²",
}

# Extra spellings commonly used by IPTV providers.
ALIASES: dict[str, list[str]] = {
    "globo sp": ["globo sao paulo", "rede globo sp", "tv globo sp", "globo sp capital"],
    "sbt": ["sbt sp", "sbt sao paulo", "sbt nacional"],
    "band sp": ["band sao paulo", "band", "rede bandeirantes"],
    "tv cultura": ["cultura", "cultura sp"],
    "globo news": ["globonews"],
    "cnn brasil": ["cnn"],
    "sportv": ["sport tv", "sportv 1"],
    "sportv 2": ["sport tv 2"],
    "espn": ["espn 1"],
    "premiere clubes": ["premiere", "premiere fc", "premiere 1"],
    "telecine premium": ["tc premium", "telecine premium"],
    "warner": ["warner channel", "warner tv"],
    "tnt series": ["tnt serie", "tnt séries"],
    "universal": ["universal tv", "universal channel"],
    "sony": ["sony channel", "canal sony"],
    "space": ["canal space"],
    "a&e": ["a e", "ae", "a and e"],
    "discovery": ["discovery channel"],
    "discovery h&h": ["discovery home & health", "discovery home and health", "discovery hh", "discovery home e health"],
    "discovery turbo": ["turbo"],
    "history": ["history channel", "the history channel"],
    "h2": ["history 2", "h 2"],
    "e!": ["e", "e entertainment", "e! entertainment"],
    "arte 1": ["arte1"],
}


def normalize(text: str) -> str:
    """Return a comparable form of a channel name."""
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    text = re.sub(r"\[[^\]]*\]|\([^)]*\)|\{[^}]*\}", " ", text)
    text = re.sub(r"^\s*(br|bra|pt|us|latam)\s*[:|\-]\s*", " ", text)  # "BR: ", "BR | "
    text = re.sub(r"\.(br|tv|com)\b", " ", text)
    text = text.replace("+", " plus ")
    text = re.sub(r"[^a-z0-9&!]+", " ", text)
    text = re.sub(r"(?<=[a-z])(?=\d)|(?<=\d)(?=[a-z])", " ", text)
    words = [w for w in text.split() if w not in _NOISE]
    return " ".join(words).strip()


@dataclass
class Programme:
    start: datetime
    stop: datetime
    title: str


@dataclass
class Guide:
    fetched_at: datetime
    channels: list[tuple[str, str]] = field(default_factory=list)  # (id, name)
    matched: dict[str, list[tuple[str, str]]] = field(default_factory=dict)  # label -> [(id, name)]
    unmatched: list[str] = field(default_factory=list)
    programmes: dict[str, list[Programme]] = field(default_factory=dict)  # label -> list


def parse_channel_config(lines: list[str]) -> list[tuple[str, str | None]]:
    """Each line: 'Label' or 'Label = xmltv id or name'."""
    result = []
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "=" in line:
            label, target = (p.strip() for p in line.split("=", 1))
            result.append((label, target or None))
        else:
            result.append((line, None))
    return result


def _parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    value = value.strip()
    for fmt in ("%Y%m%d%H%M%S %z", "%Y%m%d%H%M%S%z", "%Y%m%d%H%M%S", "%Y%m%d%H%M"):
        try:
            dt = datetime.strptime(value, fmt)
        except ValueError:
            continue
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    return None


def _match(
    wanted: list[tuple[str, str | None]],
    channels: list[tuple[str, list[str]]],
) -> tuple[dict[str, list[tuple[str, str]]], list[str]]:
    """Map each wanted label to one XMLTV channel."""
    # index: normalized name -> [(id, display, raw_len)]
    by_id = {cid: names for cid, names in channels}
    index: dict[str, list[tuple[str, str]]] = {}
    for cid, names in channels:
        for n in set(names + [cid]):
            index.setdefault(normalize(n), []).append((cid, names[0] if names else cid))

    matched: dict[str, list[tuple[str, str]]] = {}
    unmatched: list[str] = []
    for label, target in wanted:
        found: list[tuple[str, str]] | None = None
        if target:
            if target in by_id:
                names = by_id[target]
                found = [(target, names[0] if names else target)]
            else:
                hits = index.get(normalize(target))
                if hits:
                    found = hits
        else:
            key = label.lower()
            candidates = [label] + ALIASES.get(key, [])
            for cand in candidates:
                n = normalize(cand)
                hits = index.get(n)
                if hits:
                    found = hits
                    break
            if found is None:
                n = normalize(label)
                if n:
                    pref = [
                        (k, v) for k, v in index.items()
                        if k.startswith(n + " ") and not re.match(r"\d", k[len(n) + 1:])
                    ]
                    if pref:
                        pref.sort(key=lambda kv: len(kv[0]))
                        found = pref[0][1]
        if found:
            matched[label] = found
        else:
            unmatched.append(label)
    return matched, unmatched


def download(url: str) -> str:
    """Download the guide to a temp file and return its path."""
    fd, path = tempfile.mkstemp(prefix="iptv_epg_", suffix=".xml")
    os.close(fd)
    headers = {"User-Agent": "Mozilla/5.0 (HomeAssistant iptv_epg)"}
    with requests.get(url, stream=True, timeout=DOWNLOAD_TIMEOUT, headers=headers) as resp:
        resp.raise_for_status()
        with open(path, "wb") as fh:
            for chunk in resp.iter_content(chunk_size=1 << 16):
                if chunk:
                    fh.write(chunk)
    return path


def _open(path: str):
    with open(path, "rb") as fh:
        magic = fh.read(2)
    if magic == b"\x1f\x8b":
        return gzip.open(path, "rb")
    return open(path, "rb")


def build_guide(url: str, wanted_lines: list[str]) -> Guide:
    """Blocking: fetch and parse the XMLTV guide."""
    wanted = parse_channel_config(wanted_lines)
    now = datetime.now(timezone.utc)
    guide = Guide(fetched_at=now)
    path = download(url)
    try:
        raw_channels: list[tuple[str, list[str]]] = []
        id_to_labels: dict[str, list[str]] | None = None
        with _open(path) as fh:
            for _event, elem in ET.iterparse(fh, events=("end",)):
                tag = elem.tag
                if tag == "channel":
                    cid = elem.get("id") or ""
                    names = [
                        (d.text or "").strip()
                        for d in elem.findall("display-name")
                        if (d.text or "").strip()
                    ]
                    raw_channels.append((cid, names))
                    elem.clear()
                elif tag == "programme":
                    if id_to_labels is None:
                        id_to_labels = _resolve(guide, wanted, raw_channels)
                    labels = id_to_labels.get(elem.get("channel") or "")
                    if labels:
                        start = _parse_time(elem.get("start"))
                        stop = _parse_time(elem.get("stop"))
                        if start and stop and stop > now and start < now + KEEP_AHEAD:
                            title_el = elem.find("title")
                            title = (title_el.text or "").strip() if title_el is not None else ""
                            if title:
                                for label in labels:
                                    guide.programmes.setdefault(label, []).append(
                                        Programme(start, stop, title)
                                    )
                    elem.clear()
        if id_to_labels is None:
            _resolve(guide, wanted, raw_channels)
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
    for label, progs in guide.programmes.items():
        seen: dict[datetime, Programme] = {}
        for prog in sorted(progs, key=lambda p: p.start):
            seen.setdefault(prog.start, prog)
        guide.programmes[label] = list(seen.values())
    _LOGGER.debug(
        "Guide parsed: %d channels, %d matched, unmatched=%s",
        len(guide.channels), len(guide.matched), guide.unmatched,
    )
    return guide


def _resolve(guide: Guide, wanted, raw_channels) -> dict[str, list[str]]:
    guide.channels = [(cid, names[0] if names else cid) for cid, names in raw_channels]
    guide.matched, guide.unmatched = _match(wanted, raw_channels)
    id_to_labels: dict[str, list[str]] = {}
    for label, hits in guide.matched.items():
        for cid, _name in dict.fromkeys(hits):
            id_to_labels.setdefault(cid, []).append(label)
    return id_to_labels
