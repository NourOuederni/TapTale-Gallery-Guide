"""Admin web page (FastAPI), served by the Pi:  python -m guide.admin
Open http://<pi-address>:8000 from a browser on the same network. Protected by HTTP Basic auth."""
import json
import secrets
import shutil
import sys
import time
from pathlib import Path

from fastapi import Depends, FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials

from . import audio, config
from .catalogue import ID_RE, Catalogue, Piece
from .stats import Stats

app = FastAPI(title="RFID Audio Guide admin")
security = HTTPBasic()
catalogue = Catalogue()
STATIC = Path(__file__).parent / "static"
ALLOWED_UPLOADS = {".mp3", ".wav", ".ogg"}


def auth(creds: HTTPBasicCredentials = Depends(security)):
    ok = config.ADMIN_PASSWORD and secrets.compare_digest(creds.password, config.ADMIN_PASSWORD) \
        and secrets.compare_digest(creds.username, config.ADMIN_USER)
    if not ok:
        raise HTTPException(401, "Wrong user or password", headers={"WWW-Authenticate": "Basic"})


def _check(piece_id: str, lang: str = None, level: int = None):
    if not ID_RE.match(piece_id):
        raise HTTPException(400, "Piece id: letters, digits, - and _ only (max 32)")
    if lang is not None and lang not in config.LANGUAGES:
        raise HTTPException(400, f"Unknown language '{lang}'")
    if level is not None and not 1 <= level <= 20:
        raise HTTPException(400, "Level must be between 1 and 20")


def _describe(p: Piece) -> dict:
    d = p.to_dict()
    d["audio"] = {
        lang: [audio.find(audio.narration_base(p.id, lang, n)) is not None for n in range(1, len(texts) + 1)]
        for lang, texts in p.levels.items()
    }
    return d


@app.get("/", response_class=HTMLResponse, dependencies=[Depends(auth)])
def index():
    return (STATIC / "admin.html").read_text(encoding="utf-8")


@app.get("/api/config", dependencies=[Depends(auth)])
def get_config():
    return {"languages": config.LANGUAGES, "labels": config.LANGUAGE_LABELS, "rtl": sorted(config.RTL_LANGUAGES)}


@app.get("/api/pieces", dependencies=[Depends(auth)])
def list_pieces():
    return [_describe(p) for p in catalogue.pieces()]


@app.put("/api/pieces/{piece_id}", dependencies=[Depends(auth)])
def save_piece(piece_id: str, body: dict):
    _check(piece_id)
    body["id"] = piece_id
    piece = Piece.from_dict(body)
    for lang in list(piece.levels) + list(piece.title) + list(piece.facts):
        if lang not in config.LANGUAGES:
            raise HTTPException(400, f"Unknown language '{lang}'")
    others = [p for p in catalogue.pieces() if p.id != piece_id]
    clash = next((p for p in others if piece.uid and p.uid == piece.uid), None)
    if clash:
        raise HTTPException(409, f"That card is already attached to piece {clash.id}")
    # Text changed => the generated audio is stale: remove it so it is regenerated (uploads are kept
    # only when the text of that level is unchanged).
    old = catalogue.by_id(piece_id)
    if old:
        for lang, texts in old.levels.items():
            for n, text in enumerate(texts, 1):
                if piece.text(lang, n) != text.strip():
                    f = audio.find(audio.narration_base(piece_id, lang, n))
                    if f:
                        f.unlink()
    catalogue.save(others + [piece] if not old else [piece if p.id == piece_id else p for p in catalogue.pieces()])
    return _describe(piece)


@app.delete("/api/pieces/{piece_id}", dependencies=[Depends(auth)])
def delete_piece(piece_id: str):
    _check(piece_id)
    catalogue.save([p for p in catalogue.pieces() if p.id != piece_id])
    shutil.rmtree(config.AUDIO_DIR / piece_id, ignore_errors=True)
    return {"deleted": piece_id}


@app.post("/api/pieces/{piece_id}/generate", dependencies=[Depends(auth)])
def generate(piece_id: str):
    """Synthesize every missing narration of the piece with Piper."""
    _check(piece_id)
    piece = catalogue.by_id(piece_id)
    if not piece:
        raise HTTPException(404, "Save the piece first")
    failed = 0
    for lang, texts in piece.levels.items():
        for n, text in enumerate(texts, 1):
            if text.strip() and not audio.narration(piece, lang, n):
                failed += 1
    if failed:
        raise HTTPException(500, f"{failed} file(s) could not be generated. Is Piper installed with the voices?")
    return _describe(piece)


@app.post("/api/audio/{piece_id}/{lang}/{level}", dependencies=[Depends(auth)])
def upload_audio(piece_id: str, lang: str, level: int, file: UploadFile = File(...)):
    _check(piece_id, lang, level)
    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED_UPLOADS:
        raise HTTPException(400, "Upload an .mp3, .wav or .ogg file")
    base = audio.narration_base(piece_id, lang, level)
    base.parent.mkdir(parents=True, exist_ok=True)
    old = audio.find(base)
    if old:
        old.unlink()
    with open(base.with_suffix(ext), "wb") as out:
        shutil.copyfileobj(file.file, out)
    return {"ok": True}


@app.get("/api/audio/{piece_id}/{lang}/{level}", dependencies=[Depends(auth)])
def get_audio(piece_id: str, lang: str, level: int):
    _check(piece_id, lang, level)
    f = audio.find(audio.narration_base(piece_id, lang, level))
    if not f:
        raise HTTPException(404, "No audio yet")
    return FileResponse(f)


@app.get("/api/last-uid", dependencies=[Depends(auth)])
def last_uid():
    try:
        data = json.loads(config.LAST_UID_FILE.read_text())
    except (FileNotFoundError, ValueError):
        return {"uid": None, "ts": 0, "known": None}
    piece = catalogue.by_uid(data["uid"])
    return {**data, "known": piece.id if piece else None, "now": time.time()}


@app.get("/api/stats", dependencies=[Depends(auth)])
def get_stats():
    return Stats().summary()


def main():
    import uvicorn

    if not config.ADMIN_PASSWORD:
        sys.exit("Set ADMIN_PASSWORD (e.g. in ~/.config/rfid-guide.env) before starting the admin page.")
    config.STATE_DIR.mkdir(parents=True, exist_ok=True)
    uvicorn.run(app, host="0.0.0.0", port=config.ADMIN_PORT, log_level="warning")


if __name__ == "__main__":
    main()
