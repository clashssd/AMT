"""Regression tests for smart 405/404 auto-fallback + no_model fixes (1.1.27)."""
import base64
import json
import os
import sys
import types
from unittest import mock

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from ai_engine import media


def _png_bytes() -> bytes:
    import struct, zlib
    w = h = 1
    raw = b"\x00\xff\x00\x00"  # filter byte + 1 RGB pixel
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    def _chunk(t, d):
        c = t + d
        return struct.pack(">I", len(d)) + c + struct.pack(">I", zlib.crc32(c))
    png = b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(raw)) + _chunk(b"IEND", b"")
    return png


def _make_resp(status_code: int, content: bytes = b"", json_body: dict = None,
               headers: dict = None, text: str = ""):
    """Create a mock httpx.Response-like object."""
    class _R:
        pass
    r = _R()
    r.status_code = status_code
    r.content = content
    r.headers = headers or {"Content-Type": "image/png"}
    r.text = text or (json.dumps(json_body) if json_body is not None else "")
    def _json():
        if json_body is not None:
            return json_body
        raise ValueError("no json")
    r.json = _json
    r.raise_for_status = lambda: None
    return r


# ---------------------------------------------------------------------------
# 405 auto-fallback tests
# ---------------------------------------------------------------------------

def test_405_fallback_image_get_url(tmp_path, monkeypatch):
    """When POST /images/generations returns 405, the GET fallback fires and succeeds."""
    _b = _png_bytes()
    # Fake client: first POST → 405, then GET → 200 with image bytes
    class _FakeClient:
        def __init__(self, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def post(self, url, **kw):
            return _make_resp(405, text="METHOD_NOT_ALLOWED")
        def get(self, url, **kw):
            # Verify it's a GET /image/... URL
            assert "/image/" in url, f"expected GET /image/ URL, got {url}"
            return _make_resp(200, content=_b, headers={"Content-Type": "image/png"})

    monkeypatch.setattr(media, "_client", lambda *a, **kw: _FakeClient())
    out = media.generate_image("https://gen.pollinations.ai", "sk-test", "flux",
                               "a cat", "1:1")
    assert out["ok"] is True
    assert "GET" in out.get("note", "") or "405" in out.get("note", "")


def test_405_fallback_video_get_url(tmp_path, monkeypatch):
    """When POST /v1/videos/text2video returns 405, GET fallback fires."""
    class _FakeClient:
        def __init__(self, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def post(self, url, **kw):
            return _make_resp(405, text="METHOD_NOT_ALLOWED")
        def get(self, url, **kw):
            assert "/video/" in url, f"expected GET /video/ URL, got {url}"
            return _make_resp(200, json_body={"url": "https://example.com/v.mp4"},
                               headers={"Content-Type": "application/json"})

    monkeypatch.setattr(media, "_client", lambda *a, **kw: _FakeClient())
    out = media.generate_video("https://gen.pollinations.ai", "sk-test", "veo-3",
                               "a cat running", "5", "16:9")
    assert out["ok"] is True
    assert out.get("url") == "https://example.com/v.mp4"


def test_405_fallback_audio_get_url(tmp_path, monkeypatch):
    """When POST /v1/audio/speech returns 405, GET fallback fires."""
    class _FakeClient:
        def __init__(self, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def post(self, url, **kw):
            return _make_resp(405, text="METHOD_NOT_ALLOWED")
        def get(self, url, **kw):
            assert "/audio/" in url, f"expected GET /audio/ URL, got {url}"
            return _make_resp(200, content=b"ID3\x04audio-data",
                               headers={"Content-Type": "audio/mpeg"})

    monkeypatch.setattr(media, "_client", lambda *a, **kw: _FakeClient())
    out = media.generate_audio("https://gen.pollinations.ai", "sk-test", "tts-1",
                               "hello world")
    assert out["ok"] is True
    assert out["mime"] == "audio/mpeg"


def test_404_also_triggers_get_fallback(tmp_path, monkeypatch):
    """A 404 from POST /images/generations (e.g. Pollinations 'nothing here')
    should trigger the GET /image/{prompt} fallback — same as 405."""
    _b = _png_bytes()
    calls = {"get": 0}
    class _FakeClient:
        def __init__(self, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def post(self, url, **kw):
            return _make_resp(404, json_body={"success": False, "error": {"message": "Oh no, there's nothing here.", "code": "NOT_FOUND"}},
                               text="404 NOT_FOUND", headers={"Content-Type": "application/json"})
        def get(self, url, **kw):
            calls["get"] += 1
            assert "/image/" in url, f"expected GET /image/ URL, got {url}"
            return _make_resp(200, content=_b, headers={"Content-Type": "image/png"})

    monkeypatch.setattr(media, "_client", lambda *a, **kw: _FakeClient())
    out = media.generate_image("https://gen.pollinations.ai", "sk-test", "flux",
                                "a cat")
    assert out["ok"] is True, f"404 should trigger GET fallback, got {out}"
    assert calls["get"] >= 1, "GET fallback should fire on 404"


# ---------------------------------------------------------------------------
# Video model: no literal "video" string
# ---------------------------------------------------------------------------

def test_video_model_empty_no_literal_video(tmp_path, monkeypatch):
    """When no video model is configured, the agnes fallback must NOT send
    the literal string 'video' as a model name."""
    sent = {}
    class _FakeClient:
        def __init__(self, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def post(self, url, **kw):
            if url.endswith("/videos"):
                sent["body"] = kw.get("json", {})
            return _make_resp(404, text="endpoint not found")
        def get(self, url, **kw):
            return _make_resp(404, text="not found")

    monkeypatch.setattr(media, "_client", lambda *a, **kw: _FakeClient())
    # Force agnes dialect via monkeypatching resolve_dialect
    _orig_rd = media.resolve_dialect
    def _force_agnes(base, caps=None):
        return {"extra_body_ref": True, "v1_suffix": True, "return_base64": True,
                "videos_mode_body": True, "agnesapi_poll": True, "stt": False,
                "xi_api_key": False}
    monkeypatch.setattr(media, "resolve_dialect", _force_agnes)
    monkeypatch.setattr(media, "_FB_VIDEO_MODEL", "")  # ensure empty
    out = media.generate_video("https://apihub.agnes-ai.com/v1", "sk-test",
                                "", "a cat", "5", "16:9")
    # The model field should NOT be the literal "video"
    if "body" in sent:
        assert sent["body"].get("model", "") != "video", "must not send literal 'video'"
        # It's OK for model to be empty (provider picks default)
        assert sent["body"].get("model", "") in ("", None)


# ---------------------------------------------------------------------------
# _get_alt_url unit tests
# ---------------------------------------------------------------------------

def test_get_alt_url_image():
    url = media._get_alt_url("https://gen.pollinations.ai", "image",
                             model="flux", prompt="a cat", size="1024x1024")
    assert url == "https://gen.pollinations.ai/image/a+cat?model=flux&size=1024x1024"


def test_get_alt_url_video():
    url = media._get_alt_url("https://gen.pollinations.ai", "video",
                             model="veo-3", prompt="a cat",
                             duration="5", aspect_ratio="16:9")
    assert "model=veo-3" in url
    assert "duration=5" in url


def test_get_alt_url_audio():
    url = media._get_alt_url("https://gen.pollinations.ai", "audio",
                             model="tts-1", prompt="hello",
                             voice_id="alloy")
    # model appears once (from the base params at line 470), voice appears once
    assert url == "https://gen.pollinations.ai/audio/hello?model=tts-1&voice=alloy"


def test_get_alt_url_unknown_kind():
    assert media._get_alt_url("https://x.com", "unknown", model="m") == ""


def test_gen_video_body_strips_s_from_duration():
    """duration '5s' must be sent as '5' (numeric) — providers reject '5s'."""
    b = media._gen_video_body("p", "5s", "16:9", "", {})
    assert b["duration"] == "5", f"expected '5', got {b['duration']!r}"
    # already-numeric string passes through unchanged
    b2 = media._gen_video_body("p", "4", "9:16", "", {})
    assert b2["duration"] == "4"
    # empty falls back to default '5'
    b3 = media._gen_video_body("p", "", "16:9", "", {})
    assert b3["duration"] == "5"
