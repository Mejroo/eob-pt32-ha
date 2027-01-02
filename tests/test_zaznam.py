import sys; sys.path.insert(0, ".")
from custom_components.eob_pt32.zaznam import describe_frame
f = bytes.fromhex("b7dd0014") + b"MojeSit_12" + b"\x00\x01"
d = describe_frame(f); print(d)
assert d["data"] == "b7dd0014[text:10]0001"
assert describe_frame(bytes.fromhex("800d4002aabb"))["data"] == "800d4002aabb"
assert describe_frame(bytes.fromhex("b7224006a1b2c3d4e5f6")) == {"hlavicka": "b722", "data": "[data:6]"}
assert describe_frame(bytes.fromhex("b781400d") + b"192.168.10.20")["data"] == "[data:13]"
assert describe_frame(bytes.fromhex("37220000"))["data"] == "[data:0]"
print("OK zaznam")
