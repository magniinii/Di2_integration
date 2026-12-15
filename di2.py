"""Shimano Di2 D-FLY reader over BLE (bleak: works on Windows, macOS and Linux/Pi).

D-FLY channel reports, as used by BikeControl (gpl3 tag), Auuki and
kelvkk/shimano-di2-media-controls:

  service        000018ef-5348-494d-414e-4f5f424c4500   ("SHIMANO_BLE" base)
  characteristic 00002ac2-5348-494d-414e-4f5f424c4500   (indicate)
  frame          [counter, ch1, ch2, ch3, ch4]
    high nibble = press type (0 release, 1 short, 2 long, 3 held, 4 double)
    low nibble  = per-channel sequence number
    0xF0        = channel not assigned in E-TUBE

The buttons must be assigned to D-FLY Ch.1..4 in the E-TUBE app first.
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Callable, Optional

from bleak import BleakClient, BleakScanner
from bleak.backends.device import BLEDevice
from bleak.backends.scanner import AdvertisementData

log = logging.getLogger("di2")

DFLY_SERVICE = "000018ef-5348-494d-414e-4f5f424c4500"
DFLY_CHAR = "00002ac2-5348-494d-414e-4f5f424c4500"
SHIMANO_COMPANY_ID = 0x044A

PRESS_TYPES = {0: "release", 1: "short", 2: "long", 3: "held", 4: "double"}


@dataclass
class DflyEvent:
    channel: int          # 1..4
    kind: str             # short / long / held / double / release
    raw: int


class DflyDecoder:
    """Turns raw D-FLY frames into press events.

    The first frame after subscribing repeats the last press from before we
    connected, so it is only used as a baseline.
    """

    def __init__(self) -> None:
        self._prev: Optional[list[int]] = None

    def feed(self, frame: bytes) -> list[DflyEvent]:
        channels = list(frame[1:5])
        if self._prev is None:
            self._prev = channels
            return []
        events = []
        for i, (old, new) in enumerate(zip(self._prev, channels)):
            if new == old or (new >> 4) == 0xF:
                continue
            kind = PRESS_TYPES.get(new >> 4, f"unknown(0x{new:02x})")
            events.append(DflyEvent(channel=i + 1, kind=kind, raw=new))
        self._prev = channels
        return events


def _looks_like_di2(dev: BLEDevice, adv: AdvertisementData) -> bool:
    name = (adv.local_name or dev.name or "").upper()
    return (
        SHIMANO_COMPANY_ID in adv.manufacturer_data
        or DFLY_SERVICE in [u.lower() for u in adv.service_uuids]
        or name.startswith("RDR")       # e.g. RDR8150..., 12-speed wireless RD
        or "SHIMANO" in name
        or name.startswith("EW-WU")
    )


async def find_di2(timeout: float = 15.0, address: Optional[str] = None) -> BLEDevice:
    if address:
        dev = await BleakScanner.find_device_by_address(address, timeout=timeout)
    else:
        dev = await BleakScanner.find_device_by_filter(_looks_like_di2, timeout=timeout)
    if dev is None:
        raise RuntimeError(
            "No Di2 found. Wake the bike (shift once), close E-TUBE / Zwift "
            "Companion / other apps that may hold the connection, and retry."
        )
    log.info("Found Di2: %s (%s)", dev.name, dev.address)
    return dev


async def run_di2(on_event: Callable[[DflyEvent], None],
                  address: Optional[str] = None,
                  pair: bool = False,
                  on_connected: Optional[Callable[[], None]] = None) -> None:
    """Connect, subscribe and call on_event for every press. Reconnects forever."""
    while True:
        try:
            dev = await find_di2(address=address)
            decoder = DflyDecoder()
            disconnected = asyncio.Event()
            async with BleakClient(dev, disconnected_callback=lambda _: disconnected.set()) as client:
                if pair:
                    try:
                        await client.pair()
                    except Exception as e:  # already paired / not supported
                        log.info("pair(): %s", e)

                def handler(_char, data: bytearray) -> None:
                    log.debug("raw %s", data.hex(" "))
                    for ev in decoder.feed(bytes(data)):
                        on_event(ev)

                await client.start_notify(DFLY_CHAR, handler)
                log.info("Subscribed to D-FLY channels. Press a D-FLY button.")
                if on_connected:
                    on_connected()
                await disconnected.wait()
                log.warning("Di2 disconnected")
        except Exception as e:
            log.warning("Di2 error: %s", e)
        await asyncio.sleep(3)


if __name__ == "__main__":
    # Stand-alone test (also works on Windows):  python di2.py [--pair] [ADDRESS]
    import sys
    logging.basicConfig(level=logging.DEBUG if "-v" in sys.argv else logging.INFO,
                        format="%(asctime)s %(name)s %(message)s")
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    asyncio.run(run_di2(lambda ev: print(f">>> D-FLY Ch.{ev.channel} {ev.kind} (0x{ev.raw:02x})"),
                        address=args[0] if args else None,
                        pair="--pair" in sys.argv))
