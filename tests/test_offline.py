"""Offline checks that need no Bluetooth: python tests/test_offline.py"""
import pathlib, sys, types

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))  # repo root

try:
    import bleak  # noqa: F401
except ImportError:  # stub so the decoder can be tested without bleak installed
    for m in ("bleak", "bleak.backends", "bleak.backends.device", "bleak.backends.scanner"):
        sys.modules[m] = types.ModuleType(m)
    sys.modules["bleak"].BleakClient = sys.modules["bleak"].BleakScanner = object
    sys.modules["bleak.backends.device"].BLEDevice = object
    sys.modules["bleak.backends.scanner"].AdvertisementData = object

import asyncio

from di2 import DflyDecoder
from zwift.protocol import IDLE_FRAME, RIDE_ON, SHIFT_DOWN, SHIFT_UP, ZwiftRideProtocol, keypad_frame

d = DflyDecoder()
assert d.feed(bytes([0x00, 0x13, 0xF0, 0xF0, 0xF0])) == []          # baseline
ev = d.feed(bytes([0x01, 0x14, 0xF0, 0xF0, 0xF0]))                   # BikeControl test vector
assert len(ev) == 1 and ev[0].channel == 1 and ev[0].kind == "short", ev
ev = d.feed(bytes([0x02, 0x14, 0x45, 0xF0, 0xF0]))
assert [(e.channel, e.kind) for e in ev] == [(2, "double")], ev
ev = d.feed(bytes([0x03, 0x22, 0x45, 0xF0, 0xF0]))                   # from a real log
assert [(e.channel, e.kind) for e in ev] == [(1, "long")], ev
ev = d.feed(bytes([0x04, 0x03, 0x45, 0xF0, 0xF0]))
assert [(e.channel, e.kind) for e in ev] == [(1, "release")], ev

assert keypad_frame(0) == bytes.fromhex("2308ffffffff0f")
assert keypad_frame(SHIFT_UP) == bytes.fromhex("2308ffdfffff0f")      # 0x1000 right shift-up
assert keypad_frame(SHIFT_DOWN) == bytes.fromhex("2308fffdffff0f")    # 0x100 left shift-up


async def protocol_test():
    sent_async, sent_tx = [], []
    p = ZwiftRideProtocol(sent_async.append, sent_tx.append)
    await p.press(SHIFT_UP)                       # before handshake: ignored
    assert sent_async == []
    p.on_write(RIDE_ON)
    assert sent_tx == [RIDE_ON] and p.handshake_done.is_set()
    await p.press(SHIFT_UP, hold=0)
    assert sent_async == [keypad_frame(SHIFT_UP), IDLE_FRAME]

asyncio.run(protocol_test())
print("all offline tests passed")
