#!/usr/bin/env bash
# Pair the Bluetooth headphones once. Put them in pairing mode first.
set -euo pipefail
echo "Scanning for 20 seconds..."
bluetoothctl --timeout 20 scan on >/dev/null || true
bluetoothctl devices
read -rp "MAC address of your headphones (AA:BB:CC:DD:EE:FF): " MAC
bluetoothctl pair "$MAC"
bluetoothctl trust "$MAC"
bluetoothctl connect "$MAC"
echo "Done. Add  BLUETOOTH_MAC=$MAC  to ~/.config/rfid-guide.env if you have several paired devices."
