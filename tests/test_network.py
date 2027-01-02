import sys, asyncio; sys.path.insert(0, ".")
from unittest.mock import MagicMock
from custom_components.eob_pt32.hub import parse_frame, PT32Hub, build_bare_frame
items = {}
for f in ["b7224006a1b2c3d4e5f6", "b781400d" + b"Sit Domov 2.4".hex(), "b77f40020fa0", "b7164028" + b"192.168.10.20,255.255.255.0,192.168.10.1".hex()]:
    p = parse_frame(bytes.fromhex(f)); assert len(p) == 1, (f, p); items.update(p)
assert parse_frame(bytes.fromhex("800d4002aabb")) == {0x000D: bytes.fromhex("aabb")}
hub = PT32Hub.__new__(PT32Hub); hub.items = items
n = hub.network; print(n)
assert n == {"mac": "A1:B2:C3:D4:E5:F6", "ip": "192.168.10.20", "port": 4000, "ssid": "Sit Domov 2.4", "netmask": "255.255.255.0", "gateway": "192.168.10.1"}
hub.items = {}; assert hub.network == {}
sent = []
hub._publish_frame = sent.append
asyncio.run(hub.async_request_network())
assert [s.hex() for s in sent] == ["37220000", "b7810000", "b77f0000", "37160000"], sent
print("OK network")
