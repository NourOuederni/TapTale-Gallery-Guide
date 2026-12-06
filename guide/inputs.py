"""Hardware inputs (RC522 reader, two buttons) and a keyboard simulator for development on a PC."""
import logging
import sys
import threading
import time
from typing import Callable, Optional

from . import config

log = logging.getLogger("guide.inputs")


class CardReader:
    """RC522 over SPI. Reports each card's UID as a decimal string (what SimpleMFRC522 returns)."""

    def __init__(self):
        from mfrc522 import SimpleMFRC522  # imported lazily so the code also runs on a PC

        self._reader = SimpleMFRC522()

    def read(self) -> Optional[str]:
        try:
            uid = self._reader.read_id_no_block()
        except Exception as exc:  # SPI glitch: just try again on the next poll
            log.debug("read error: %s", exc)
            return None
        return str(uid) if uid else None


def run_reader(reader: CardReader, on_tap: Callable[[str], None], stop: threading.Event):
    """Polls the reader. A tap = a card appearing, or the same card coming back after being removed."""
    current, last_seen = None, 0.0
    while not stop.is_set():
        uid = reader.read()
        now = time.time()
        if uid:
            if uid != current or now - last_seen > config.CARD_REMOVED_GAP:
                try:
                    on_tap(uid)
                except Exception:
                    log.exception("error while handling tap %s", uid)
            current, last_seen = uid, now
        time.sleep(config.POLL_INTERVAL)


class Buttons:
    """Talk button (push-to-talk) and language / pairing button on GPIO, internal pull-ups."""

    def __init__(self, on_talk_start, on_talk_end, on_lang_press):
        from gpiozero import Button

        self._talk = Button(config.PIN_TALK, pull_up=True, bounce_time=0.05)
        self._lang = Button(config.PIN_LANG, pull_up=True, bounce_time=0.05)
        self._pressed_at = 0.0
        self._talk.when_pressed = on_talk_start
        self._talk.when_released = on_talk_end
        self._lang.when_pressed = lambda: setattr(self, "_pressed_at", time.time())
        self._lang.when_released = lambda: on_lang_press(time.time() - self._pressed_at)


class KeyboardButtons:
    """Keyboard keys instead of the two GPIO buttons (for tests without buttons wired).
    A terminal cannot see a key being released, so push-to-talk becomes a toggle:
    press t to start recording a question, press t again to stop and get the answer."""

    HELP = ("keys: l = next language | t = start/stop a voice question | b = reconnect headphones | "
            "p then p = power off | h = help | q = quit")

    def __init__(self, on_talk_start, on_talk_end, on_lang_press, on_quit=lambda: None):
        self.on_talk_start, self.on_talk_end = on_talk_start, on_talk_end
        self.on_lang_press, self.on_quit = on_lang_press, on_quit
        self._talking = False
        self._power_armed = 0.0

    def handle_key(self, ch: str):
        ch = ch.lower()
        if ch == "l":
            self.on_lang_press(0.2)
        elif ch == "t":
            self._talking = not self._talking
            (self.on_talk_start if self._talking else self.on_talk_end)()
        elif ch == "b":
            self.on_lang_press(config.LONG_PRESS_RECONNECT + 0.1)
        elif ch == "p":
            if time.time() - self._power_armed < 3:
                self.on_lang_press(config.LONG_PRESS_SHUTDOWN + 0.1)
            else:
                self._power_armed = time.time()
                print("Press p again within 3 seconds to power off.", file=sys.stderr)
        elif ch == "h":
            print(self.HELP, file=sys.stderr)
        elif ch == "q":
            self.on_quit()

    def run(self, stop: threading.Event):
        """Reads single key presses (no Enter needed) until `stop` is set. Linux/macOS terminals."""
        import select
        import termios
        import tty

        fd = sys.stdin.fileno()
        old = termios.tcgetattr(fd)
        try:
            tty.setcbreak(fd)  # keeps Ctrl+C working
            while not stop.is_set():
                if select.select([sys.stdin], [], [], 0.2)[0]:
                    ch = sys.stdin.read(1)
                    if ch:
                        try:
                            self.handle_key(ch)
                        except Exception:
                            log.exception("error while handling key %r", ch)
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, old)


class SimulatedConsole:
    """Type into the terminal instead of using hardware:
    <uid> or 'tap <uid>' = tap a card, 'talk' / 'release' = push-to-talk, 'lang' = short press,
    'reconnect' / 'shutdown' = long presses, 'quit'."""

    HELP = "simulator: <uid> | talk | release | lang | reconnect | shutdown | quit"

    def __init__(self, on_tap, on_talk_start, on_talk_end, on_lang_press):
        self.on_tap, self.on_talk_start = on_tap, on_talk_start
        self.on_talk_end, self.on_lang_press = on_talk_end, on_lang_press

    def run(self, stop: threading.Event):
        print(self.HELP, file=sys.stderr)
        for line in sys.stdin:
            parts = line.split()
            if not parts:
                continue
            cmd = parts[0].lower()
            if cmd == "quit":
                break
            elif cmd == "talk":
                self.on_talk_start()
            elif cmd == "release":
                self.on_talk_end()
            elif cmd == "lang":
                self.on_lang_press(0.2)
            elif cmd == "reconnect":
                self.on_lang_press(config.LONG_PRESS_RECONNECT + 0.1)
            elif cmd == "shutdown":
                self.on_lang_press(config.LONG_PRESS_SHUTDOWN + 0.1)
            else:
                self.on_tap(parts[-1] if cmd == "tap" else parts[0])
        stop.set()
