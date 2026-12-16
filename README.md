# di2bridge: Shimano Di2 D-FLY buttons → Zwift virtual shifting, on a Raspberry Pi

```
 Di2 (EW-WU111, or 12-sp RD)            Raspberry Pi 4                         Zwift
   D-FLY buttons ──BLE──►  di2.py ─► bridge.py ─► zwift/ ──BLE──►  "Zwift Ride 1337" (Controls)
                  Pi = central                            Pi = peripheral
```

The Pi connects to the Di2 and reads the D-FLY button channels. To Zwift it looks like the
left unit of a **Zwift Ride** controller. D-FLY Ch.1 shifts up and Ch.2 shifts down. Zwift then
does the virtual shifting on the trainer (tested with a Tacx Neo 2T, fixed cog).

Written from public protocol information (BikeControl `gpl3` tag, makinolo.com, Auuki,
kelvkk/shimano-di2-media-controls). It does not copy current BikeControl code, which is
under a non-commercial licence.

## What works
| Zwift on | how | notes |
|---|---|---|
| Android | direct Bluetooth | |
| Windows | direct Bluetooth | if Windows knew the Pi before, clear its record first (see below) |
| Windows | via Zwift Companion on the phone | |

The Di2 is found automatically. The bridge starts at boot and reconnects by itself.

## 1. E-TUBE
In the E-TUBE Project app, assign two buttons (for example the hood-top buttons) to
**D-FLY Ch.1** (shift up) and **D-FLY Ch.2** (shift down). Close E-TUBE afterwards: the Di2
accepts only one Bluetooth connection at a time.

Optional check on a laptop: `pip install bleak`, then `python di2.py -v`, then press the
buttons. You should see `D-FLY Ch.1 short`.

## 2. Raspberry Pi
Tested on Raspberry Pi OS Lite 64-bit (Debian trixie, BlueZ 5.82), Pi 4.

1. Flash with Raspberry Pi Imager: hostname `di2bridge`, user `pi`, your Wi-Fi, SSH with a
   public key.
2. Copy the repo and install (from the repo folder on the laptop):
   ```bash
   ssh pi@di2bridge.local mkdir -p di2bridge
   scp -r bridge.py di2.py requirements.txt zwift pi tests pi@di2bridge.local:di2bridge/
   ssh pi@di2bridge.local bash di2bridge/pi/install.sh
   ```
   `install.sh` creates the Python venv, runs the offline tests, and installs and starts the
   `di2bridge` service. Run it again after copying new code.

Day to day:
```bash
ssh pi@di2bridge.local bash di2bridge/pi/status.sh        # status + last log lines
ssh pi@di2bridge.local journalctl -u di2bridge -f         # live log
ssh -t pi@di2bridge.local bash di2bridge/pi/add_wifi.sh   # add a Wi-Fi network (asks SSID + password)
```

## 3. Zwift
1. Wake the Di2 (press a button). The Pi log shows `Subscribed to D-FLY channels`.
2. In Zwift, pair the trainer first: **Controls** only unlocks once a trainer is paired.
3. Under **Controls**, pick **Zwift Ride 1337**. The Pi log shows `RideOn handshake done`.
4. Press a D-FLY button. The Pi log shows `-> Zwift 23 08 …`.

### Windows: "Connecting…" forever
Windows keeps a record of Bluetooth devices it has seen. If it knows the Pi from an earlier
pairing (as a classic Bluetooth device), Zwift "pairs" with that record and never really
connects. Delete the record in an **administrator** PowerShell (the Pi's address in
lowercase, without colons), then restart Zwift:
```powershell
Remove-Item 'HKLM:\SYSTEM\CurrentControlSet\Services\BTHPORT\Parameters\Devices\dca632789c18' -Recurse
Restart-Service bthserv -Force
```
The first connection after that took about 45 s.

## Files
| path | what |
|---|---|
| `bridge.py` | entry point: Di2 events → Zwift button presses (`CHANNEL_MAP`) |
| `di2.py` | Di2 D-FLY reader (bleak, any OS). Runs on its own as a test: `python di2.py -v` |
| `zwift/protocol.py` | Zwift Ride protocol: RideOn handshake, keep-alive, button frames, `BTN` table |
| `zwift/ble.py` | the BLE peripheral on Linux/BlueZ: advertising and GATT services |
| `pi/` | `install.sh`, `di2bridge.service`, `status.sh`, `add_wifi.sh` |
| `tests/test_offline.py` | tests without Bluetooth: `python tests/test_offline.py` |

Other training platforms are meant to get their own folder next to `zwift/`.

## Notes and known limits
- **Mapping:** `CHANNEL_MAP` in `bridge.py`. Ch.1 → `SHIFT_UP` (0x1000) and Ch.2 → `SHIFT_DOWN` (0x100).
  Ch.3/4 can be mapped to other Ride buttons from `BTN` in `zwift/protocol.py`.
- **Not answered yet:** after RideOn, Zwift also asks the controller for info
  (`GET object 0` and `16`). Zwift logs a timeout and carries on; shifting works.
- **Advertising:** when the Pi connects to the Di2, BlueZ stops advertising. The bridge
  re-registers the advertisement then, and every 60 s until Zwift has connected.
- **Tried, did not work, do not retry:**
  - Advertising as a Click v2: Zwift waits for the second Click unit.
  - LE-only `ControllerMode`.
  - A random static address on the Pi: the Di2 link then failed.
  - A Windows laptop as the controller (WinRT): Zwift never completed the handshake.
- **Zwift's log on Windows:** `%LOCALAPPDATA%\Zwift\logs\Log.txt`. Search for `[BLE]`,
  `ZwiftProtocol` and `1337`.
- **12-speed Di2** (R9250/R8150/R7150): the wireless unit is in the rear derailleur and uses
  the same D-FLY service, so it should work unchanged. Not tested yet.
