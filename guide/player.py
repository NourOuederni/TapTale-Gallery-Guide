"""Audio playback through one persistent mpv process (controlled over its IPC socket).

Keeping mpv running avoids ~0.3 s of start-up per tap, which matters for the
"narration starts within about a second" target. Audio goes to the system's default
output, which is the Bluetooth headphones once PipeWire has connected them.
"""
import json
import logging
import math
import shutil
import socket
import struct
import subprocess
import threading
import time
import wave
from pathlib import Path
from typing import Optional

from . import config

log = logging.getLogger("guide.player")
SOCKET_PATH = "/tmp/rfid-guide-mpv.sock"


def make_beep(path: Path, freq=1100, seconds=0.12, rate=22050):
    """Write a short confirmation beep (generated, so no asset is needed)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    n = int(rate * seconds)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        frames = bytearray()
        for i in range(n):
            fade = min(1.0, i / 200, (n - i) / 200)  # avoid clicks
            frames += struct.pack("<h", int(12000 * fade * math.sin(2 * math.pi * freq * i / rate)))
        w.writeframes(bytes(frames))


class Player:
    def __init__(self, simulate: bool = False):
        self.simulate = simulate or shutil.which("mpv") is None or not hasattr(socket, "AF_UNIX")
        if self.simulate and not simulate:
            log.warning("mpv not found: running with silent (logged) playback")
        self.beep_file = config.STATE_DIR / "beep.wav"
        if not self.beep_file.exists():
            make_beep(self.beep_file)
        self._idle = True
        self._started = 0.0
        self._ended = 0.0
        self._sock: Optional[socket.socket] = None
        self._proc: Optional[subprocess.Popen] = None
        self._lock = threading.RLock()
        if not self.simulate:
            self._start_mpv()

    # ---- mpv process / IPC ------------------------------------------------
    def _start_mpv(self):
        Path(SOCKET_PATH).unlink(missing_ok=True)
        self._proc = subprocess.Popen(
            ["mpv", "--idle=yes", "--no-video", "--no-terminal", "--audio-display=no",
             f"--input-ipc-server={SOCKET_PATH}"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        for _ in range(50):
            if Path(SOCKET_PATH).exists():
                break
            time.sleep(0.1)
        self._sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._sock.connect(SOCKET_PATH)
        threading.Thread(target=self._read_events, args=(self._sock,), daemon=True).start()
        self._send(["observe_property", 1, "idle-active"])

    def _read_events(self, sock: socket.socket):
        buf = b""
        while True:
            try:
                chunk = sock.recv(4096)
            except OSError:
                return
            if not chunk:
                return
            buf += chunk
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                if msg.get("event") == "property-change" and msg.get("name") == "idle-active":
                    idle = bool(msg.get("data"))
                    if idle and not self._idle:
                        self._ended = time.time()
                    self._idle = idle

    def _send(self, command: list):
        with self._lock:
            try:
                self._sock.sendall((json.dumps({"command": command}) + "\n").encode())
            except (OSError, AttributeError):
                log.error("mpv connection lost; restarting it")
                self._start_mpv()
                self._sock.sendall((json.dumps({"command": command}) + "\n").encode())

    # ---- public API ---------------------------------------------------------
    def play(self, path: Path, beep: bool = False):
        """Stop whatever is playing and play `path`, optionally after a short confirmation beep."""
        log.info("play %s%s", path, " (with beep)" if beep else "")
        self._started, self._ended = time.time(), 0.0
        self._idle = False
        if self.simulate:
            return
        if beep:
            self._send(["loadfile", str(self.beep_file), "replace"])
            self._send(["loadfile", str(path), "append"])
        else:
            self._send(["loadfile", str(path), "replace"])

    def beep(self):
        log.info("beep")
        if not self.simulate:
            self._send(["loadfile", str(self.beep_file), "replace"])

    def stop(self):
        if not self.simulate:
            self._send(["stop"])
        self._idle = True

    def is_playing(self) -> bool:
        return not self._idle

    def last_play_seconds(self) -> float:
        """How long the most recent play() has been (or was) audible; 0 when simulated."""
        if self.simulate or not self._started:
            return 0.0
        return (self._ended or time.time()) - self._started

    def wait_until_idle(self, timeout: float = 60.0):
        end = time.time() + timeout
        time.sleep(0.2)
        while self.is_playing() and time.time() < end and not self.simulate:
            time.sleep(0.1)

    def close(self):
        if self._proc:
            self._proc.terminate()
