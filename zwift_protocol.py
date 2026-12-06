"""Zwift Ride / Click v2 controller protocol, independent of the Bluetooth stack.

Unencrypted protocol (see makinolo.com "Zwift Ride protocol" and BikeControl gpl3):
  advertise      16-bit service FC82
  GATT service   00000001-19CA-4651-86E5-FA29DCDD09D1
     0002 ASYNC   notify      -> button frames
     0003 SYNC_RX write w/o r -> Zwift writes "RideOn"
     0004 SYNC_TX read+indic. -> we answer "RideOn"
  button frame   0x23 + protobuf{ field1 varint = ~buttonMask & 0xFFFFFFFF }  (active low)
  idle/keepalive 23 08 FF FF FF FF 0F

Backends: zwift_ride.py (Linux/BlueZ, the Pi) and zwift_ride_win.py (Windows/WinRT).
"""
from __future__ import annotations

import asyncio
import logging
from typing import Callable

log = logging.getLogger("zwift")

ZWIFT_SERVICE = "00000001-19ca-4651-86e5-fa29dcdd09d1"
ASYNC = "00000002-19ca-4651-86e5-fa29dcdd09d1"
SYNC_RX = "00000003-19ca-4651-86e5-fa29dcdd09d1"
SYNC_TX = "00000004-19ca-4651-86e5-fa29dcdd09d1"
RIDE_ADVERT_UUID = "0000fc82-0000-1000-8000-00805f9b34fb"
ZWIFT_COMPANY_ID = 0x094A
RIDE_LEFT_SIDE = 0x08

RIDE_ON = b"RideOn"
OP_RIDE_KEYPAD = 0x23

# RideButtonMask (BikeControl zwift_ride.dart / RideBridge README)
BTN = {
    "left": 0x1, "up": 0x2, "right": 0x4, "down": 0x8,
    "a": 0x10, "b": 0x20, "y": 0x40, "z": 0x80,
    "shift_up_l": 0x100, "shift_dn_l": 0x200, "powerup_l": 0x400, "onoff_l": 0x800,
    "shift_up_r": 0x1000, "shift_dn_r": 0x2000, "powerup_r": 0x4000, "onoff_r": 0x8000,
}
# What BikeControl sends for virtual shifting in Zwift:
SHIFT_UP = BTN["shift_up_r"]
SHIFT_DOWN = BTN["shift_up_l"]


def _varint(n: int) -> bytes:
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def keypad_frame(pressed_mask: int = 0) -> bytes:
    """0x23 + protobuf field 1 (tag 0x08) = inverted button map."""
    return bytes([OP_RIDE_KEYPAD, 0x08]) + _varint((~pressed_mask) & 0xFFFFFFFF)


IDLE_FRAME = keypad_frame(0)
assert IDLE_FRAME == bytes.fromhex("2308ffffffff0f")


class ZwiftRideProtocol:
    """Handshake, keep-alive and button presses.

    send_async(frame) must notify on the ASYNC characteristic,
    send_tx(frame) must indicate on the SYNC_TX characteristic.
    Both are plain (non-async) callables; on_write must run in the asyncio loop.
    """

    def __init__(self, send_async: Callable[[bytes], None], send_tx: Callable[[bytes], None]):
        self._send_async = send_async
        self._send_tx = send_tx
        self.handshake_done = asyncio.Event()
        self._keepalive_task: asyncio.Task | None = None

    def on_write(self, value: bytes) -> None:
        log.info("Zwift wrote %s", value.hex(" "))
        if value.startswith(RIDE_ON):
            self._send_tx(RIDE_ON)
            self.handshake_done.set()
            log.info("RideOn handshake done -> Zwift should now list the controller")
            if self._keepalive_task is None:
                self._keepalive_task = asyncio.get_running_loop().create_task(self._keepalive())
        # Other requests (e.g. 00 08 00 = device info) are only logged for now.

    async def _keepalive(self) -> None:
        while True:
            await asyncio.sleep(5)
            self._send_async(IDLE_FRAME)

    async def press(self, mask: int, hold: float = 0.1) -> None:
        if not self.handshake_done.is_set():
            log.warning("Press ignored: Zwift has not done the RideOn handshake yet")
            return
        log.info("-> Zwift %s", keypad_frame(mask).hex(" "))
        self._send_async(keypad_frame(mask))
        await asyncio.sleep(hold)
        self._send_async(IDLE_FRAME)
