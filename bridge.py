"""Di2 D-FLY buttons -> Zwift virtual shifting (Raspberry Pi / Linux).

  python bridge.py -v                  # Di2 -> Zwift (what the Pi service runs)
  python bridge.py --keyboard -v       # no Di2: type u/d + Enter to test the Zwift side
  python bridge.py --di2 AA:BB:CC:DD:EE:FF --pair -v
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import socket
import sys

from zwift.ble import ZwiftRideEmulator
from zwift.protocol import RIDE_LEFT_SIDE, SHIFT_DOWN, SHIFT_UP

# D-FLY channel -> Zwift button. Ch.1/Ch.2 = the two buttons you assigned in E-TUBE.
CHANNEL_MAP = {1: SHIFT_UP, 2: SHIFT_DOWN}
FIRE_ON = {"short", "long", "double", "held"}  # every press type shifts; "release" does not

_LOCK_PORT = 47652  # single-instance lock (localhost only)


def single_instance_lock() -> socket.socket:
    """Refuse to start twice: a second bridge fights over the Di2 (one connection only)
    and over the advertising."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", _LOCK_PORT))
    except OSError:
        sys.exit("Another bridge.py is already running (it holds the Di2 connection). "
                 "Stop it first (sudo systemctl stop di2bridge).")
    return s


async def keyboard_loop(emu: ZwiftRideEmulator) -> None:
    loop = asyncio.get_running_loop()
    print("Type u (shift up) or d (shift down) and press Enter.")
    while True:
        line = (await loop.run_in_executor(None, sys.stdin.readline)).strip().lower()
        if line in ("u", "d"):
            await emu.press(SHIFT_UP if line == "u" else SHIFT_DOWN)


async def _safe(coro) -> None:
    try:
        await coro
    except Exception as e:
        logging.warning("readvertise failed: %s", e)


async def advert_watchdog(emu: ZwiftRideEmulator) -> None:
    """Safety net: refresh the advertisement every 60 s until Zwift has connected."""
    while True:
        await asyncio.sleep(60)
        if not emu.zwift_connected:
            await _safe(emu.readvertise())


async def main() -> None:
    _lock = single_instance_lock()  # noqa: F841 (kept open for the lifetime of the process)
    p = argparse.ArgumentParser()
    p.add_argument("--keyboard", action="store_true", help="test without a Di2")
    p.add_argument("--di2", help="Di2 BLE address (skip scanning)")
    p.add_argument("--pair", action="store_true", help="bond with the Di2 first")
    p.add_argument("--name", default="Zwift Ride", help="advertised name")
    p.add_argument("--device-type", default=hex(RIDE_LEFT_SIDE),
                   help="device byte in the manufacturer data (0x08 = Zwift Ride left)")
    p.add_argument("-v", action="store_true", help="log every D-FLY frame")
    a = p.parse_args()
    logging.basicConfig(level=logging.DEBUG if a.v else logging.INFO,
                        format="%(asctime)s %(name)-5s %(message)s")
    logging.getLogger("bleak").setLevel(logging.INFO)  # its scan log floods the terminal

    emu = ZwiftRideEmulator(name=a.name, device_type=int(a.device_type, 0))
    await emu.start()

    if a.keyboard:
        await keyboard_loop(emu)
        return

    from di2 import run_di2

    loop = asyncio.get_running_loop()

    def on_event(ev) -> None:
        logging.info("D-FLY Ch.%d %s", ev.channel, ev.kind)
        mask = CHANNEL_MAP.get(ev.channel)
        if mask and ev.kind in FIRE_ON:
            loop.create_task(emu.press(mask))

    def on_di2_connected() -> None:
        # Connecting to the Di2 can switch the Pi's advertising off: switch it back on.
        loop.create_task(_safe(emu.readvertise()))

    loop.create_task(advert_watchdog(emu))
    await run_di2(on_event, address=a.di2, pair=a.pair, on_connected=on_di2_connected)


if __name__ == "__main__":
    asyncio.run(main())
