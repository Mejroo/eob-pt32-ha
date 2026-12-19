"""Spojení s termostatem PT32 WiFi přes cloud Elektrobock (REST + MQTT přes WebSocket)."""

from __future__ import annotations

import asyncio
import base64
import logging
import random
import ssl
import string
from collections import deque
from collections.abc import Callable
from datetime import date, datetime, timedelta
from functools import partial

import paho.mqtt.client as mqtt

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util import dt as dt_util

from .const import (
    API_BASE,
    API_DEVICES,
    API_LOGIN,
    DAY_NAMES,
    DEVICE_TYPE_PT32_WIFI,
    FRAME_REQUEST,
    FLAG_HOLIDAY,
    FRAME_RESPONSE,
    ITEM_BOILER_HOURS,
    ITEM_CLOCK,
    ITEM_FIRMWARE,
    ITEM_HOLIDAY,
    ITEM_PROGRAM,
    ITEM_STATUS,
    LEN_MASK,
    MODE_HOLIDAY_OFF,
    MODE_HOLIDAY_ON,
    MODE_KEEP_MASK,
    MQTT_HOST,
    MQTT_PORT,
    MQTT_WS_PATH,
    NET_IP,
    NET_MAC,
    NET_PORT,
    NET_REQUESTS,
    NET_SSID,
    OFFLINE_SECONDS,
    PROGRAM_COUNT,
    PROGRAM_DAY_SLOTS,
    PROGRAM_NAME_LEN,
    READ_FLAG,
    SET_SERVICE_DAY,
    SET_SERVICE_MONTH,
    SET_SERVICE_YEAR,
    SETTINGS_READ,
    SET_TEMP_GUARD,
    ST_DESIRED,
    ST_FLAGS,
    ST_PROGRAM,
    TOPIC_BASE,
    WRITE_ATTEMPTS,
    WRITE_TIMEOUT,
)
from .zaznam import Recorder

_LOGGER = logging.getLogger(__name__)


class AuthError(Exception):
    """Špatné přihlašovací údaje."""


class WriteError(Exception):
    """Termostat zápis nepotvrdil."""


async def async_fetch_devices(hass: HomeAssistant, username: str, password: str) -> list[dict]:
    """Přihlásí se a vrátí termostaty PT32 WiFi v účtu."""
    session = async_get_clientsession(hass)
    async with session.post(API_BASE + API_LOGIN, json={"userName": username, "password": password}) as resp:
        if resp.status in (400, 401, 403):
            raise AuthError
        resp.raise_for_status()
        account = await resp.json()
    token = account["authToken"]
    headers = {"Authorization": f"Bearer {token}"}
    async with session.get(API_BASE + API_DEVICES, headers=headers, params={"userId": str(account["id"])}) as resp:
        resp.raise_for_status()
        devices = await resp.json()
    return [d for d in devices or [] if d.get("deviceType") == DEVICE_TYPE_PT32_WIFI]


def _text(data: bytes | None) -> str | None:
    """Text z termostatu bez doplňujících nul a mezer."""
    if not data:
        return None
    return data.split(b"\x00")[0].decode("cp1250", "replace").strip() or None


BARE_RESPONSES = {READ_FLAG | item for item in (ITEM_PROGRAM, NET_MAC, NET_IP, NET_PORT, NET_SSID)}


def build_frame(items: list[tuple[int, bytes]]) -> bytes:
    body = b"".join(t.to_bytes(2, "big") + len(d).to_bytes(2, "big") + d for t, d in items)
    return FRAME_REQUEST.to_bytes(2, "big") + len(body).to_bytes(2, "big") + body


def build_bare_frame(item: int, data: bytes) -> bytes:
    """Jedna položka bez obálky 7FFF – tak aplikace zapisuje program (000D)."""
    return item.to_bytes(2, "big") + len(data).to_bytes(2, "big") + data


