"""Zwift Ride controller emulator, Linux/BlueZ backend (Raspberry Pi). See zwift_protocol.py."""
from __future__ import annotations

import logging

from bluez_peripheral.advert import Advertisement
from bluez_peripheral.agent import NoIoAgent
from bluez_peripheral.gatt.characteristic import CharacteristicFlags as CF
from bluez_peripheral.gatt.characteristic import characteristic
from bluez_peripheral.gatt.service import Service
from bluez_peripheral.util import Adapter, get_message_bus

from zwift_protocol import (ASYNC, IDLE_FRAME, RIDE_LEFT_SIDE, RIDE_ON, SYNC_RX, SYNC_TX,
                            ZWIFT_COMPANY_ID, ZWIFT_SERVICE, ZwiftRideProtocol)

log = logging.getLogger("zwift")


class ZwiftRideService(Service):
    def __init__(self) -> None:
        super().__init__(ZWIFT_SERVICE, True)
        self.protocol = ZwiftRideProtocol(self.async_char.changed, self.sync_tx.changed)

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
        self.protocol.on_write(bytes(value))


class ZwiftRideEmulator:
    def __init__(self, name: str = "KICKR BIKE PRO 1337", manufacturer_data: bool = False, **_):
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
        advert = Advertisement(self.name, ["FC82"], 0x03C0, 0, manufacturerData=mfr)
        await advert.register(bus, adapter)
        log.info("Advertising as '%s' (FC82). Pick it as Controller in Zwift.", self.name)

    async def press(self, mask: int, hold: float = 0.1) -> None:
        await self.service.protocol.press(mask, hold)
