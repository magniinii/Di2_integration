# di2bridge: Shimano Di2 → Zwift virtual shifting on a Raspberry Pi

```
 Di2 (12-sp wireless RD / EW-WU111)          Raspberry Pi 4                      Zwift
   D-FLY buttons ──BLE (Pi = central)──►  di2.py  ─►  zwift_ride.py  ──BLE (Pi = peripheral)──►  "Controller"
   svc 18EF, char 2AC2 (indicate)                     emulates Zwift Ride / Click v2: FC82,
                                                      plaintext "RideOn", 0x23 keypad frames
```

Written from scratch from public protocol information (the BikeControl `gpl3` tag,
makinolo.com, Auuki, kelvkk/shimano-di2-media-controls). It does not copy current
BikeControl code, which is under a non-commercial licence and keeps its Zwift/Di2
logic in a private package.

## Step 0: E-TUBE
In the E-TUBE Project app, assign the two buttons you want for shifting (for example the
hood-top buttons) to **D-FLY Ch.1** (shift up) and **D-FLY Ch.2** (shift down). Then close
E-TUBE, because the Di2 accepts only one BLE connection at a time.

## Step 1: check the Di2 side on your laptop (Windows works)
```powershell
pip install bleak
python di2.py -v
```
Press the buttons. You should see `>>> D-FLY Ch.1 short`. If you get connected but nothing
arrives, try `python di2.py --pair`, or pair the "RDR…" device in Windows Bluetooth settings.

## Step 1b: test the Zwift side on the laptop (Windows)
`zwift_ride_win.py` emulates the controller with the Windows Bluetooth (WinRT) API, using
packages that come with bleak.
- **Zwift must run on another device** (phone, tablet, Apple TV, another PC). The laptop
  cannot connect to itself.
- The controller shows up under your **PC's Bluetooth name**, not "KICKR BIKE PRO 1337".
```powershell
python bridge.py --keyboard -v              # type u / d + Enter
python bridge.py --keyboard -v --layout fc82   # if Zwift doesn't find / use the first layout
python bridge.py -v                          # Di2 -> laptop -> Zwift on your phone/tablet
```
Check with the nRF Connect app on your phone that `FC82` is advertised. In Zwift, open
Pairing → Controls. The log should show `Zwift wrote 52 69 64 65 4f 6e` and then
`RideOn handshake done`.

## Step 2: the Pi (Raspberry Pi OS Bookworm)
```bash
sudo apt install -y python3-venv bluez
python3 -m venv ~/di2env && ~/di2env/bin/pip install bleak bluez-peripheral
python3 test_offline.py
~/di2env/bin/python bridge.py --keyboard -v   # Zwift side alone: type u/d
~/di2env/bin/python bridge.py -v              # full bridge
```
In Zwift, open Pairing → Controls and pick the advertised name. Turn on virtual shifting
(this needs a trainer that supports Zwift's virtual shifting, or Zwift's own setting).

If Zwift doesn't see it, try these in order:
1. `--mfr` (adds Zwift manufacturer data 0x094A / Ride-left).
2. `--name "Zwift SF2"`.
3. Check the log for writes from Zwift other than `RideOn`. Those requests are not answered yet.

### Autostart (systemd)
`/etc/systemd/system/di2bridge.service`:
```ini
[Unit]
After=bluetooth.target
Requires=bluetooth.target
[Service]
WorkingDirectory=/home/pi/di2bridge
ExecStart=/home/pi/di2env/bin/python bridge.py
Restart=always
User=pi
[Install]
WantedBy=multi-user.target
```
`sudo systemctl enable --now di2bridge`. Your user needs Bluetooth D-Bus access; if not,
add it to the `bluetooth` group or run the service as root.

## Files
| file | what |
|---|---|
| `di2.py` | Di2 D-FLY reader (bleak, any OS). `python di2.py -v` on its own to test |
| `zwift_protocol.py` | Zwift Ride protocol: handshake, keep-alive, button frames |
| `zwift_ride.py` | controller emulator for Linux/BlueZ (the Pi) |
| `zwift_ride_win.py` | controller emulator for Windows (testing on the laptop) |
| `bridge.py` | glues them together, picks the backend by OS |
| `test_offline.py` | tests without Bluetooth |

## Mapping
In `bridge.py`, `CHANNEL_MAP` maps channels to buttons: Ch.1 → `SHIFT_UP` (Ride right
shift-up, 0x1000) and Ch.2 → `SHIFT_DOWN` (Ride left shift-up, 0x100). This follows
BikeControl. Ch.3/4 can be mapped to other Ride buttons in `zwift_ride.BTN`, for example
`a`, `y`, `powerup_r` or the D-pad.
