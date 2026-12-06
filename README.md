# TapTale – Gallery Guide (Raspberry Pi)

TapTale is a phone-free guide: tap the device on a card next to a piece, hear its narration in Bluetooth headphones. No phone, camera or screen.
Implements proposal v2: tap and listen (offline), beep, several languages, layered content, admin web page,
anonymous statistics, and push-to-talk voice questions (bonus).

## What you get

```
guide/main.py       the guide service (tap logic, languages, buttons, voice, shutdown)
guide/inputs.py     RC522 polling, buttons, and a keyboard simulator
guide/player.py     persistent mpv player + generated confirmation beep
guide/voice.py      record -> speech-to-text -> grounded answer -> Piper -> headphones
guide/admin.py      admin page (FastAPI) + guide/static/admin.html
guide/build_audio.py  pre-generate all narrations / spoken messages
content/catalogue.json  pieces, card UIDs, texts (2 sample pieces included)
scripts/            install.sh, get_voices.sh, pair_headphones.sh
systemd/            user services: guide + admin start at power-on
tests/              pytest suite (runs on any PC)
```

## 1. Try it on your PC first (no hardware)

```bash
pip install -r requirements-dev.txt
python -m guide.main --simulate        # type 1111111111 (tap), again (level 2), lang, 2222222222, quit
ADMIN_PASSWORD=test python -m guide.admin   # http://localhost:8000  (user: curator)
pytest
```
Without mpv/Piper the simulator logs what it would play. With mpv installed you hear real files.

## 2. Wiring (physical header pins, from the proposal)

| RC522 | Pi pin | | Button | Pi pins |
|---|---|---|---|---|
| 3.3V | 1 | | Talk (GPIO 17) | 11 and 9 (GND) |
| GND | 6 | | Language / pairing (GPIO 27) | 13 and 14 (GND) |
| SDA | 24 | | | |
| SCK | 23 | | | |
| MOSI | 19 | | | |
| MISO | 21 | | | |
| RST | 22 | | | |

RC522 on **3.3 V only**. IRQ unconnected. Buttons need no resistors.

## 3. Install on the Pi

1. Flash Raspberry Pi OS 64-bit, enable SSH, copy this folder to the Pi.
2. `bash scripts/install.sh` (packages, SPI, virtualenv, settings file, services).
3. `bash scripts/get_voices.sh` (Piper voices: French, Arabic, English).
4. Put the headphones in pairing mode: `bash scripts/pair_headphones.sh`.
5. Check the sound: `mpv content/prompts/x.mp3` after step 6, or `speaker-test`/any MP3.
6. `.venv/bin/python -m guide.build_audio` pre-generates narrations and spoken messages.
7. `systemctl --user start rfid-guide rfid-admin`. From then on both start at power-on.

Edit `~/.config/rfid-guide.env` for the admin password (generated), `BLUETOOTH_MAC`, and API keys.
Services are *user* services on purpose: Bluetooth audio lives in the user's PipeWire session.

## 4. Add content

Open `http://<pi-address>:8000` (user `curator`, password from the env file):
**New piece** -> number -> **Tap card to register** (tap the card on the device) -> titles and texts per
language, one box per detail level -> **Save** -> **Generate missing audio** (Piper), or **Upload recording**
for human narration. Changes apply on the next tap. Editing a text removes that level's old audio.
A piece with no text in the visitor's language falls back to the first language that has some.

## 5. Using the device

| Action | Result |
|---|---|
| Tap card | beep, then narration level 1 |
| Tap the same card again (after lifting it) | next level, then loops |
| Unknown card | "no commentary yet", logged |
| Language button, short press | next language, announced |
| Language button, 1.5-6 s | reconnect the Bluetooth headphones |
| Language button, over 6 s | spoken notice, then clean shutdown |
| Hold talk button | ask about the last piece tapped; release to get the answer |

A new "visit" (language and detail levels reset) starts after 15 minutes without activity.

### Testing without buttons (keyboard keys)
Stop the background service, then run the guide by hand in a terminal on the Pi:
`systemctl --user stop rfid-guide` and `.venv/bin/python -m guide.main -k -v`.
Keys (click the terminal window first): `l` next language, `t` start/stop a voice question,
`b` reconnect headphones, `p` twice = power off, `h` help, `q` quit.

## 6. Voice questions

* Speech to text: `pip install -r requirements-voice.txt` (local faster-whisper) or `STT_BACKEND=openai` with
  `STT_URL`/`STT_API_KEY` for any OpenAI-compatible endpoint.
* Answers: `LLM_BACKEND=anthropic` with `ANTHROPIC_API_KEY` (model `LLM_MODEL`, default `claude-haiku-5-5`),
  or `LLM_BACKEND=ollama` for a laptop on the network (`OLLAMA_URL`, `LLM_MODEL`).
* Grounding: the model gets only the piece's fact sheet (or its narration texts) and must answer `NO_INFO`
  otherwise, which is replaced by the spoken "I don't have that information".
* Privacy: recordings are deleted right after transcription; statistics only count that a question was asked.
* No network: the guide says voice questions are unavailable; narration is unaffected.

## 7. Measuring the success criteria

`journalctl --user -u rfid-guide -f` shows each tap. Use the **Usage** dialog for taps and average listening time.
Time tap-to-sound with a phone video; time power-on to the welcome message; run the 50-question set by hand.

## Things I could not test here

This was built and tested without a Pi, so please check on the real hardware: the `mfrc522` library API
(`SimpleMFRC522.read_id_no_block`), Piper's command line (`PIPER_CMD` lets you adapt it), Bluetooth headset
profile switching during recording, and the Pi 5 GPIO swap. The card UID is whatever the reader returns
(a decimal number); registering by tapping avoids any format worries. Keep the admin page on a trusted network.
