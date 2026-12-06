"""Admin web page (FastAPI), served by the Pi:  python -m guide.admin
Open http://<pi-address>:8000 from a browser on the same network. Protected by HTTP Basic auth."""
import io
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
PHOTO_MAX_BYTES = 8 * 1024 * 1024
PHOTO_EXTS = (".jpg", ".png", ".webp")


def _photo_path(piece_id: str):
    for ext in PHOTO_EXTS:
        p = config.PHOTO_DIR / f"{piece_id}{ext}"
        if p.exists():
            return p
    return None


def _sniff_image(data: bytes):
    """Identify the image type from its first bytes (never trust the file name)."""
    if data[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return None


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
    photo = _photo_path(p.id)
    d["photo"] = photo.stat().st_mtime_ns if photo else None   # doubles as a cache-busting version
    return d


@app.get("/", response_class=HTMLResponse, dependencies=[Depends(auth)])
def index():
    html = (STATIC / "admin.html").read_text(encoding="utf-8")
    # The picture's URL changes whenever the file changes, so a swapped hero.jpg always shows up.
    version = (STATIC / "hero.jpg").stat().st_mtime_ns
    return html.replace("url(/hero.jpg)", f"url(/hero.jpg?v={version})")


@app.get("/hero.jpg", include_in_schema=False)
def hero():
    return FileResponse(STATIC / "hero.jpg", headers={"Cache-Control": "no-cache"})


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
    photo = _photo_path(piece_id)
    if photo:
        photo.unlink()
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


@app.post("/api/photos/{piece_id}", dependencies=[Depends(auth)])
def upload_photo(piece_id: str, file: UploadFile = File(...)):
    """Attach a photo of the piece. Downscaled to 1400 px and stored as JPEG when Pillow is installed."""
    _check(piece_id)
    piece = catalogue.by_id(piece_id)
    if not piece:
        raise HTTPException(404, "Save the piece first")
    data = file.file.read(PHOTO_MAX_BYTES + 1)
    if len(data) > PHOTO_MAX_BYTES:
        raise HTTPException(413, "Photo is larger than 8 MB")
    ext = _sniff_image(data)
    if not ext:
        raise HTTPException(400, "Upload a JPEG, PNG or WebP image")
    try:
        from PIL import Image, ImageOps

        img = ImageOps.exif_transpose(Image.open(io.BytesIO(data)))
        img.thumbnail((1400, 1400))
        buf = io.BytesIO()
        img.convert("RGB").save(buf, "JPEG", quality=85)
        data, ext = buf.getvalue(), ".jpg"
    except ImportError:
        pass  # keep the original bytes
    except Exception:
        raise HTTPException(400, "That file is not a readable image")
    config.PHOTO_DIR.mkdir(parents=True, exist_ok=True)
    old = _photo_path(piece_id)
    if old:
        old.unlink()
    (config.PHOTO_DIR / f"{piece_id}{ext}").write_bytes(data)
    return _describe(piece)


@app.get("/api/photos/{piece_id}", dependencies=[Depends(auth)])
def get_photo(piece_id: str):
    _check(piece_id)
    f = _photo_path(piece_id)
    if not f:
        raise HTTPException(404, "No photo")
    return FileResponse(f, headers={"Cache-Control": "private, max-age=86400"})


@app.delete("/api/photos/{piece_id}", dependencies=[Depends(auth)])
def delete_photo(piece_id: str):
    _check(piece_id)
    f = _photo_path(piece_id)
    if f:
        f.unlink()
    piece = catalogue.by_id(piece_id)
    return _describe(piece) if piece else {"ok": True}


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
