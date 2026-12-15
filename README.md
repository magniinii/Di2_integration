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

## Step 2: the Pi (Raspberry Pi OS Lite 64-bit, trixie / BlueZ 5.82 tested)
Flash with Raspberry Pi Imager: hostname `di2bridge`, user `pi`, Wi-Fi, SSH with
public-key authentication. Then, from the laptop:
```bash
ssh pi@di2bridge.local 'sudo rfkill unblock bluetooth && bluetoothctl power on'
ssh pi@di2bridge.local 'sudo usermod -aG bluetooth pi && sudo apt-get install -y python3-venv'
ssh pi@di2bridge.local 'python3 -m venv ~/di2env && ~/di2env/bin/pip install bleak bluez-peripheral'
scp di2.py zwift_protocol.py zwift_ride.py bridge.py test_offline.py di2bridge.service pi@di2bridge.local:di2bridge/
ssh pi@di2bridge.local 'cd di2bridge && ~/di2env/bin/python test_offline.py'
```
Manual test: `~/di2env/bin/python bridge.py --keyboard --mfr --device-type 0x08 --name "Zwift Ride" -v`
(type u/d). Stop the service first if it runs (`sudo systemctl stop di2bridge`).

How Zwift sees it: the Pi advertises as the **left unit of a Zwift Ride** (name "Zwift Ride",
FC82, manufacturer data `094A 08 13 37`). Zwift lists it as "Zwift Ride 1337" under
**Controls**, which only unlocks once a trainer is paired. Tested working:
- **Windows Zwift, laptop Bluetooth directly**, after deleting Windows' stale record of the
  Pi (it had been paired earlier as a classic device, and Windows "paired" with that memory
  without ever connecting). In an admin PowerShell, with the Pi's address in lowercase:
  `Remove-Item 'HKLM:\SYSTEM\CurrentControlSet\Services\BTHPORT\Parameters\Devices\dca632789c18' -Recurse`
  then `Restart-Service bthserv -Force`. The first connection took ~45 s.
- Windows Zwift through **Zwift Companion** on the phone.
- **Zwift on Android**, directly.

Things that did not help (do not retry): LE-only `ControllerMode`, and a random static
address on the Pi (the Di2 link then failed and phones were dropped).
As a Click v2 (`--device-type 0x0B`) Zwift found it directly but stayed on "Connecting…"
waiting for the second Click unit.

After "RideOn" Zwift sends `00 08 00`, `41 08 05` and a GET (object 16) that is not
answered; Zwift logs a timeout and carries on. Shifts work.

Status check: `ssh pi@di2bridge.local bash di2bridge/status.sh`

### Extra Wi-Fi network
`ssh -t pi@di2bridge.local ./add_wifi.sh` asks for SSID and password (hidden) and adds a
WPA2-Personal network to NetworkManager. The Pi joins whichever known network is in range.

### Autostart (systemd)
[di2bridge.service](di2bridge.service) unblocks Bluetooth and runs the bridge as a Zwift Ride (left):
```bash
ssh pi@di2bridge.local 'sudo cp ~/di2bridge/di2bridge.service /etc/systemd/system/ && sudo systemctl enable --now di2bridge'
ssh pi@di2bridge.local journalctl -u di2bridge -f      # live log
```

### Zwift's own log (Windows)
`%LOCALAPPDATA%\Zwift\logs\Log.txt`: search for `[BLE]`, `ZwiftProtocol`, `component type`.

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
