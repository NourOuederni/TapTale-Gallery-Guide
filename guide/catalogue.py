"""The catalogue: which card (UID) belongs to which piece, and its texts per language.

Stored as human-readable JSON in content/catalogue.json:
{"pieces": [{"id": "0042", "uid": "123456789",
             "title":  {"fr": "...", "en": "..."},
             "levels": {"fr": ["level 1 text", "level 2 text"], "en": [...]},
             "facts":  {"fr": "approved fact sheet for voice questions", ...}}]}
The guide re-reads the file whenever it changes, so edits from the admin page apply immediately.
"""
import json
import os
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

from . import config

ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")


@dataclass
class Piece:
    id: str
    uid: str
    title: Dict[str, str]
    levels: Dict[str, List[str]]
    facts: Dict[str, str]

    def effective_language(self, lang: str) -> Optional[str]:
        """The wanted language if the piece has content in it, else the first language that has."""
        for candidate in [lang] + config.LANGUAGES:
            if self.levels.get(candidate):
                return candidate
        return None

    def n_levels(self, lang: str) -> int:
        return len(self.levels.get(lang, []))

    def text(self, lang: str, level: int) -> str:
        items = self.levels.get(lang, [])
        return items[level - 1].strip() if 1 <= level <= len(items) else ""

    def fact_sheet(self, lang: str) -> str:
        """Approved facts for voice questions. Falls back to the narration texts."""
        sheet = (self.facts.get(lang) or "").strip()
        if sheet:
            return sheet
        return "\n\n".join(t for t in self.levels.get(lang, []) if t.strip())

    def display_title(self, lang: str) -> str:
        return self.title.get(lang) or next((t for t in self.title.values() if t), self.id)

    def to_dict(self) -> dict:
        return {"id": self.id, "uid": self.uid, "title": self.title, "levels": self.levels, "facts": self.facts}

    @staticmethod
    def from_dict(d: dict) -> "Piece":
        return Piece(
            id=str(d["id"]),
            uid=str(d.get("uid", "")).strip(),
            title={k: str(v) for k, v in (d.get("title") or {}).items()},
            levels={k: [str(t) for t in v] for k, v in (d.get("levels") or {}).items()},
            facts={k: str(v) for k, v in (d.get("facts") or {}).items()},
        )


class Catalogue:
    def __init__(self, path: Path = config.CATALOGUE_FILE):
        self.path = Path(path)
        self._lock = threading.Lock()
        self._mtime = None
        self._pieces: List[Piece] = []

    def _reload_if_needed(self):
        try:
            mtime = self.path.stat().st_mtime_ns
        except FileNotFoundError:
            self._pieces, self._mtime = [], None
            return
        if mtime != self._mtime:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self._pieces = [Piece.from_dict(p) for p in data.get("pieces", [])]
            self._mtime = mtime

    def pieces(self) -> List[Piece]:
        with self._lock:
            self._reload_if_needed()
            return list(self._pieces)

    def by_uid(self, uid: str) -> Optional[Piece]:
        uid = str(uid).strip()
        return next((p for p in self.pieces() if p.uid and p.uid == uid), None)

    def by_id(self, piece_id: str) -> Optional[Piece]:
        return next((p for p in self.pieces() if p.id == piece_id), None)

    def save(self, pieces: List[Piece]):
        """Atomic write so the guide never reads a half-written file."""
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(
                json.dumps({"pieces": [p.to_dict() for p in pieces]}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            os.replace(tmp, self.path)
            self._mtime = None  # force reload
