"""Volitelný diagnostický záznam komunikace s termostatem.

Zapisuje příkazy aplikace EOB PT-WIFI, příkazy HA a odpovědi termostatu do souboru JSON Lines
v konfiguraci HA. Slouží k mapování dalších funkcí a hledání chyb; citlivé údaje vynechává.
"""

from __future__ import annotations

from datetime import UTC, datetime
import json
import logging
import os
import re
import threading
from typing import Any

from .const import (
    FRAME_REQUEST,
    FRAME_RESPONSE,
    ITEM_DEVICE_KEY,
    ITEM_SERVICE_LOGIN,
    ITEM_PROGRAM,
    LEN_MASK,
    NET_IP,
    NET_MAC,
    NET_PORT,
    NET_SSID,
    READ_FLAG,
    RECORD_MAX_BYTES,
)

_LOGGER = logging.getLogger(__name__)
NET_ITEMS = {NET_MAC, NET_IP, NET_PORT, NET_SSID}

# Text delší než 3 znaky (název sítě, případné heslo, identifikátory) se v záznamu nahradí délkou.
_TEXT = re.compile(rb"[\x20-\x7e]{4,}")


def _mask_text(data: bytes) -> str:
    """Šestnáctkový zápis, ve kterém je každý delší text nahrazen značkou [text:N]."""
    out, pos = [], 0
    for match in _TEXT.finditer(data):
        out.append(data[pos : match.start()].hex())
        out.append(f"[text:{match.end() - match.start()}]")
        pos = match.end()
    out.append(data[pos:].hex())
    return "".join(out)


def describe_frame(frame: bytes) -> dict[str, Any]:
    """Rozebere rámec na položky [typ, data] v šestnáctkovém zápisu, bez citlivých údajů."""
    header = int.from_bytes(frame[0:2], "big") if len(frame) >= 2 else None
    if header not in (FRAME_REQUEST, FRAME_RESPONSE):
        # Rámce s jedinou položkou bez obálky 7FFF: zápis programu (000D) se zapíše celý, ostatní
        # (obrazovka s informacemi o zařízení: IP adresa, port, MAC, SSID) bez textů.
        if header is None or header & ~READ_FLAG in (ITEM_DEVICE_KEY, ITEM_SERVICE_LOGIN):
            # Klíč zařízení a servisní heslo (aplikace ho posílá jako samostatný rámec 003C).
            return {"hlavicka": None if header is None else f"{header:04x}", "data": "skryto"}
        if header & ~READ_FLAG == ITEM_PROGRAM:
            return {"hlavicka": f"{header:04x}", "data": frame.hex()}
        if header & ~READ_FLAG in NET_ITEMS:
            # Síťové údaje (MAC, IP, SSID) se do záznamu nezapisují vůbec, jen jejich délka.
            return {"hlavicka": f"{header:04x}", "data": f"[data:{max(len(frame) - 4, 0)}]"}
        return {"hlavicka": f"{header:04x}", "data": _mask_text(frame)}
    end = min(len(frame), 4 + (int.from_bytes(frame[2:4], "big") & LEN_MASK))
    items: list[list[str]] = []
    pos = 4
    while pos + 4 <= end:
        item_type = int.from_bytes(frame[pos : pos + 2], "big")
        length = int.from_bytes(frame[pos + 2 : pos + 4], "big") & LEN_MASK
        data = frame[pos + 4 : pos + 4 + length]
        hidden = item_type & ~READ_FLAG in (ITEM_DEVICE_KEY, ITEM_SERVICE_LOGIN)
        items.append([f"{item_type:04x}", "skryto" if hidden else data.hex()])
        pos += 4 + length
    return {"hlavicka": f"{header:04x}", "polozky": items}


class Recorder:
    """Zápis do souboru s jednoduchou rotací (jedna starší kopie .1)."""

    def __init__(self, path: str) -> None:
        self.path = path
        self._lock = threading.Lock()

    def write(self, source: str, frame: bytes | None = None, **extra: Any) -> None:
        """Zapíše jeden řádek. Volá se mimo smyčku HA (vlákno paho nebo executor)."""
        record: dict[str, Any] = {"cas": datetime.now(UTC).isoformat(timespec="seconds"), "zdroj": source}
        if frame is not None:
            record.update(describe_frame(frame))
        record.update(extra)
        line = json.dumps(record, ensure_ascii=False) + "\n"
        with self._lock:
            try:
                if os.path.exists(self.path) and os.path.getsize(self.path) > RECORD_MAX_BYTES:
                    os.replace(self.path, self.path + ".1")
                with open(self.path, "a", encoding="utf-8") as file:
                    file.write(line)
            except OSError as err:
                _LOGGER.debug("PT32: záznam se nepodařilo zapsat: %s", err)
