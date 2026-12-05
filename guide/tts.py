"""Offline text to speech with Piper. Used for narrations, status messages and voice answers."""
import logging
import shutil
import subprocess
from pathlib import Path
from typing import Optional

from . import config

log = logging.getLogger("guide.tts")


def synth(text: str, lang: str, out_base: Path) -> Optional[Path]:
    """Synthesize `text`; writes out_base.mp3 (or .wav without ffmpeg). Returns the file or None."""
    model = config.piper_model(lang)
    if not model.exists():
        log.warning("No Piper voice for '%s' (%s missing); run scripts/get_voices.sh", lang, model)
        return None
    out_base.parent.mkdir(parents=True, exist_ok=True)
    wav = out_base.with_suffix(".wav")
    try:
        subprocess.run(
            config.PIPER_CMD + ["--model", str(model), "--output_file", str(wav)],
            input=text.encode("utf-8"), check=True, timeout=300,
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        )
    except (subprocess.SubprocessError, OSError) as exc:
        log.error("Piper failed: %s", getattr(exc, "stderr", None) or exc)
        return None
    if shutil.which("ffmpeg"):
        mp3 = out_base.with_suffix(".mp3")
        r = subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-ac", "1", "-b:a", "64k", str(mp3)]
        )
        if r.returncode == 0:
            wav.unlink(missing_ok=True)
            return mp3
    return wav
