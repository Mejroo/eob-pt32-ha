import asyncio, sys, zoneinfo
from datetime import datetime, timedelta
sys.path.insert(0, ".")
from homeassistant.util import dt as dt_util
dt_util.set_default_time_zone(zoneinfo.ZoneInfo("Europe/Prague"))
from custom_components.eob_pt32 import climate, binary_sensor, const  # importy
from custom_components.eob_pt32.hub import PT32Hub, parse_frame, build_frame
import yaml; yaml.safe_load(open("custom_components/eob_pt32/services.yaml"))

class H: loop=None
hub = PT32Hub(H(), {"deviceId": 1, "uniqueIdentifier": 1, "mqttPass": "x"})
# stav a hodiny ze záznamu: termostat 20:05:35 při 19:05:35 SEČ
hub.items[const.ITEM_STATUS] = bytes.fromhex("15000001012a00a00009")
hub.items[const.ITEM_CLOCK] = bytes.fromhex("1a0c11140535")
hub.clock_received = datetime(2026,12,17,18,5,35,tzinfo=dt_util.UTC)
assert hub.clock_offset == 60, hub.clock_offset
start = datetime(2026,12,24,8,0, tzinfo=dt_util.get_default_time_zone())
end = datetime(2026,12,27,18,30)  # naivní = místní
assert hub._to_thermostat_time(start) == bytes([26,12,24,9,0]), hub._to_thermostat_time(start).hex()
assert hub._to_thermostat_time(end) == bytes([26,12,27,19,30])
# zpětné čtení z dat aplikace
hub.items[const.ITEM_HOLIDAY] = bytes.fromhex("1a0c1111001a0c1112001e")
h = hub.holiday
assert h["start"].hour == 16 and h["end"].hour == 17 and h["temperature"] == 15 and h["active"] is False, h
hub.items[const.ITEM_STATUS] = bytes.fromhex("15000001012a00a10009")
assert hub.holiday["active"] is True
assert hub._holiday_status(const.MODE_HOLIDAY_ON) == (2, bytes.fromhex("012d2a"))
assert hub._holiday_status(const.MODE_HOLIDAY_OFF) == (2, bytes.fromhex("01252a"))

async def main():
    sent = []
    hub.connected = True
    def pub(items):
        sent.append(items)
        # termostat potvrdí 0x800E stejnými daty
        asyncio.get_running_loop().call_soon(lambda: hub._update_test(items))
    hub._publish = pub
    def upd(items):
        for item, data in items:
            p = hub._pending.get(item)
            if p and (p[0] is None or p[0] == data):
                p[1].set()
    hub._update_test = upd
    await hub.async_set_holiday(start, end, 15)
    assert sent[-1] == [(0x000E, bytes([26,12,24,9,0,26,12,27,19,30,30])), (2, bytes.fromhex("012d2a"))], sent[-1]
    await hub.async_cancel_holiday()
    assert sent[-1] == [(0x000E, bytes.fromhex("1a0c1111001a0c1112001e")), (2, bytes.fromhex("01252a"))], sent[-1]
    # rámec jako z aplikace
    assert build_frame(sent[-1]).hex() == "7fff0016000e000b1a0c1111001a0c1112001e00020003" + "01252a", build_frame(sent[-1]).hex()
asyncio.run(main())
print("OK")
