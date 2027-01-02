import asyncio, sys
sys.path.insert(0, ".")
from custom_components.eob_pt32.switch import PT32TempGuardSwitch
from custom_components.eob_pt32.number import NUMBERS, PT32Number
from custom_components.eob_pt32.select import PT32RegulationSelect
from custom_components.eob_pt32.hub import PT32Hub, parse_frame
from custom_components.eob_pt32.zaznam import describe_frame

class Hub:
    online = True
    def __init__(self, s): self.s = s; self.w = []; self.temp_guard_last = 0x1E; self.n = 0
    def setting(self, c): return self.s.get(c)
    async def async_write_setting(self, c, v): self.w.append((c, v)); self.s[c] = v
    def notify(self): self.n += 1
    def request_settings(self): self.w.append("reload")

async def guard(coro): await coro
def mk(cls, hub, desc=None):
    e = cls.__new__(cls); e._hub = hub; e._async_guard = guard
    if desc: e.entity_description = desc
    return e

async def main():
    hub = Hub({0x5443: 0, 0x4452: 0x48})
    sw = mk(PT32TempGuardSwitch, hub)
    num = mk(PT32Number, hub, next(d for d in NUMBERS if d.key == "temp_guard_limit"))
    sel = mk(PT32RegulationSelect, hub)
    assert sw.is_on is False and num.native_value == 15.0
    await num.async_set_native_value(12.5)          # vypnuto: jen zapamatovat
    assert hub.w == [] and hub.temp_guard_last == 25 and num.native_value == 12.5
    await sw.async_turn_on(); assert hub.w == [(0x5443, 25)] and sw.is_on
    await num.async_set_native_value(16); assert hub.w[-1] == (0x5443, 32)
    await sw.async_turn_off(); assert hub.w[-1] == (0x5443, 0) and sw.is_on is False
    assert sel.current_option == "hysteresis"
    await sel.async_select_option("pid"); assert hub.w[-2:] == [(0x4452, 0x44), "reload"], hub.w
    await sel.async_select_option("pi"); assert hub.w[-2] == (0x4452, 0x50)
    await sel.async_select_option("hysteresis"); assert hub.w[-2] == (0x4452, 0x48)
    hub.s[0x4452] = 0x58; assert sel.current_option is None
asyncio.run(main())
# hub si zapamatuje poslední nenulovou mez z odpovědi termostatu
h = PT32Hub.__new__(PT32Hub); h.items = {}; h._pending = {}; h._listeners = []; h.temp_guard_last = 0x1E
h.programs = {}; h.schedules = {}; h.program_data = {}
import homeassistant.util.dt as dt
h._update({0x5443: b"\x24"}); assert h.temp_guard_last == 0x24
h._update({0x5443: b"\x00"}); assert h.temp_guard_last == 0x24
# heslo servisního režimu (0x003C) se do záznamu nezapíše
d = describe_frame(bytes.fromhex("7fff4008003c000401020304"))
assert d["polozky"] == [["003c", "skryto"]], d
d = describe_frame(bytes.fromhex("003c000401020304"))
assert d == {"hlavicka": "003c", "data": "skryto"}, d
d = describe_frame(bytes.fromhex("002e000401020304"))
assert d["data"] == "skryto", d
print("OK service")
