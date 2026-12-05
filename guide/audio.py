"""Finds (or generates on demand) the audio files for narrations and spoken status messages."""
from pathlib import Path
from typing import Optional

from . import config, tts
from .catalogue import Piece

EXTENSIONS = (".mp3", ".wav", ".ogg")


def find(base: Path) -> Optional[Path]:
    for ext in EXTENSIONS:
        p = base.with_suffix(ext)
        if p.exists():
            return p
    return None


def narration_base(piece_id: str, lang: str, level: int) -> Path:
    return config.AUDIO_DIR / piece_id / f"{lang}_{level}"


def narration(piece: Piece, lang: str, level: int, generate: bool = True) -> Optional[Path]:
    """Recorded or pre-generated file if present; otherwise (optionally) synthesize it now."""
    base = narration_base(piece.id, lang, level)
    found = find(base)
    if found or not generate:
        return found
    text = piece.text(lang, level)
    return tts.synth(text, lang, base) if text else None


def prompt(lang: str, key: str, generate: bool = True) -> Optional[Path]:
    base = config.PROMPT_DIR / f"{lang}_{key}"
    found = find(base)
    if found or not generate:
        return found
    text = config.PROMPTS.get(key, {}).get(lang)
    return tts.synth(text, lang, base) if text else None
