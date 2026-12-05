#!/usr/bin/env bash
# Downloads the Piper voices (French, Arabic, English) into ~/piper-voices. Needs internet once.
set -euo pipefail
DIR="${PIPER_VOICES:-$HOME/piper-voices}"
BASE="https://huggingface.co/rhasspy/piper-voices/resolve/main"
mkdir -p "$DIR"
get() { # path-in-repo
  for ext in onnx onnx.json; do
    [ -f "$DIR/$(basename "$1").$ext" ] || curl -L --fail -o "$DIR/$(basename "$1").$ext" "$BASE/$1.$ext"
  done
}
get fr/fr_FR/siwis/medium/fr_FR-siwis-medium
get ar/ar_JO/kareem/medium/ar_JO-kareem-medium
get en/en_US/lessac/medium/en_US-lessac-medium
echo "Voices in $DIR"
