import asyncio, sys
sys.path.insert(0, ".")
from custom_components.eob_pt32.climate import PT32Climate
from homeassistant.exceptions import ServiceValidationError

class Hub:
    program_data = {9: b"x", 8: b"y"}
    def __init__(self): self.calls = []
    def setting(self, code): return None
    async def async_write_program(self, number, **kw): self.calls.append((number, kw))

async def main():
    c = PT32Climate.__new__(PT32Climate)
    c._hub = Hub()
    async def guard(coro): await coro
    c._async_guard = guard
    for days, exp in [(["all"], list(range(7))), (["workdays"], [0,1,2,3,4]), (["weekend", "mon"], [0,5,6]), (["tue"], [1])]:
        await c.async_set_program_day(9, days, "08:00 23, 21:00 18")
        n, kw = c._hub.calls[-1]
        assert sorted(kw["days"]) == exp, (days, kw)
        assert kw["days"][exp[0]] == [(480, 23.0), (1260, 18.0)]
    await c.async_set_program_day(9, ["mon"], [{"time": "05:15", "temperature": "20,5"}])
    assert c._hub.calls[-1][1]["days"][0] == [(315, 20.5)]
    for bad in ["08:10 23", "08:00 50", "21:00 18, 08:00 23", "", "1:00 20,2:00 20,3:00 20,4:00 20,5:00 20,6:00 20,7:00 20"]:
        try:
            await c.async_set_program_day(9, ["mon"], bad); raise AssertionError(bad)
        except ServiceValidationError: pass
    try:
        await c.async_set_program_day(5, ["mon"], "08:00 20"); raise AssertionError("missing program")
    except ServiceValidationError: pass
    for bad in ["", "x"*17, "日本"]:
        try:
            await c.async_rename_program(9, bad); raise AssertionError(bad)
        except ServiceValidationError: pass
    await c.async_rename_program(9, "Zkouška HA")
    await c.async_copy_program(8, 9)
    assert c._hub.calls[-1] == (9, {"schedule_from": 8})
    print("OK climate")
asyncio.run(main())
