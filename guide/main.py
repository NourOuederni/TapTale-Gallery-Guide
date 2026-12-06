"""The guide service: tap a card, hear the narration. Run with:  python -m guide.main [--simulate]"""
import argparse
import json
import logging
import os
import signal
import sys
import threading
import time
from typing import Optional

from . import audio, config, system
from .catalogue import Catalogue, Piece
from .stats import Stats
from .voice import NotUnderstood, VoiceAssistant, VoiceUnavailable

log = logging.getLogger("guide")


def write_last_uid(uid: str):
    """Lets the admin page pick up the card that was just tapped (to register new cards)."""
    config.STATE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = config.LAST_UID_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps({"uid": uid, "ts": time.time()}))
    os.replace(tmp, config.LAST_UID_FILE)


class Guide:
    def __init__(self, catalogue: Catalogue, player, stats: Stats, voice: Optional[VoiceAssistant] = None):
        self.catalogue, self.player, self.stats, self.voice = catalogue, player, stats, voice
        self.language = config.DEFAULT_LANGUAGE
        self.counts = {}            # uid -> number of taps this visit (selects the detail level)
        self.current: Optional[Piece] = None
        self._listening_to: Optional[str] = None
        self._recording = False
        self._last_activity = time.time()
        self._lock = threading.RLock()

    # ---- helpers -----------------------------------------------------------
    def _new_visit_if_idle(self):
        if time.time() - self._last_activity > config.SESSION_TIMEOUT:
            log.info("idle for a while: starting a new visit")
            self.counts.clear()
            self.current = None
            self.language = config.DEFAULT_LANGUAGE
        self._last_activity = time.time()

    def _finish_listen(self):
        if self._listening_to:
            seconds = self.player.last_play_seconds()
            if seconds > 1:
                self.stats.log_listen(self._listening_to, seconds)
            self._listening_to = None

    def say(self, key: str, beep: bool = False):
        """Play a spoken status message in the current language (falls back to a beep)."""
        path = audio.prompt(self.language, key)
        if path:
            self.player.play(path, beep=beep)
        else:
            self.player.beep()

    # ---- events ------------------------------------------------------------
    def welcome(self):
        self.say("welcome")

    def on_tap(self, uid: str):
        with self._lock:
            self._new_visit_if_idle()
            self._finish_listen()
            write_last_uid(uid)
            piece = self.catalogue.by_uid(uid)
            lang = piece.effective_language(self.language) if piece else None
            if not piece or not lang:
                log.info("tap %s: unknown card or no content", uid)
                self.stats.log_tap(uid, piece.id if piece else None)
                self.say("unknown_card", beep=True)
                return
            count = self.counts.get(uid, 0)
            level = count % piece.n_levels(lang) + 1   # 1st tap = level 1, 2nd tap = level 2, then loop
            path = audio.narration(piece, lang, level)
            if not path:
                log.error("no audio and no way to generate it for %s %s_%d", piece.id, lang, level)
                self.say("unknown_card", beep=True)
                return
            self.counts[uid] = count + 1
            self.current = piece
            self.stats.log_tap(uid, piece.id, level, lang)
            self._listening_to = piece.id
            log.info("tap %s -> piece %s, %s, level %d", uid, piece.id, lang, level)
            self.player.play(path, beep=True)

    def on_lang_press(self, duration: float):
        with self._lock:
            self._new_visit_if_idle()
            if duration >= config.LONG_PRESS_SHUTDOWN:
                self.say("shutdown")
                self.player.wait_until_idle(10)
                system.shutdown()
            elif duration >= config.LONG_PRESS_RECONNECT:
                self.say("reconnecting")
                threading.Thread(target=self._reconnect, daemon=True).start()
            else:
                langs = config.LANGUAGES
                self.language = langs[(langs.index(self.language) + 1) % len(langs)]
                log.info("language -> %s", self.language)
                self.say("language_name")

    def _reconnect(self):
        ok = system.reconnect_bluetooth()
        log.info("bluetooth reconnect: %s", "ok" if ok else "failed")
        if ok:
            self.say("language_name")

    def on_talk_start(self):
        with self._lock:
            self._new_visit_if_idle()
            self._recording = False
            if not self.voice:
                return self.say("voice_unavailable")
            if not self.current:
                return self.say("tap_first")
            try:
                self.player.stop()
                self.voice.start_recording()
                self._recording = True
            except VoiceUnavailable as exc:
                log.warning("cannot record: %s", exc)
                self.say("voice_unavailable")

    def on_talk_end(self):
        with self._lock:
            if not self._recording:
                return
            self._recording = False
            wav = self.voice.stop_recording()
            piece = self.current
        if wav and piece:
            threading.Thread(target=self._answer, args=(wav, piece), daemon=True).start()

    def _answer(self, wav, piece: Piece):
        fact_lang = piece.effective_language(self.language) or self.language
        try:
            out = self.voice.answer(wav, piece, self.language, fact_lang)
            self.stats.log_question(piece.id, True)
            self.player.play(out)
        except NotUnderstood:
            self.stats.log_question(piece.id, False)
            self.say("no_understand")
        except VoiceUnavailable as exc:
            log.warning("voice question failed: %s", exc)
            self.stats.log_question(piece.id, False)
            self.say("voice_unavailable")


def main():
    ap = argparse.ArgumentParser(description="TapTale guide service")
    ap.add_argument("--simulate", action="store_true", help="no hardware: type card UIDs in the terminal")
    ap.add_argument("-k", "--keyboard", action="store_true",
                    help="real RC522 reader, but keyboard keys instead of the GPIO buttons")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for d in (config.STATE_DIR, config.TMP_DIR, config.AUDIO_DIR, config.PROMPT_DIR):
        d.mkdir(parents=True, exist_ok=True)

    from .player import Player

    player = Player(simulate=args.simulate)
    guide = Guide(Catalogue(), player, Stats(), VoiceAssistant() if config.VOICE_ENABLED else None)
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())

    if not args.simulate and not system.bluetooth_sink_present():
        log.info("Waiting for the Bluetooth headphones...")
        if not system.wait_for_bluetooth_sink(20):
            system.reconnect_bluetooth()
    guide.welcome()
    log.info("Guide ready. Languages: %s (current: %s)", config.LANGUAGES, guide.language)

    if args.simulate:
        from .inputs import SimulatedConsole

        SimulatedConsole(guide.on_tap, guide.on_talk_start, guide.on_talk_end, guide.on_lang_press).run(stop)
    else:
        from .inputs import Buttons, CardReader, KeyboardButtons, run_reader

        keys_thread = None
        if args.keyboard:
            if not sys.stdin.isatty():
                raise SystemExit("--keyboard needs an interactive terminal (stop the background service first)")
            keys = KeyboardButtons(guide.on_talk_start, guide.on_talk_end, guide.on_lang_press, stop.set)
            keys_thread = threading.Thread(target=keys.run, args=(stop,))
            keys_thread.start()
            print(KeyboardButtons.HELP, file=sys.stderr)
        else:
            buttons = Buttons(guide.on_talk_start, guide.on_talk_end, guide.on_lang_press)  # noqa: F841
        try:
            run_reader(CardReader(), guide.on_tap, stop)
        finally:
            stop.set()
            if keys_thread:
                keys_thread.join(2)  # lets the terminal be restored
    player.close()


if __name__ == "__main__":
    main()
