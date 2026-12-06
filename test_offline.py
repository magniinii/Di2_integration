"""Offline checks that need no Bluetooth: python test_offline.py"""
import sys, types

try:
    import bleak  # noqa: F401
except ImportError:  # stub so the decoder can be tested without bleak installed
    for m in ("bleak", "bleak.backends", "bleak.backends.device", "bleak.backends.scanner"):
        sys.modules[m] = types.ModuleType(m)
    sys.modules["bleak"].BleakClient = sys.modules["bleak"].BleakScanner = object
    sys.modules["bleak.backends.device"].BLEDevice = object
    sys.modules["bleak.backends.scanner"].AdvertisementData = object

from di2 import DflyDecoder


def keypad_frame(mask):  # copy of zwift_ride.keypad_frame (that module needs BlueZ to import)
    n, out = (~mask) & 0xFFFFFFFF, bytearray([0x23, 0x08])
    while True:
        b, n = n & 0x7F, n >> 7
        out.append(b | 0x80 if n else b)
        if not n:
            return bytes(out)


d = DflyDecoder()
assert d.feed(bytes([0x00, 0x13, 0xF0, 0xF0, 0xF0])) == []          # baseline
ev = d.feed(bytes([0x01, 0x14, 0xF0, 0xF0, 0xF0]))                   # BikeControl test vector
assert len(ev) == 1 and ev[0].channel == 1 and ev[0].kind == "short", ev
ev = d.feed(bytes([0x02, 0x14, 0x45, 0xF0, 0xF0]))
assert [(e.channel, e.kind) for e in ev] == [(2, "double")], ev

assert keypad_frame(0) == bytes.fromhex("2308ffffffff0f")
assert keypad_frame(0x1000) == bytes.fromhex("2308ffdfffff0f")      # shift up (right)
assert keypad_frame(0x100) == bytes.fromhex("2308fffdffff0f")       # shift down (left)
print("all offline tests passed")
