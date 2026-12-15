"""Di2 D-FLY -> Zwift virtual shifting bridge (Raspberry Pi / Linux, or Windows for testing).

  python bridge.py                 # Di2 -> Zwift
  python bridge.py --keyboard      # no Di2: type u/d + Enter to test the Zwift side
  python bridge.py --pair --di2 AA:BB:CC:DD:EE:FF -v
  python bridge.py --layout fc82   # Windows only: alternative GATT layout
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import sys

from zwift_protocol import SHIFT_DOWN, SHIFT_UP

if sys.platform == "win32":
    from zwift_ride_win import ZwiftRideEmulatorWin as ZwiftRideEmulator
else:
    from zwift_ride import ZwiftRideEmulator

# D-FLY channel -> Zwift button. Ch.1/Ch.2 = the two buttons you assigned in E-TUBE.
CHANNEL_MAP = {1: SHIFT_UP, 2: SHIFT_DOWN}
FIRE_ON = {"short", "long", "double", "held"}


async def keyboard_loop(emu: ZwiftRideEmulator) -> None:
    loop = asyncio.get_running_loop()
    print("Type u (shift up) or d (shift down) and press Enter.")
    while True:
        line = (await loop.run_in_executor(None, sys.stdin.readline)).strip().lower()
        if line in ("u", "d"):
            await emu.press(SHIFT_UP if line == "u" else SHIFT_DOWN)


_LOCK_PORT = 47652  # single-instance lock (localhost only)


def single_instance_lock():
    """Refuse to start twice: a second bridge fights over the Di2 (one connection only)
    and over the advertising."""
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", _LOCK_PORT))
    except OSError:
        sys.exit("Another bridge.py is already running (it holds the Di2 connection). "
                 "Stop it with Ctrl+C in its terminal first.")
    return s


async def main() -> None:
    _lock = single_instance_lock()  # noqa: F841 (kept open for the lifetime of the process)
    p = argparse.ArgumentParser()
    p.add_argument("--keyboard", action="store_true", help="test without a Di2")
    p.add_argument("--di2", help="Di2 BLE address (skip scanning)")
    p.add_argument("--pair", action="store_true", help="bond with the Di2 first")
    p.add_argument("--name", default="KICKR BIKE PRO 1337", help="advertised name")
    p.add_argument("--mfr", action="store_true", help="also advertise Zwift manufacturer data")
    p.add_argument("--device-type", default="0x08",
                   help="device byte in the manufacturer data: 0x08 Ride left, 0x07 Ride right, "
                        "0x09 Click, 0x0A/0x0B Click v2")
    p.add_argument("--layout", choices=["split", "fc82"], default="split",
                   help="Windows only: where the Zwift characteristics live")
    p.add_argument("-v", action="store_true")
    a = p.parse_args()
    logging.basicConfig(level=logging.DEBUG if a.v else logging.INFO,
                        format="%(asctime)s %(name)-5s %(message)s")
    logging.getLogger("bleak").setLevel(logging.INFO)  # its scan log floods the terminal

    emu = ZwiftRideEmulator(name=a.name, manufacturer_data=a.mfr, layout=a.layout,
                            device_type=int(a.device_type, 0))
    await emu.start()

    if a.keyboard:
        await keyboard_loop(emu)
        return

    from di2 import run_di2

    def on_event(ev) -> None:
        logging.info("D-FLY Ch.%d %s", ev.channel, ev.kind)
        mask = CHANNEL_MAP.get(ev.channel)
        if mask and ev.kind in FIRE_ON:
            asyncio.get_running_loop().create_task(emu.press(mask))

    readvertise = getattr(emu, "readvertise", None)  # Pi/BlueZ only

    def on_di2_connected() -> None:
        # Connecting to the Di2 can switch the Pi's advertising off: switch it back on.
        if readvertise:
            asyncio.get_running_loop().create_task(_safe(readvertise()))

    async def _safe(coro) -> None:
        try:
            await coro
        except Exception as e:
            logging.warning("readvertise failed: %s", e)

    async def advert_watchdog() -> None:
        # Safety net: refresh the advertisement every 60 s until Zwift has connected.
        while True:
            await asyncio.sleep(60)
            if not emu.zwift_connected:
                await _safe(readvertise())

    if readvertise:
        asyncio.get_running_loop().create_task(advert_watchdog())
    await run_di2(on_event, address=a.di2, pair=a.pair, on_connected=on_di2_connected)


if __name__ == "__main__":
    asyncio.run(main())
