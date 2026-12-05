"""Pre-generate all narrations and spoken messages with Piper so taps never wait for synthesis.

    python -m guide.build_audio            # only what is missing
    python -m guide.build_audio --force    # regenerate everything (recordings you uploaded are kept
                                           # unless they have the same name as a generated file)
"""
import argparse
import logging

from . import audio, config
from .catalogue import Catalogue


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--skip-prompts", action="store_true")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    made = missing = 0

    def handle(path_now, make):
        nonlocal made, missing
        if path_now and not args.force:
            return
        if path_now and args.force:
            path_now.unlink(missing_ok=True)
        if make():
            made += 1
        else:
            missing += 1

    for piece in Catalogue().pieces():
        for lang, texts in piece.levels.items():
            for level, text in enumerate(texts, 1):
                if text.strip():
                    handle(audio.find(audio.narration_base(piece.id, lang, level)),
                           lambda p=piece, l=lang, n=level: audio.narration(p, l, n))
    if not args.skip_prompts:
        for key in config.PROMPTS:
            for lang in config.LANGUAGES:
                handle(audio.find(config.PROMPT_DIR / f"{lang}_{key}"), lambda k=key, l=lang: audio.prompt(l, k))
    print(f"generated {made} files, {missing} could not be generated")


if __name__ == "__main__":
    main()
