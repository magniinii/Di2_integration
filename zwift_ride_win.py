"""Zwift Ride controller emulator, Windows backend (WinRT GattServiceProvider).

Uses the winrt packages that come with bleak; no extra install needed.

Limits on Windows:
  * Zwift must run on ANOTHER device (phone / tablet / Apple TV / other PC):
    the laptop cannot connect to its own GATT server.
  * The advertised name is the PC's Bluetooth name; no manufacturer data.

Layouts (--layout):
  split (default)  FC82 service (with a placeholder characteristic) plus the Zwift
                   characteristics in 00000001-19CA...; both are advertised.
                   Same GATT layout as BikeControl's emulator.
  fc82             Zwift characteristics directly inside the advertised FC82 service.
"""
from __future__ import annotations

import asyncio
import logging
import uuid

from winrt.windows.devices.bluetooth import BluetoothError
from winrt.windows.devices.bluetooth.genericattributeprofile import (
    GattCharacteristicProperties as P,
    GattLocalCharacteristicParameters,
    GattProtectionLevel,
    GattServiceProvider,
    GattServiceProviderAdvertisingParameters,
    GattWriteOption,
)
from winrt.windows.devices.bluetooth.advertisement import (
    BluetoothLEAdvertisementPublisher,
    BluetoothLEManufacturerData,
)
from winrt.windows.storage.streams import Buffer

from zwift_protocol import (ASYNC, RIDE_ADVERT_UUID, RIDE_LEFT_SIDE, RIDE_ON, SYNC_RX, SYNC_TX,
                            ZWIFT_COMPANY_ID, ZWIFT_SERVICE, ZwiftRideProtocol)

log = logging.getLogger("zwift")

PLACEHOLDER_CHAR = "0000fc83-0000-1000-8000-00805f9b34fb"


def _buf(data: bytes) -> Buffer:
    b = Buffer(len(data))
    b.length = len(data)
    with memoryview(b) as mv:
        mv[:] = data
    return b


async def _provider(service_uuid: str) -> GattServiceProvider:
    res = await GattServiceProvider.create_async(uuid.UUID(service_uuid))
    if res.error != BluetoothError.SUCCESS:
        raise RuntimeError(f"GattServiceProvider {service_uuid}: {res.error}")
    return res.service_provider


async def _char(provider: GattServiceProvider, char_uuid: str, props, static: bytes | None = None):
    p = GattLocalCharacteristicParameters()
    p.characteristic_properties = props
    p.read_protection_level = GattProtectionLevel.PLAIN
    p.write_protection_level = GattProtectionLevel.PLAIN
    if static is not None:
        p.static_value = _buf(static)
    res = await provider.service.create_characteristic_async(uuid.UUID(char_uuid), p)
    if res.error != BluetoothError.SUCCESS:
        raise RuntimeError(f"characteristic {char_uuid}: {res.error}")
    return res.characteristic


class ZwiftRideEmulatorWin:
    def __init__(self, layout: str = "split", manufacturer_data: bool = False,
                 device_type: int = RIDE_LEFT_SIDE, **_):
        self.layout = layout
        self.manufacturer_data = manufacturer_data
        self.device_type = device_type
        self._publisher: BluetoothLEAdvertisementPublisher | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._providers: list[GattServiceProvider] = []
        self.protocol = ZwiftRideProtocol(self._notify_async, self._notify_tx)

    # ---- outgoing --------------------------------------------------------
    def _notify(self, char, data: bytes) -> None:
        async def go():
            try:
                await char.notify_value_async(_buf(data))
            except Exception as e:
                log.warning("notify failed: %s", e)
        self._loop.create_task(go())

    def _notify_async(self, data: bytes) -> None:
        self._notify(self._async_char, data)

    def _notify_tx(self, data: bytes) -> None:
        self._notify(self._tx_char, data)

    # ---- incoming (called on a WinRT thread) -----------------------------
    def _on_write(self, sender, args) -> None:
        log.info("Write request on %s", sender.uuid)
        try:
            deferral = args.get_deferral()
            asyncio.run_coroutine_threadsafe(self._handle_write(args, deferral), self._loop)
        except Exception as e:
            log.exception("write request failed: %s", e)

    async def _handle_write(self, args, deferral) -> None:
        try:
            request = await args.get_request_async()
            value = bytes(memoryview(request.value))
            if request.option == GattWriteOption.WRITE_WITH_RESPONSE:
                request.respond()
            self.protocol.on_write(value)
        except Exception as e:
            log.exception("write handling failed: %s", e)
        finally:
            deferral.complete()

    def _on_subscribers(self, sender, _args) -> None:
        log.info("Subscribers on %s: %d", sender.uuid, len(sender.subscribed_clients))

    def _on_adv_status(self, sender, args) -> None:
        log.info("Advertising %s: status %s (error %s)", sender.service.uuid, args.status, args.error)

    # ---- setup -----------------------------------------------------------
    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()

        advert = await _provider(RIDE_ADVERT_UUID)
        if self.layout == "fc82":
            zwift = advert
        else:
            zwift = await _provider(ZWIFT_SERVICE)
            await _char(advert, PLACEHOLDER_CHAR, P.READ, static=b"\x01")

        self._async_char = await _char(zwift, ASYNC, P.NOTIFY)
        self._tx_char = await _char(zwift, SYNC_TX, P.READ | P.INDICATE, static=RIDE_ON)
        # Keep a reference: if the Python wrapper is garbage-collected, its event
        # handler can be lost (subscriptions worked, writes never arrived).
        self._rx_char = await _char(zwift, SYNC_RX, P.WRITE | P.WRITE_WITHOUT_RESPONSE)
        self._rx_token = self._rx_char.add_write_requested(self._on_write)
        self._gatt = (advert, zwift)
        self._sub_tokens = [c.add_subscribed_clients_changed(self._on_subscribers)
                            for c in (self._async_char, self._tx_char)]

        for prov in {id(p): p for p in (advert, zwift)}.values():
            params = GattServiceProviderAdvertisingParameters()
            params.is_connectable = True
            # Windows only publishes a service that is discoverable (otherwise it stays
            # CREATED), so both FC82 and 00000001-19CA... are advertised.
            params.is_discoverable = True
            prov.add_advertisement_status_changed(self._on_adv_status)
            prov.start_advertising_with_parameters(params)
            self._providers.append(prov)

        if self.manufacturer_data:
            self._start_manufacturer_advert()

        log.info("Advertising FC82 (layout=%s) under this PC's Bluetooth name. "
                 "Open Zwift on another device -> Pairing -> Controls.", self.layout)

    def _start_manufacturer_advert(self) -> None:
        """Extra advertisement with Zwift manufacturer data (0x094A + device type).

        A GattServiceProvider cannot carry manufacturer data, so this uses a separate
        BluetoothLEAdvertisementPublisher. That advertisement is not connectable by
        itself; whether Zwift links it to the FC82 advertisement depends on Windows
        using the same Bluetooth address for both (check in nRF Connect).
        """
        md = BluetoothLEManufacturerData()
        md.company_id = ZWIFT_COMPANY_ID
        md.data = _buf(bytes([self.device_type, 0x13, 0x37]))
        pub = BluetoothLEAdvertisementPublisher()
        pub.advertisement.manufacturer_data.append(md)
        pub.add_status_changed(
            lambda s, a: log.info("Manufacturer advert: %s (error %s)", a.status, a.error))
        pub.start()
        self._publisher = pub
        log.info("Also advertising Zwift manufacturer data 094A %02X 13 37", self.device_type)

    async def press(self, mask: int, hold: float = 0.1) -> None:
        await self.protocol.press(mask, hold)
