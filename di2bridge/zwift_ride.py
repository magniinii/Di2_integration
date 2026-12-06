"""Emulate a Zwift Ride / Click v2 style controller as a BLE peripheral (Linux/BlueZ only).

Protocol (unencrypted, see makinolo.com "Zwift Ride protocol" and BikeControl gpl3):
  advertise      16-bit service FC82 (+ optional manufacturer data 0x094A)
  GATT service   00000001-19CA-4651-86E5-FA29DCDD09D1
     0002 ASYNC   notify      -> button frames
     0003 SYNC_RX write w/o r -> Zwift writes "RideOn"
     0004 SYNC_TX read+indic. -> we answer "RideOn"
  button frame   0x23 + protobuf{ field1 varint = ~buttonMask & 0xFFFFFFFF }  (active low)
  idle/keepalive 23 08 FF FF FF FF 0F
"""
from __future__ import annotations

import asyncio
import logging

from bluez_peripheral.advert import Advertisement
from bluez_peripheral.agent import NoIoAgent
from bluez_peripheral.gatt.characteristic import CharacteristicFlags as CF
from bluez_peripheral.gatt.characteristic import characteristic
from bluez_peripheral.gatt.service import Service
from bluez_peripheral.util import Adapter, get_message_bus

log = logging.getLogger("zwift")

ZWIFT_SERVICE = "00000001-19CA-4651-86E5-FA29DCDD09D1"
ASYNC = "00000002-19CA-4651-86E5-FA29DCDD09D1"
SYNC_RX = "00000003-19CA-4651-86E5-FA29DCDD09D1"
SYNC_TX = "00000004-19CA-4651-86E5-FA29DCDD09D1"
RIDE_ADVERT_UUID = "FC82"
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


class ZwiftRideService(Service):
    def __init__(self) -> None:
        super().__init__(ZWIFT_SERVICE, True)
        self.handshake_done = asyncio.Event()

    @characteristic(ASYNC, CF.NOTIFY)
    def async_char(self, options):
        return IDLE_FRAME

    @characteristic(SYNC_TX, CF.READ | CF.INDICATE)
    def sync_tx(self, options):
        return RIDE_ON

    @characteristic(SYNC_RX, CF.WRITE_WITHOUT_RESPONSE | CF.WRITE)
    def sync_rx(self, options):
        return b""

    @sync_rx.setter
    def sync_rx_write(self, value, options):
        value = bytes(value)
        log.info("Zwift wrote %s", value.hex(" "))
        if value.startswith(RIDE_ON):
            self.sync_tx.changed(RIDE_ON)
            self.handshake_done.set()
            log.info("RideOn handshake done -> Zwift should now list the controller")
        # Other requests (e.g. 00 08 00 = device info) are only logged for now.

    def send(self, frame: bytes) -> None:
        self.async_char.changed(frame)


class ZwiftRideEmulator:
    def __init__(self, name: str = "KICKR BIKE PRO 1337", manufacturer_data: bool = False):
        self.name = name
        self.manufacturer_data = manufacturer_data
        self.service = ZwiftRideService()

    async def start(self) -> None:
        bus = await get_message_bus()
        await self.service.register(bus)
        await NoIoAgent().register(bus)
        adapter = await Adapter.get_first(bus)
        mfr = {ZWIFT_COMPANY_ID: bytes([RIDE_LEFT_SIDE, 0x13, 0x37])} if self.manufacturer_data else {}
        # timeout 0: keep advertising (BlueZ); re-run if your BlueZ version stops anyway.
        advert = Advertisement(self.name, [RIDE_ADVERT_UUID], 0x03C0, 0, manufacturerData=mfr)
        await advert.register(bus, adapter)
        log.info("Advertising as '%s' (FC82). Pick it as Controller in Zwift.", self.name)
        asyncio.create_task(self._keepalive())

    async def _keepalive(self) -> None:
        while True:
            await asyncio.sleep(5)
            if self.service.handshake_done.is_set():
                self.service.send(IDLE_FRAME)

    async def press(self, mask: int, hold: float = 0.1) -> None:
        if not self.service.handshake_done.is_set():
            log.warning("Press ignored: Zwift has not done the RideOn handshake yet")
            return
        self.service.send(keypad_frame(mask))
        await asyncio.sleep(hold)
        self.service.send(IDLE_FRAME)
