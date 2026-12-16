#!/bin/bash
# Add an extra WPA2-Personal Wi-Fi network to NetworkManager.
# Run: ssh -t pi@di2bridge.local bash di2bridge/pi/add_wifi.sh
# The password is read
# without echo and passed straight to nmcli; it is not printed or logged.
set -e
read -r -p "Wi-Fi network name (SSID): " SSID
read -r -s -p "Wi-Fi password: " PSK; echo
NAME="wifi-${SSID}"
sudo nmcli connection delete "$NAME" >/dev/null 2>&1 || true
sudo nmcli connection add type wifi ifname wlan0 con-name "$NAME" ssid "$SSID" \
  wifi-sec.key-mgmt wpa-psk wifi-sec.psk "$PSK" connection.autoconnect yes >/dev/null
unset PSK
echo "Saved '$SSID'. Known Wi-Fi networks:"
nmcli -t -f NAME,TYPE connection show | grep 802-11-wireless | cut -d: -f1