def parse_frame(frame: bytes) -> dict[int, bytes]:
    """Vrátí {typ položky: data} z odpovědi termostatu; chybové odpovědi ignoruje."""
    if len(frame) >= 4 and int.from_bytes(frame[0:2], "big") in BARE_RESPONSES:
        # Bez obálky chodí potvrzení zápisu programu (800D) a síťové údaje (B722, B781, B77F, B716):
        # typ s příznakem 0x8000, délka s příznakem 0x4000, data.
        length = int.from_bytes(frame[2:4], "big") & LEN_MASK
        return {int.from_bytes(frame[0:2], "big") & ~READ_FLAG: frame[4 : 4 + length]}
    if len(frame) < 4 or int.from_bytes(frame[0:2], "big") != FRAME_RESPONSE:
        return {}
    end = min(len(frame), 4 + (int.from_bytes(frame[2:4], "big") & LEN_MASK))
    items: dict[int, bytes] = {}
    pos = 4
    while pos + 4 <= end:
        item_type = int.from_bytes(frame[pos : pos + 2], "big") & ~READ_FLAG
        length = int.from_bytes(frame[pos + 2 : pos + 4], "big") & LEN_MASK
        items[item_type] = frame[pos + 4 : pos + 4 + length]
        pos += 4 + length
    return items


def decode_schedule(data: bytes) -> dict[str, list[tuple[str, float]]]:
    """Týdenní rozvrh z dat programu: {den: [(čas, teplota)]}, opakované úseky vynechá.

    Den má 6 párů [čas][teplota × 2]; čas je v osminách hodiny (0x28 = 5:00, 0x98 = 19:00).
    Nepoužité úseky termostat vyplní kopií předchozího.
    """
    size = PROGRAM_DAY_SLOTS * 2
    schedule: dict[str, list[tuple[str, float]]] = {}
    for day, name in enumerate(DAY_NAMES):
        chunk = data[day * size : (day + 1) * size]
        if len(chunk) < size:
            break
        slots: list[tuple[str, float]] = []
        for i in range(0, size, 2):
            minutes = chunk[i] * 60 // 8
            slot = (f"{minutes // 60:02d}:{minutes % 60:02d}", chunk[i + 1] / 2)
            if not slots or slots[-1] != slot:
                slots.append(slot)
        schedule[name] = slots
    return schedule


