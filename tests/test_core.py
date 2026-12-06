import json

import sys
from pathlib import Path

import pytest

# Run everything in a temporary copy of the content so tests never touch real data
@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("GUIDE_HOME", str(tmp_path))
    (tmp_path / "content").mkdir()
    cat = {"pieces": [
        {"id": "p1", "uid": "111", "title": {"en": "One"},
         "levels": {"en": ["a", "b"], "fr": ["a-fr"]}, "facts": {}},
        {"id": "p2", "uid": "222", "title": {}, "levels": {"en": ["only"]}, "facts": {}},
    ]}
    (tmp_path / "content" / "catalogue.json").write_text(json.dumps(cat))
    for m in [m for m in sys.modules if m == "guide" or m.startswith("guide.")]:
        del sys.modules[m]
    monkeypatch.setenv("GUIDE_LANGUAGES", "en,fr,ar")
    return tmp_path


class FakePlayer:
    def __init__(self): self.played = []
    def play(self, path, beep=False): self.played.append((Path(path).name, beep))
    def beep(self): self.played.append(("BEEP", False))
    def stop(self): pass
    def last_play_seconds(self): return 5.0
    def wait_until_idle(self, t=0): pass


def make_guide(env, monkeypatch):
    from guide import audio, config
    from guide.catalogue import Catalogue
    from guide.main import Guide
    from guide.stats import Stats

    # stand-in for Piper: create an empty file where the audio should be
    def fake_synth(text, lang, base):
        base.parent.mkdir(parents=True, exist_ok=True)
        p = base.with_suffix(".mp3"); p.write_bytes(b"x"); return p
    monkeypatch.setattr("guide.tts.synth", fake_synth)
    player = FakePlayer()
    return Guide(Catalogue(), player, Stats(), voice=None), player, Stats


def test_levels_cycle_and_unknown(env, monkeypatch):
    g, player, _ = make_guide(env, monkeypatch)
    g.on_tap("111"); g.on_tap("111"); g.on_tap("111")
    assert [n for n, _ in player.played] == ["en_1.mp3", "en_2.mp3", "en_1.mp3"]
    assert all(beep for _, beep in player.played)
    player.played.clear()
    g.on_tap("999")
    assert player.played[0][0] == "en_unknown_card.mp3"


def test_language_button_and_fallback(env, monkeypatch):
    g, player, _ = make_guide(env, monkeypatch)
    g.on_lang_press(0.2)                      # en -> fr
    assert g.language == "fr"
    g.on_tap("111"); assert player.played[-1][0] == "fr_1.mp3"
    g.on_tap("222"); assert player.played[-1][0] == "en_1.mp3"   # no French text: falls back
    g.on_lang_press(0.2); g.on_lang_press(0.2)
    assert g.language == "en"                 # wraps around


def test_stats_and_last_uid(env, monkeypatch):
    g, _, Stats = make_guide(env, monkeypatch)
    from guide import config
    g.on_tap("111"); g.on_tap("999")
    g.on_tap("222")                           # finishes listening to p1 -> logs it
    s = Stats().summary()
    assert s["unknown_taps"] == 1
    assert {p["piece_id"] for p in s["pieces"]} == {"p1", "p2"}
    assert json.loads(config.LAST_UID_FILE.read_text())["uid"] == "222"


def test_new_visit_after_idle(env, monkeypatch):
    g, player, _ = make_guide(env, monkeypatch)
    from guide import config
    g.on_tap("111"); g.on_lang_press(0.2)
    g._last_activity -= config.SESSION_TIMEOUT + 1
    g.on_tap("111")
    assert g.language == config.DEFAULT_LANGUAGE and player.played[-1][0] == "en_1.mp3"


def test_catalogue_reload_and_save(env):
    from guide.catalogue import Catalogue, Piece
    c = Catalogue()
    assert c.by_uid("111").id == "p1"
    c.save([Piece.from_dict({"id": "x", "uid": "5", "levels": {"en": ["t"]}})])
    assert c.by_uid("5").id == "x" and c.by_uid("111") is None


def test_admin_api(env, monkeypatch):
    monkeypatch.setenv("ADMIN_PASSWORD", "pw")
    from fastapi.testclient import TestClient
    from guide import admin
    c = TestClient(admin.app); ok = ("curator", "pw")
    assert c.get("/api/pieces").status_code == 401
    assert c.get("/api/pieces", auth=("curator", "bad")).status_code == 401
    assert len(c.get("/api/pieces", auth=ok).json()) == 2
    body = {"uid": "333", "title": {"en": "New"}, "levels": {"en": ["hello"]}}
    assert c.put("/api/pieces/p3", json=body, auth=ok).status_code == 200
    assert c.put("/api/pieces/p4", json={**body}, auth=ok).status_code == 409   # same card twice
    assert c.put("/api/pieces/../x", json=body, auth=ok).status_code in (400, 404)
    assert c.put("/api/pieces/bad id", json=body, auth=ok).status_code == 400
    assert c.put("/api/pieces/p5", json={"levels": {"zz": ["x"]}}, auth=ok).status_code == 400
    up = c.post("/api/audio/p3/en/1", files={"file": ("a.mp3", b"abc")}, auth=ok)
    assert up.status_code == 200
    assert c.get("/api/pieces", auth=ok).json()[-1]["audio"]["en"] == [True]
    assert c.post("/api/audio/p3/en/1", files={"file": ("a.exe", b"abc")}, auth=ok).status_code == 400
    assert c.get("/api/stats", auth=ok).status_code == 200
    assert c.delete("/api/pieces/p3", auth=ok).status_code == 200


def test_admin_photos(env, monkeypatch):
    import base64
    monkeypatch.setenv("ADMIN_PASSWORD", "pw")
    from fastapi.testclient import TestClient
    from guide import admin
    png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")
    c = TestClient(admin.app); ok = ("curator", "pw")
    assert c.post("/api/photos/p1", files={"file": ("a.png", png)}, auth=ok).json()["photo"]
    assert c.get("/api/photos/p1", auth=ok).status_code == 200
    assert c.get("/api/photos/p1").status_code == 401
    assert c.post("/api/photos/p1", files={"file": ("a.png", b"not an image")}, auth=ok).status_code == 400
    assert c.post("/api/photos/nope", files={"file": ("a.png", png)}, auth=ok).status_code == 404
    assert c.get("/api/pieces", auth=ok).json()[0]["photo"]
    assert c.delete("/api/photos/p1", auth=ok).json()["photo"] is None
    c.post("/api/photos/p1", files={"file": ("a.png", png)}, auth=ok)
    assert c.delete("/api/pieces/p1", auth=ok).status_code == 200
    assert c.get("/api/photos/p1", auth=ok).status_code == 404


def test_keyboard_keys(env):
    from guide import config
    from guide.inputs import KeyboardButtons
    calls = []
    kb = KeyboardButtons(lambda: calls.append("start"), lambda: calls.append("end"),
                         lambda d: calls.append(("lang", d)), lambda: calls.append("quit"))
    for k in "ltTbq":
        kb.handle_key(k)
    assert calls == [("lang", 0.2), "start", "end", ("lang", config.LONG_PRESS_RECONNECT + 0.1), "quit"]
    calls.clear()
    kb.handle_key("p"); assert calls == []            # first p only arms the shutdown
    kb.handle_key("p"); assert calls == [("lang", config.LONG_PRESS_SHUTDOWN + 0.1)]
