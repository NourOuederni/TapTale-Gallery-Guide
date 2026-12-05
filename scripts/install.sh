#!/usr/bin/env bash
# Run once on the Raspberry Pi (Raspberry Pi OS 64-bit, Bookworm or later):  bash scripts/install.sh
set -euo pipefail
cd "$(dirname "$0")/.."
HERE="$(pwd)"

sudo apt-get update
sudo apt-get install -y python3-venv python3-dev mpv ffmpeg pulseaudio-utils pipewire-audio bluez libasound2-dev
sudo raspi-config nonint do_spi 0            # enable SPI for the RC522

python3 -m venv --system-site-packages .venv
. .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
if grep -q "Raspberry Pi 5" /proc/device-tree/model 2>/dev/null; then
  pip uninstall -y RPi.GPIO || true
  pip install rpi-lgpio
fi

# Settings file read by both services (edit it!)
ENV_FILE="$HOME/.config/rfid-guide.env"
mkdir -p "$HOME/.config" "$HOME/.config/systemd/user"
if [ ! -f "$ENV_FILE" ]; then
  cat > "$ENV_FILE" <<ENV
GUIDE_HOME=$HERE
ADMIN_PASSWORD=$(python3 -c 'import secrets;print(secrets.token_urlsafe(9))')
# BLUETOOTH_MAC=AA:BB:CC:DD:EE:FF
# ANTHROPIC_API_KEY=...        (voice questions)
# PIPER_CMD=$HERE/.venv/bin/python -m piper
ENV
  chmod 600 "$ENV_FILE"
  echo "Created $ENV_FILE  (admin password inside)"
fi
grep -q '^PIPER_CMD=' "$ENV_FILE" || echo "PIPER_CMD=$HERE/.venv/bin/python -m piper" >> "$ENV_FILE"

# User services: they run inside the user's PipeWire session, which Bluetooth audio needs.
for unit in rfid-guide rfid-admin; do
  sed "s#__HERE__#$HERE#g" systemd/$unit.service > "$HOME/.config/systemd/user/$unit.service"
done
sudo loginctl enable-linger "$USER"          # start user services at boot without a login
systemctl --user daemon-reload
systemctl --user enable rfid-guide rfid-admin
echo
echo "Next: bash scripts/get_voices.sh && bash scripts/pair_headphones.sh && .venv/bin/python -m guide.build_audio"
echo "Then: systemctl --user start rfid-guide rfid-admin"
