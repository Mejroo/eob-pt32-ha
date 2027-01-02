import asyncio, sys
sys.path.insert(0, ".")
from custom_components.eob_pt32 import hub as H
from custom_components.eob_pt32.const import ITEM_PROGRAM

APP = bytes.fromhex("000d006609402ea824a824a824a824a824402ea824a824a824a824a824402ea824a824a824a824a824402ea824a824a824a824a824402ea824a824a824a824a824402ea824a824a824a824a824402ea824a824a824a824a8240050726f6772616d203030390000000000")
ECHO = bytes.fromhex("800d4066" + APP.hex()[8:])
data = APP[4:]
assert len(data) == 0x66

# parse bare echo
items = H.parse_frame(ECHO)
assert items == {ITEM_PROGRAM: data}, items
assert H.build_bare_frame(ITEM_PROGRAM, data) == APP

class FakeHub(H.PT32Hub):
    def __init__(self):
        self.program_data = {9: data, 1: bytes([1]) + bytes.fromhex("0028302a4028802aa028a028")*7 + b"\x00" + b"Program 001".ljust(16, b"\x00")}
        self.sent = []
    async def _async_write(self, item, d, echo, extra=None, bare=False):
        self.sent.append((item, d, echo, bare))

async def main():
    h = FakeHub()
    # no change -> identical to app frame
    await h.async_write_program(9)
    assert h.sent[-1] == (ITEM_PROGRAM, data, True, True)
    # rename like the app did
    await h.async_write_program(9, name="Test 009")
    assert h.sent[-1][1][-16:] == b"Test 009".ljust(16, b"\x00")
    assert h.sent[-1][1][:-16] == data[:-16]
    # Monday 09:00 23, 21:00 18
    await h.async_write_program(9, days={0: [(9*60, 23.0), (21*60, 18.0)]})
    d = h.sent[-1][1]
    assert d[1:13].hex() == "482ea824a824a824a824a824", d[1:13].hex()
    assert d[13:] == data[13:]
    # 6 slots + 15-min
    await h.async_write_program(9, days={6: [(0,20),(5*60+15,21),(8*60,19),(14*60+30,21),(19*60,20.5),(22*60+45,18)]})
    assert h.sent[-1][1][73:85].hex() == "0028" + "2a2a" + "4026" + "742a" + "9829" + "b624", h.sent[-1][1][73:85].hex()
    # copy 1 -> 9 keeps name
    await h.async_write_program(9, schedule_from=1)
    d = h.sent[-1][1]
    assert d[1:85] == h.program_data[1][1:85] and d[-16:] == data[-16:] and d[0] == 9
    print("OK")
asyncio.run(main())
