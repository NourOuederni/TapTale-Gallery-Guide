"""Central configuration. Every value can be overridden with an environment variable."""
import os
from pathlib import Path

BASE_DIR = Path(os.environ.get("GUIDE_HOME", Path(__file__).resolve().parent.parent))
CONTENT_DIR = BASE_DIR / "content"
AUDIO_DIR = CONTENT_DIR / "audio"          # audio/<piece_id>/<lang>_<level>.mp3
PHOTO_DIR = CONTENT_DIR / "photos"         # photos/<piece_id>.jpg|png|webp (shown in the admin page)
PROMPT_DIR = CONTENT_DIR / "prompts"       # prompts/<lang>_<key>.mp3 (spoken status messages)
CATALOGUE_FILE = CONTENT_DIR / "catalogue.json"
STATE_DIR = BASE_DIR / "state"
DB_FILE = STATE_DIR / "usage.db"
LAST_UID_FILE = STATE_DIR / "last_uid.json"  # lets the admin page "register by tapping"
TMP_DIR = STATE_DIR / "tmp"

# ---- Languages (order = order of the language button) ----------------------
LANGUAGES = [l.strip() for l in os.environ.get("GUIDE_LANGUAGES", "fr,ar,en").split(",") if l.strip()]
DEFAULT_LANGUAGE = os.environ.get("GUIDE_DEFAULT_LANGUAGE", LANGUAGES[0])
LANGUAGE_LABELS = {"fr": "Français", "ar": "العربية", "en": "English"}   # for the admin page
LANGUAGE_NAMES_EN = {"fr": "French", "ar": "Arabic", "en": "English"}    # for the language model
RTL_LANGUAGES = {"ar", "he", "fa", "ur"}

# ---- GPIO (BCM numbers; physical pins 11 and 13 on the 40-pin header) -------
PIN_TALK = int(os.environ.get("PIN_TALK", 17))
PIN_LANG = int(os.environ.get("PIN_LANG", 27))
# Language button: short press = next language, 1.5-6 s = reconnect headphones, >6 s = shut down
LONG_PRESS_RECONNECT = 1.5
LONG_PRESS_SHUTDOWN = 6.0

# ---- Behaviour --------------------------------------------------------------
POLL_INTERVAL = 0.1        # seconds between RFID polls
CARD_REMOVED_GAP = 0.8     # card must be away this long before the same card counts as a new tap
SESSION_TIMEOUT = 15 * 60  # idle seconds before a new "visit" starts (detail levels and language reset)
BLUETOOTH_MAC = os.environ.get("BLUETOOTH_MAC", "")  # optional; otherwise the first paired device

# ---- Text to speech (Piper) --------------------------------------------------
PIPER_CMD = os.environ.get("PIPER_CMD", "python3 -m piper").split()
PIPER_DIR = Path(os.environ.get("PIPER_VOICES", Path.home() / "piper-voices"))
_PIPER_DEFAULTS = {
    "fr": "fr_FR-siwis-medium.onnx",
    "ar": "ar_JO-kareem-medium.onnx",
    "en": "en_US-lessac-medium.onnx",
}


def piper_model(lang: str) -> Path:
    name = os.environ.get(f"PIPER_MODEL_{lang.upper()}", _PIPER_DEFAULTS.get(lang, f"{lang}.onnx"))
    return PIPER_DIR / name


# ---- Voice questions (bonus) --------------------------------------------------
VOICE_ENABLED = os.environ.get("VOICE_ENABLED", "1") == "1"
STT_BACKEND = os.environ.get("STT_BACKEND", "faster-whisper")   # faster-whisper | openai
WHISPER_MODEL = os.environ.get("WHISPER_MODEL", "small")
STT_URL = os.environ.get("STT_URL", "https://api.openai.com/v1")  # OpenAI-compatible server
STT_API_KEY = os.environ.get("STT_API_KEY", "")
STT_MODEL = os.environ.get("STT_MODEL", "whisper-1")
LLM_BACKEND = os.environ.get("LLM_BACKEND", "anthropic")        # anthropic | ollama
LLM_MODEL = os.environ.get("LLM_MODEL", "claude-haiku-5-5")
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
MIN_RECORDING_SECONDS = 0.6
NETWORK_TIMEOUT = 15

# ---- Admin page ---------------------------------------------------------------
ADMIN_USER = os.environ.get("ADMIN_USER", "curator")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")  # REQUIRED to start the admin page
ADMIN_PORT = int(os.environ.get("ADMIN_PORT", 8000))

# ---- Spoken status messages (generated once with Piper, then cached) -----------
PROMPTS = {
    "welcome": {
        "fr": "Bienvenue. Approchez l'appareil de la carte placée à côté d'une œuvre pour écouter son commentaire.",
        "ar": "مرحبًا بكم. قرّبوا الجهاز من البطاقة المجاورة لأي قطعة لسماع الشرح.",
        "en": "Welcome. Hold the device against the card next to any piece to hear its story.",
    },
    "language_name": {"fr": "Français.", "ar": "العربية.", "en": "English."},
    "unknown_card": {
        "fr": "Cette œuvre n'a pas encore de commentaire.",
        "ar": "لا يوجد شرح لهذه القطعة حتى الآن.",
        "en": "This piece has no commentary yet.",
    },
    "tap_first": {
        "fr": "Approchez d'abord l'appareil de la carte d'une œuvre, puis posez votre question.",
        "ar": "قرّبوا الجهاز أولًا من بطاقة قطعة ثم اطرحوا سؤالكم.",
        "en": "First tap the card of a piece, then ask your question.",
    },
    "voice_unavailable": {
        "fr": "Les questions vocales ne sont pas disponibles ici.",
        "ar": "الأسئلة الصوتية غير متاحة هنا.",
        "en": "Voice questions are not available here.",
    },
    "no_understand": {
        "fr": "Je n'ai pas compris. Maintenez le bouton et réessayez.",
        "ar": "لم أفهم سؤالكم. اضغطوا على الزر وأعيدوا المحاولة.",
        "en": "I did not catch that. Hold the button and try again.",
    },
    "dont_know": {
        "fr": "Je n'ai pas cette information.",
        "ar": "ليست لدي هذه المعلومة.",
        "en": "I don't have that information.",
    },
    "reconnecting": {
        "fr": "Reconnexion du casque.",
        "ar": "جارٍ إعادة الاتصال بالسماعات.",
        "en": "Reconnecting the headphones.",
    },
    "shutdown": {
        "fr": "Extinction de l'appareil.",
        "ar": "جارٍ إيقاف الجهاز.",
        "en": "Shutting down.",
    },
}
