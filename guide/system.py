"""Operating-system helpers: Bluetooth headphones and shutdown."""
import logging
import shutil
import subprocess
import time
from typing import Optional

from . import config

log = logging.getLogger("guide.system")


def _run(cmd, timeout=15) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        log.debug("%s failed: %s", cmd, exc)
        return ""


def bluetooth_sink_present() -> bool:
    if not shutil.which("pactl"):
        return False
    return "bluez" in _run(["pactl", "list", "short", "sinks"])


def _headphones_mac() -> Optional[str]:
    if config.BLUETOOTH_MAC:
        return config.BLUETOOTH_MAC
    for line in _run(["bluetoothctl", "devices", "Paired"]).splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0] == "Device":
            return parts[1]
    return None


def reconnect_bluetooth() -> bool:
    mac = _headphones_mac() if shutil.which("bluetoothctl") else None
    if not mac:
        log.warning("No paired Bluetooth device found; pair once with scripts/pair_headphones.sh")
        return False
    _run(["bluetoothctl", "trust", mac])
    _run(["bluetoothctl", "connect", mac], timeout=25)
    return wait_for_bluetooth_sink(10)


def wait_for_bluetooth_sink(timeout: float = 30.0) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        if bluetooth_sink_present():
            return True
        time.sleep(1)
    return bluetooth_sink_present()


def shutdown():
    log.warning("Shutting down")
    subprocess.Popen(["sudo", "-n", "systemctl", "poweroff"])