def encode_day(slots: list[tuple[int, float]]) -> bytes:
    """Den programu z [(minuty od půlnoci, teplota)]: 6 párů, chybějící doplní kopií posledního."""
    if not 1 <= len(slots) <= PROGRAM_DAY_SLOTS:
        raise ValueError(f"den má 1–{PROGRAM_DAY_SLOTS} úseků")
    pairs = [bytes([minutes * 8 // 60, int(round(temperature * 2))]) for minutes, temperature in slots]
    pairs += [pairs[-1]] * (PROGRAM_DAY_SLOTS - len(pairs))
    return b"".join(pairs)


class PT32Hub:
    """Jeden termostat: drží MQTT spojení a poslední známý stav."""

    def __init__(self, hass: HomeAssistant, device: dict, recorder: Recorder | None = None) -> None:
        self.hass = hass
        self._recorder = recorder
        # Vlastní odeslané zprávy, aby se v záznamu daly odlišit od příkazů aplikace.
        self._own: deque[bytes] = deque(maxlen=50)
        self.device_id = device["deviceId"]
        self.name = device.get("name") or "PT32 WiFi"
        self.firmware = device.get("firmwareVersionStringFromDevice")
        uid = str(device["uniqueIdentifier"]).zfill(6)
        self._topic_in = f"{TOPIC_BASE}/I/{uid}"
        self._topic_out = f"{TOPIC_BASE}/O/{uid}"
        self.items: dict[int, bytes] = {}
        # Programy podle čísla (1–9), čtené z termostatu: název a týdenní rozvrh.
        self.programs: dict[int, str] = {}
        self.schedules: dict[int, dict[str, list[tuple[str, float]]]] = {}
        # Surová data programů ([číslo][7 dní × 6 párů][1 B][název 16 B]) jako základ pro zápis.
        self.program_data: dict[int, bytes] = {}
        self.connected = False
        # Poslední mezní teplota hlídání (× 2), aby ji zapnutí obnovilo; výchozí 15 °C jako v aplikaci.
        self.temp_guard_last = 0x1E
        self.last_seen: datetime | None = None
        self.clock_received: datetime | None = None
        self._listeners: list[Callable[[], None]] = []
        # Čekající zápisy: typ položky → (očekávaná data, nebo None = stačí jakákoli odpověď; událost).
        self._pending: dict[int, tuple[bytes | None, asyncio.Event]] = {}
        self._write_lock = asyncio.Lock()
        client_id = "HA_" + "".join(random.choices(string.ascii_letters + string.digits, k=18))
        self._client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2, client_id=client_id, transport="websockets"
        )
        self._client.ws_set_options(path=MQTT_WS_PATH)
        self._client.username_pw_set(f"{TOPIC_BASE}_{uid}", device["mqttPass"])
        self._client.reconnect_delay_set(5, 300)
        self._client.on_connect = self._on_connect
        self._client.on_disconnect = self._on_disconnect
        self._client.on_message = self._on_message

    @property
    def status(self) -> bytes | None:
        data = self.items.get(ITEM_STATUS)
        return data if data and len(data) >= 8 else None

    @property
    def online(self) -> bool:
        """Termostat odpověděl v posledních OFFLINE_SECONDS.

        Krátký výpadek spojení s brokerem (paho se připojí znovu za pár sekund) entity nevypíná;
        bez spojení přestanou chodit odpovědi a entity zneplatní až po OFFLINE_SECONDS.
        """
        if self.last_seen is None:
            return False
        return (dt_util.utcnow() - self.last_seen).total_seconds() < OFFLINE_SECONDS

    @property
    def boiler_minutes(self) -> int | None:
        """Doba provozu kotle v minutách.

        Hodiny jsou [stovky][jednotky 0–99], ne 16bitové číslo: 00 57 16 = 87 h 22 min,
        02 63 → 03 00 je přechod 299 → 300 h (jako 16bitové číslo by skočilo z 611 na 768).
        """
        data = self.items.get(ITEM_BOILER_HOURS)
        if not data or len(data) < 3:
            return None
        return (data[0] * 100 + data[1]) * 60 + data[2]

    @property
    def firmware_version(self) -> str | None:
        """Verze z položky 0x0003 (14 03 → 14.03, stejně jako v účtu), jinak z účtu."""
        data = self.items.get(ITEM_FIRMWARE)
        if data and len(data) >= 2:
            return f"{data[0]:02x}.{data[1]:02x}"
        return self.firmware

    @property
    def clock_offset(self) -> int | None:
        """O kolik minut jdou hodiny termostatu napřed proti HA (60 = o hodinu napřed)."""
        clock = self.items.get(ITEM_CLOCK)
        if not clock or len(clock) < 6 or self.clock_received is None:
            return None
        try:
            thermostat = datetime(2000 + clock[0], clock[1], clock[2], clock[3], clock[4], clock[5])
        except ValueError:
            return None
        local = dt_util.as_local(self.clock_received).replace(tzinfo=None)
        return round((thermostat - local).total_seconds() / 60)

    def scheduled_temperature(self, program: int | None = None) -> float | None:
        """Teplota, kterou má program právě teď (podle hodin termostatu), nebo None."""
        st = self.status
        if program is None:
            program = st[ST_PROGRAM] if st else None
        schedule = self.schedules.get(program) if program else None
        if not schedule:
            return None
        now = dt_util.now().replace(tzinfo=None) + timedelta(minutes=self.clock_offset or 0)
        current = f"{now.hour:02d}:{now.minute:02d}"
        today = schedule.get(DAY_NAMES[now.weekday()]) or []
        past = [temp for time, temp in today if time <= current]
        if past:
            return past[-1]
        yesterday = schedule.get(DAY_NAMES[(now.weekday() - 1) % 7]) or []
        return yesterday[-1][1] if yesterday else None

    @property
    def holiday(self) -> dict | None:
        """Dovolená z termostatu: zapnutá, od, do (místní čas HA) a teplota."""
        data = self.items.get(ITEM_HOLIDAY)
        if not data or len(data) < 11:
            return None
        st = self.status
        return {
            "active": bool(st and st[ST_FLAGS] & FLAG_HOLIDAY),
            "start": self._from_thermostat_time(data[0:5]),
            "end": self._from_thermostat_time(data[5:10]),
            "temperature": data[10] / 2,
        }

    def _from_thermostat_time(self, raw: bytes) -> datetime | None:
        # Termostat porovnává termín se svými hodinami, které můžou jít jinak než HA (clock_offset).
        try:
            when = datetime(2000 + raw[0], raw[1], raw[2], raw[3], raw[4], tzinfo=dt_util.get_default_time_zone())
        except ValueError:
            return None
        return when - timedelta(minutes=self.clock_offset or 0)

    def _to_thermostat_time(self, when: datetime) -> bytes:
        if when.tzinfo is None:
            when = when.replace(tzinfo=dt_util.get_default_time_zone())
        local = dt_util.as_local(when) + timedelta(minutes=self.clock_offset or 0)
        return bytes([local.year % 100, local.month, local.day, local.hour, local.minute])

    @property
    def network(self) -> dict[str, str | int]:
        """Síťové údaje termostatu (jen čtení, jako obrazovka O zařízení v aplikaci)."""
        info: dict[str, str | int] = {}
        if (mac := self.items.get(NET_MAC)) and len(mac) == 6:
            info["mac"] = ":".join(f"{b:02X}" for b in mac)
        if ip := _text(self.items.get(NET_IP)):
            # "192.168.1.20,255.255.255.0,192.168.1.1" = IP adresa, maska sítě, brána.
            parts = [part.strip() for part in ip.split(",")]
            info["ip"] = parts[0]
            if len(parts) > 1 and parts[1]:
                info["netmask"] = parts[1]
            if len(parts) > 2 and parts[2]:
                info["gateway"] = parts[2]
        if (port := self.items.get(NET_PORT)) and len(port) == 2:
            info["port"] = int.from_bytes(port, "big")
        if ssid := _text(self.items.get(NET_SSID)):
            info["ssid"] = ssid
        return info

    def setting(self, code: int) -> int | None:
        data = self.items.get(code)
        return data[0] if data and len(data) == 1 else None

    def add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    async def async_start(self) -> None:
        def _connect() -> None:
            self._client.tls_set_context(ssl.create_default_context())
            self._client.connect_async(MQTT_HOST, MQTT_PORT, keepalive=60)
            self._client.loop_start()

        await self.hass.async_add_executor_job(_connect)

    async def async_stop(self) -> None:
        def _stop() -> None:
            self._client.disconnect()
            self._client.loop_stop()

        await self.hass.async_add_executor_job(_stop)

    def request_state(self) -> None:
        self._publish([(READ_FLAG | ITEM_STATUS, b""), (READ_FLAG | ITEM_CLOCK, b"")])

    def request_boiler_hours(self) -> None:
        # Aplikace se ptá položkou 0x0022 s jedním nulovým bajtem; termostat odpoví 0x8022.
        self._publish([(ITEM_BOILER_HOURS, b"\x00")])

    def request_settings(self) -> None:
        # Stejné čtení jako aplikace při otevření nastavení, navíc verze firmwaru.
        self._publish(
            [(READ_FLAG | code, b"") for code in SETTINGS_READ]
            + [(READ_FLAG | ITEM_FIRMWARE, b""), (READ_FLAG | ITEM_HOLIDAY, b"")]
        )

    async def async_request_network(self) -> None:
        """Zeptá se na MAC, IP, port a SSID stejnými rámci jako aplikace (tlačítko Aktualizovat)."""
        for item in NET_REQUESTS:
            self._publish_frame(build_bare_frame(item, b""))
            await asyncio.sleep(0.3)

    def sync_clock(self) -> None:
        """Pošle místní čas HA stejně jako aplikace (0x0007 = rr mm dd hh mm ss).

        Se zapnutým NTP si termostat čas bere z internetu a zápis nic nezmění; aplikace ho ale
        posílá při každém otevření, takže je neškodný.
        """
        now = dt_util.now()
        self._publish([(ITEM_CLOCK, bytes([now.year % 100, now.month, now.day, now.hour, now.minute, now.second]))])

    async def async_request_programs(self) -> None:
        for number in range(1, PROGRAM_COUNT + 1):
            self._publish([(READ_FLAG | ITEM_PROGRAM, bytes([number]))])
            await asyncio.sleep(0.3)

    async def async_write_status(self, program: int, mode_byte: int, desired: float) -> None:
        await self._async_write(ITEM_STATUS, bytes([program, mode_byte, int(round(desired * 2))]), echo=False)

    async def async_write_setting(self, code: int, value: int) -> None:
        await self._async_write(code, bytes([value]), echo=True)

    async def async_write_service_date(self, when: date) -> None:
        """Zapíše datum údržby kotle jako aplikace: RD, RM (od nuly) a RR v jednom rámci."""
        await self._async_write(
            SET_SERVICE_DAY,
            bytes([when.day]),
            echo=True,
            extra=[(SET_SERVICE_MONTH, bytes([when.month - 1])), (SET_SERVICE_YEAR, bytes([when.year - 2000]))],
        )

    async def async_set_holiday(self, start: datetime, end: datetime, temperature: float) -> None:
        """Zapne dovolenou jako aplikace: 0x000E s termínem a ve stejném rámci stav s režimem 0x2d."""
        data = self._to_thermostat_time(start) + self._to_thermostat_time(end) + bytes([int(round(temperature * 2))])
        await self._async_write(ITEM_HOLIDAY, data, echo=True, extra=[self._holiday_status(MODE_HOLIDAY_ON)])

    async def async_cancel_holiday(self) -> None:
        """Vypne dovolenou; aplikace při tom pošle zpět uložený termín a stav s režimem 0x25."""
        data = self.items.get(ITEM_HOLIDAY)
        if not data or len(data) < 11:
            data = bytes([21, 2, 1, 0, 0, 21, 2, 1, 0, 0, 30])  # výchozí hodnota z termostatu
        await self._async_write(
            ITEM_HOLIDAY, bytes(data[:11]), echo=True, extra=[self._holiday_status(MODE_HOLIDAY_OFF)]
        )

    async def async_write_program(
        self,
        number: int,
        days: dict[int, list[tuple[int, float]]] | None = None,
        name: str | None = None,
        schedule_from: int | None = None,
    ) -> None:
        """Zapíše program jako aplikace: celý program jedním rámcem 000D bez obálky.

        Základem jsou data přečtená z termostatu; mění se jen zadané dny (0 = Po) a název,
        případně se převezme celý týden z programu schedule_from. Termostat zápis potvrdí
        stejnými daty (800D).
        """
        base = self.program_data.get(number)
        size = PROGRAM_DAY_SLOTS * 2
        if not base or len(base) < 1 + size * len(DAY_NAMES) + PROGRAM_NAME_LEN:
            raise WriteError(f"Program {number} ještě nebyl z termostatu načten")
        week = bytearray(base[1 : 1 + size * len(DAY_NAMES)])
        if schedule_from is not None:
            source = self.program_data.get(schedule_from)
            if not source:
                raise WriteError(f"Program {schedule_from} ještě nebyl z termostatu načten")
            week = bytearray(source[1 : 1 + size * len(DAY_NAMES)])
        for day, slots in (days or {}).items():
            week[day * size : (day + 1) * size] = encode_day(slots)
        raw_name = base[-PROGRAM_NAME_LEN:]
        if name is not None:
            raw_name = name.encode("cp1250")[:PROGRAM_NAME_LEN].ljust(PROGRAM_NAME_LEN, b"\x00")
        middle = base[1 + size * len(DAY_NAMES) : -PROGRAM_NAME_LEN]
        data = bytes([number]) + bytes(week) + middle + raw_name
        await self._async_write(ITEM_PROGRAM, data, echo=True, bare=True)

    def _holiday_status(self, mode: int) -> tuple[int, bytes]:
        # Program a nastavená teplota zůstanou, jen se přepne příznak dovolené (a režim auto).
        st = self.status
        keep = st[ST_FLAGS] & MODE_KEEP_MASK if st else 0x20
        program = st[ST_PROGRAM] if st and st[ST_PROGRAM] else 1
        desired = st[ST_DESIRED] if st and st[ST_DESIRED] else 40
        return (ITEM_STATUS, bytes([program, keep | mode, desired]))

    async def _async_write(
        self,
        item: int,
        data: bytes,
        echo: bool,
        extra: list[tuple[int, bytes]] | None = None,
        bare: bool = False,
    ) -> None:
        """Zapíše položku a počká na potvrzení; bez odpovědi to zkusí znovu.

        Nastavení termostat potvrdí stejnou hodnotou (zápis 4B54=58 → odpověď CB54=58),
        zápis stavu potvrdí novým stavem 0x8002. Položky z extra jdou ve stejném rámci.
        """
        if not self.connected:
            raise WriteError("MQTT není připojeno")
        async with self._write_lock:
            for attempt in range(1, WRITE_ATTEMPTS + 1):
                event = asyncio.Event()
                self._pending[item] = (data if echo else None, event)
                if bare:
                    self._publish_frame(build_bare_frame(item, data))
                else:
                    self._publish([(item, data), *(extra or [])])
                try:
                    await asyncio.wait_for(event.wait(), WRITE_TIMEOUT)
                except TimeoutError:
                    _LOGGER.debug("PT32 %s: zápis %04x bez potvrzení (pokus %d)", self.name, item, attempt)
                    continue
                finally:
                    self._pending.pop(item, None)
                return
        _LOGGER.warning("PT32 %s: termostat nepotvrdil zápis položky %04x", self.name, item)
        self._record_event("zapis_nepotvrzen", polozka=f"{item:04x}")
        raise WriteError(f"Termostat nepotvrdil zápis položky {item:04x}")

    def _publish(self, items: list[tuple[int, bytes]]) -> None:
        self._publish_frame(build_frame(items))

    def _publish_frame(self, frame: bytes) -> None:
        if not self.connected:
            _LOGGER.debug("PT32 %s: MQTT není připojeno, zpráva se neposílá", self.name)
            return
        payload = base64.b64encode(frame)
        if self._recorder:
            self._own.append(payload)
        self._client.publish(self._topic_in, payload)

    def _record_event(self, event: str, **extra: str) -> None:
        """Zapíše událost do záznamu; volá se ze smyčky HA, soubor se zapisuje v executoru."""
        if self._recorder:
            self.hass.async_add_executor_job(partial(self._recorder.write, "udalost", udalost=event, **extra))

    # Zpětná volání paho běží v jeho vlákně; stav se předává do smyčky HA.
    def _on_connect(self, client, userdata, flags, reason_code, properties) -> None:
        if reason_code.is_failure:
            _LOGGER.warning("PT32 %s: MQTT odmítlo připojení: %s", self.name, reason_code)
            return
        client.subscribe(self._topic_out)
        if self._recorder:
            # Při záznamu se odebírají i příkazy (aplikace i vlastní), aby byl vidět celý dialog.
            client.subscribe(self._topic_in)
            self._recorder.write("udalost", udalost="pripojeno")
        self.hass.loop.call_soon_threadsafe(self._set_connected, True)
        self.hass.loop.call_soon_threadsafe(lambda: self.hass.async_create_task(self._after_connect()))

    def _on_disconnect(self, client, userdata, flags, reason_code, properties) -> None:
        _LOGGER.info("PT32 %s: MQTT odpojeno (%s), připojuji znovu", self.name, reason_code)
        if self._recorder:
            self._recorder.write("udalost", udalost="odpojeno", duvod=str(reason_code))
        self.hass.loop.call_soon_threadsafe(self._set_connected, False)

    def _on_message(self, client, userdata, msg) -> None:
        try:
            frame = base64.b64decode(msg.payload, validate=True)
        except ValueError:
            return
        if msg.topic == self._topic_in:
            # Příkaz do termostatu (odebírá se jen při záznamu): vlastní, nebo z aplikace.
            if self._recorder:
                own = msg.payload in self._own
                if own:
                    self._own.remove(msg.payload)
                self._recorder.write("ha" if own else "aplikace", frame)
            return
        if self._recorder:
            self._recorder.write("termostat", frame)
        items = parse_frame(frame)
        if items:
            self.hass.loop.call_soon_threadsafe(self._update, items)

    async def _after_connect(self) -> None:
        await asyncio.sleep(1)
        self.request_state()
        await asyncio.sleep(1)
        self.request_boiler_hours()
        await asyncio.sleep(1)
        self.request_settings()
        await asyncio.sleep(1)
        self.sync_clock()
        await asyncio.sleep(1)
        await self.async_request_network()
        await asyncio.sleep(1)
        await self.async_request_programs()

    @callback
    def _set_connected(self, value: bool) -> None:
        self.connected = value
        self.notify()

    @callback
    def _update(self, items: dict[int, bytes]) -> None:
        self.last_seen = dt_util.utcnow()
        if ITEM_CLOCK in items:
            self.clock_received = self.last_seen
        for item, data in items.items():
            pending = self._pending.get(item)
            if pending and (pending[0] is None or pending[0] == data):
                pending[1].set()
        program = items.pop(ITEM_PROGRAM, None)
        if program and len(program) > PROGRAM_NAME_LEN:
            # Data programu: [číslo][týdenní rozvrh…][název 16 B, doplněný nulami nebo mezerami].
            name = program[-PROGRAM_NAME_LEN:].split(b"\x00")[0].decode("cp1250", "replace").strip()
            self.programs[program[0]] = name or f"Program {program[0]:03d}"
            self.schedules[program[0]] = decode_schedule(program[1:-PROGRAM_NAME_LEN])
            self.program_data[program[0]] = program
        if guard := items.get(SET_TEMP_GUARD):
            if len(guard) == 1 and guard[0]:
                self.temp_guard_last = guard[0]
        self.items.update(items)
        self.notify()

    @callback
    def notify(self) -> None:
        for listener in list(self._listeners):
            listener()
