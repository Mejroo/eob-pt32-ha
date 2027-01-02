import asyncio, sys
from datetime import datetime
from unittest import mock
sys.path.insert(0, ".")
from custom_components.eob_pt32 import hub as hubmod
from custom_components.eob_pt32.hub import PT32Hub, decode_schedule
from custom_components.eob_pt32.climate import PT32Climate
from homeassistant.components.climate import HVACMode

day = bytes([0x00, 40, 0x28, 42, 0x98, 40]) + bytes([0x98, 40]) * 3  # 0:00 20, 5:00 21, 19:00 20
week = day * 7
h = PT32Hub.__new__(PT32Hub)
h.schedules = {1: decode_schedule(week)}
h.items = {}
h.clock_received = None
type(h).status = property(lambda s: bytes([21, 0, 1, 1, 1, 36, 0, 0xa0, 0, 9]))
def at(y, mo, d, hh, mm):
    return mock.patch.object(hubmod.dt_util, "now", return_value=datetime(y, mo, d, hh, mm))
with at(2026, 12, 19, 12, 0): assert h.scheduled_temperature() == 21.0
with at(2026, 12, 19, 4, 59): assert h.scheduled_temperature() == 20.0
with at(2026, 12, 19, 19, 0): assert h.scheduled_temperature() == 20.0
h.schedules = {}
assert h.scheduled_temperature() is None

class Hub:
    status = bytes([21, 0, 1, 1, 0, 36, 0, 0x20, 0, 9])
    def __init__(self, t): self.t = t; self.writes = []
    def scheduled_temperature(self): return self.t
    async def async_write_status(self, program, mode, temp): self.writes.append((program, mode, temp))
async def main():
    for t, exp in [(21.0, 21.0), (None, 18.0)]:
        c = PT32Climate.__new__(PT32Climate); c._hub = Hub(t)
        async def guard(coro): await coro
        c._async_guard = guard
        await c.async_set_hvac_mode(HVACMode.AUTO)
        assert c._hub.writes == [(1, 0x21, exp)], c._hub.writes
    c._hub = Hub(21.0)
    await c.async_set_hvac_mode(HVACMode.HEAT)
    assert c._hub.writes == [(1, 0x20, 18.0)]
    print("OK auto return")
asyncio.run(main())
