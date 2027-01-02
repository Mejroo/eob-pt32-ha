import asyncio, sys
from datetime import date
sys.path.insert(0, ".")
from custom_components.eob_pt32 import hub as hubmod
from custom_components.eob_pt32.hub import PT32Hub, build_frame, parse_frame
from custom_components.eob_pt32.switch import SWITCHES, PT32Switch
from custom_components.eob_pt32.number import NUMBERS, PT32Number
from custom_components.eob_pt32.date import PT32ServiceDate
from homeassistant.exceptions import ServiceValidationError

# Rámec zápisu data údržby musí odpovídat aplikaci: 5244=0f, 524d=05, 5252=1a
calls = []
async def fake_write(self, item, data, echo, extra=None, bare=False):
    calls.append(build_frame([(item, data), *(extra or [])]))
PT32Hub._async_write = fake_write
h = PT32Hub.__new__(PT32Hub)
asyncio.run(h.async_write_service_date(date(2026, 6, 15)))
assert calls[-1] == build_frame([(0x5244, b"\x0f"), (0x524D, b"\x05"), (0x5252, b"\x1a")]), calls[-1].hex()

class Hub:
    online = True
    def __init__(self, s): self.s = s; self.w = []
    def setting(self, c): return self.s.get(c)
    async def async_write_setting(self, c, v): self.w.append((c, v))
    async def async_write_service_date(self, d): self.w.append(("date", d))

async def guard(coro): await coro
def mk(cls, hub, desc=None):
    e = cls.__new__(cls); e._hub = hub; e._async_guard = guard
    if desc: e.entity_description = desc
    return e

async def main():
    hub = Hub({0x4C4B: 0x4E, 0x505A: 0, 0x4C53: 0x4E, 0x4D49: 0x14, 0x4D58: 0x32, 0x5252: 0x1a, 0x524D: 5, 0x5244: 14})
    sw = {d.key: mk(PT32Switch, hub, d) for d in SWITCHES}
    assert [sw[k].is_on for k in ("key_lock", "early_start", "even_odd_week")] == [False, False, False]
    await sw["early_start"].async_turn_on(); await sw["even_odd_week"].async_turn_on(); await sw["key_lock"].async_turn_off()
    assert hub.w == [(0x505A, 1), (0x4C53, 0x41), (0x4C4B, 0x4E)], hub.w
    nums = {d.key: mk(PT32Number, hub, d) for d in NUMBERS}
    assert nums["temp_min"].native_value == 10.0 and nums["temp_max"].native_value == 25.0
    hub.w.clear()
    await nums["temp_max"].async_set_native_value(23.5); await nums["temp_min"].async_set_native_value(8.0)
    assert hub.w == [(0x4D58, 0x2F), (0x4D49, 0x10)], hub.w
    for k, v in (("temp_min", 25.0), ("temp_max", 10.0)):
        try: await nums[k].async_set_native_value(v); raise AssertionError(k)
        except ServiceValidationError: pass
    d = mk(PT32ServiceDate, hub)
    assert d.native_value == date(2026, 6, 14)
    await d.async_set_value(date(2027, 1, 31)); assert hub.w[-1] == ("date", date(2027, 1, 31))
    print("OK settings")
asyncio.run(main())
