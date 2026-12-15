"""Zwift Ride controller emulator, Linux/BlueZ backend (Raspberry Pi). See zwift_protocol.py."""
from __future__ import annotations

import logging

from bluez_peripheral.advert import Advertisement
from bluez_peripheral.agent import NoIoAgent
from bluez_peripheral.gatt.characteristic import CharacteristicFlags as CF
from bluez_peripheral.gatt.characteristic import characteristic
from bluez_peripheral.gatt.service import Service, ServiceCollection
from bluez_peripheral.util import Adapter, get_message_bus

from zwift_protocol import (ASYNC, IDLE_FRAME, RIDE_LEFT_SIDE, RIDE_ON, SYNC_RX, SYNC_TX,
                            ZWIFT_COMPANY_ID, ZWIFT_SERVICE, ZwiftRideProtocol)

log = logging.getLogger("zwift")


async def get_adapter(bus, name: str = "hci0") -> Adapter:
    """Pick the adapter by name. bluez-peripheral's Adapter.get_first() treats every
    node under /org/bluez as an adapter and crashes on BlueZ 5.8x, which also
    exposes /org/bluez/test."""
    path = f"/org/bluez/{name}"
    introspection = await bus.introspect("org.bluez", path)
    return Adapter(bus.get_proxy_object("org.bluez", path, introspection))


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


class DeviceInfoService(Service):
    """Standard Device Information (180A), as BikeControl's emulator also exposes."""

    def __init__(self) -> None:
        super().__init__("180A", True)

    @characteristic("2A29", CF.READ)
    def manufacturer(self, options):
        return b"Di2Bridge"

    @characteristic("2A25", CF.READ)
    def serial(self, options):
        return b"09-D12B00000001"

    @characteristic("2A27", CF.READ)
    def hardware_rev(self, options):
        return b"A.0"

    @characteristic("2A26", CF.READ)
    def firmware_rev(self, options):
        return b"1.0.0"


class BatteryService(Service):
    """Standard Battery service (180F), always 100 %."""

    def __init__(self) -> None:
        super().__init__("180F", True)

    @characteristic("2A19", CF.READ | CF.NOTIFY)
    def level(self, options):
        return bytes([100])


APPEARANCE_CYCLING = 0x0480  # Bluetooth appearance "Generic Cycling"
ADVERT_PATH = "/com/spacecheese/bluez_peripheral/advert0"


class ZwiftRideEmulator:
    def __init__(self, name: str = "KICKR BIKE PRO 1337", manufacturer_data: bool = False,
                 device_type: int = RIDE_LEFT_SIDE, **_):
        self.name = name
        self.manufacturer_data = manufacturer_data
        self.device_type = device_type
        self.service = ZwiftRideService()

    async def start(self) -> None:
        bus = await get_message_bus()
        adapter = await get_adapter(bus)
        self._services = ServiceCollection([self.service, DeviceInfoService(), BatteryService()])
        await self._services.register(bus, adapter=adapter)
        await NoIoAgent().register(bus)
        mfr = {ZWIFT_COMPANY_ID: bytes([self.device_type, 0x13, 0x37])} if self.manufacturer_data else {}
        # timeout 0: keep advertising (BlueZ); re-run if your BlueZ version stops anyway.
        advert = Advertisement(self.name, ["FC82"], APPEARANCE_CYCLING, 0, manufacturerData=mfr)
        await advert.register(bus, adapter, ADVERT_PATH)
        self._bus, self._adapter, self._advert = bus, adapter, advert
        log.info("Advertising as '%s' (FC82%s). In Zwift: Pairing -> Power Source -> '%s' "
                 "(it should then also become the Controller).",
                 self.name, " + Zwift manufacturer data" if mfr else "", self.name)

    @property
    def zwift_connected(self) -> bool:
        return self.service.protocol.handshake_done.is_set()

    async def readvertise(self) -> None:
        """Unregister and re-register the advertisement.

        When the Pi connects to the Di2 (central role), the kernel pauses advertising
        and on this Pi it did not come back: the Pi became invisible to Zwift."""
        mgr = self._adapter._proxy.get_interface("org.bluez.LEAdvertisingManager1")
        try:
            await mgr.call_unregister_advertisement(ADVERT_PATH)
        except Exception as e:  # not registered any more: fine
            log.debug("unregister advert: %s", e)
        await self._advert.register(self._bus, self._adapter, ADVERT_PATH)
        log.info("Advertising refreshed ('%s')", self.name)

    async def press(self, mask: int, hold: float = 0.1) -> None:
        await self.service.protocol.press(mask, hold)
