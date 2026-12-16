#!/bin/bash
# Quick health check of the Di2 bridge on the Pi.  Run: ssh pi@di2bridge.local bash di2bridge/pi/status.sh
echo "== Service ==";      systemctl is-active di2bridge; systemctl show di2bridge -p ActiveEnterTimestamp --value
echo "== Bluetooth ==";    bluetoothctl show | grep -E "Powered|ActiveInstances"
echo "== Connected ==";    bluetoothctl devices Connected
echo "== Wi-Fi ==";        nmcli -t -f NAME connection show --active | grep -v '^lo$'
echo "== Last bridge log =="
journalctl -u di2bridge -n 200 --no-pager -o cat | grep -vE "No Di2 found|rfkill|power on" | tail -15
