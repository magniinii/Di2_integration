#!/bin/bash
# One-time setup on a fresh Raspberry Pi OS (Lite, 64-bit). Run on the Pi from the repo copy:
#   bash ~/di2bridge/pi/install.sh
# Safe to run again after copying new code: it reinstalls the service and restarts it.
set -e
cd "$(dirname "$0")/.."

sudo rfkill unblock bluetooth
bluetoothctl power on >/dev/null
sudo usermod -aG bluetooth "$USER"
dpkg -s python3-venv >/dev/null 2>&1 || sudo apt-get install -y python3-venv

[ -x ~/di2env/bin/python ] || python3 -m venv ~/di2env
~/di2env/bin/pip install -q -r requirements.txt
~/di2env/bin/python tests/test_offline.py

sudo cp pi/di2bridge.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable di2bridge
sudo systemctl restart di2bridge
sleep 3
systemctl is-active di2bridge
echo "Live log: journalctl -u di2bridge -f"
