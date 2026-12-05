"""Anonymous usage statistics (SQLite). No visitor identifiers and no question contents are stored."""
import sqlite3
from datetime import datetime, timezone
from typing import Optional

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS taps(ts TEXT, uid TEXT, piece_id TEXT, level INTEGER, lang TEXT);
CREATE TABLE IF NOT EXISTS listens(ts TEXT, piece_id TEXT, seconds REAL);
CREATE TABLE IF NOT EXISTS questions(ts TEXT, piece_id TEXT, answered INTEGER);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Stats:
    def __init__(self, path=config.DB_FILE):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as c:
            c.executescript(SCHEMA)

    def _conn(self):
        return sqlite3.connect(self.path, timeout=5)

    def log_tap(self, uid: str, piece_id: Optional[str], level: int = 0, lang: str = ""):
        with self._conn() as c:
            c.execute("INSERT INTO taps VALUES (?,?,?,?,?)", (_now(), uid, piece_id, level, lang))

    def log_listen(self, piece_id: str, seconds: float):
        with self._conn() as c:
            c.execute("INSERT INTO listens VALUES (?,?,?)", (_now(), piece_id, round(seconds, 1)))

    def log_question(self, piece_id: str, answered: bool):
        with self._conn() as c:
            c.execute("INSERT INTO questions VALUES (?,?,?)", (_now(), piece_id, int(answered)))

    def summary(self) -> dict:
        with self._conn() as c:
            rows = c.execute(
                """SELECT t.piece_id, COUNT(*) AS taps,
                          (SELECT ROUND(AVG(seconds),1) FROM listens l WHERE l.piece_id=t.piece_id),
                          (SELECT COUNT(*) FROM questions q WHERE q.piece_id=t.piece_id)
                   FROM taps t WHERE t.piece_id IS NOT NULL
                   GROUP BY t.piece_id ORDER BY taps DESC"""
            ).fetchall()
            unknown = c.execute("SELECT COUNT(*) FROM taps WHERE piece_id IS NULL").fetchone()[0]
        return {
            "pieces": [
                {"piece_id": r[0], "taps": r[1], "avg_listen_seconds": r[2], "questions": r[3]} for r in rows
            ],
            "unknown_taps": unknown,
        }
