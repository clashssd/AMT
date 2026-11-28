# tests/test_media_i2i_ref_normalization.py
"""Regression: media.generate_image_ref must accept raw bytes, clean b64 str,
and data-URI str for ref_image_b64 — all must normalize to a clean raw b64
before the agnes extra_body.image path, so 'Incorrect padding' never fires.
Pinned by the live 1.1.21 fix where a bytes ref used to raise Incorrect padding.
"""
import base64
import struct
import zlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "backend"))

from ai_engine import media  # noqa: E402


def _tiny_png_bytes() -> bytes:
    """Build a real 1x1 transparent PNG (valid base64-decodable)."""
    # PNG signature + IHDR + IEND (minimal valid PNG)
    sig = b"\x89PNG\r\n\x1a\n"
    # IHDR: 1x1, color type 6 (RGBA), bit depth 8
    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0)
    ihdr_chunk = b"IHDR" + ihdr + struct.pack(">I", zlib.crc32(b"IHDR" + ihdr))
    # IDAT: single 1x1 transparent pixel
    raw_pixel = b"\x00\x00\x00\x00\x00"  # filter byte + RGBA(0,0,0,0)
    idat_data = zlib.compress(raw_pixel)
    idat_chunk = b"IDAT" + idat_data + struct.pack(">I", zlib.crc32(b"IDAT" + idat_data))
    iend_chunk = b"IEND" + struct.pack(">I", zlib.crc32(b"IEND"))
    return sig + ihdr_chunk + idat_chunk + iend_chunk


def test_ref_as_raw_bytes(tmp_backend, monkeypatch):
    """Passing raw image BYTES as ref_image_b64 must work (not raise)."""
    from unittest import mock
    png = _tiny_png_bytes()
    # Mock the HTTP client so we don't hit the real agnes.
    with mock.patch.object(media, "_client") as fake_client:
        captured = {}

        class _FakeResp:
            status_code = 200
            text = '{"data":[{"url":"https://x","b64_json":""}],"created":1}'

            def json(self):
                import json as _j
                return _j.loads(self.text)

        class _FakeClient:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def post(self, url, **kw):
                captured["url"] = url
                captured["json"] = kw.get("json")
                captured["content"] = kw.get("content")
                return _FakeResp()

        fake_client.return_value = _FakeClient()
        out = media.generate_image_ref(
            "https://apihub.agnes-ai.com/v1", "sk-test", "img",
            "a cat", "1K", png, "",
        )
        # Must NOT raise Incorrect padding; must return ok or a clean fallback.
        assert out.get("ok") is not False or "padding" not in str(out.get("error", "")).lower(), \
            f"unexpected padding error: {out}"


def test_ref_as_data_uri_string(tmp_backend, monkeypatch):
    """A data: URI string must have its prefix stripped before b64 ops."""
    from unittest import mock
    png = _tiny_png_bytes()
    data_uri = "data:image/png;base64," + base64.b64encode(png).decode()
    with mock.patch.object(media, "_client") as fake_client:
        class _FakeResp:
            status_code = 200
            text = '{"data":[{"url":"https://x","b64_json":""}],"created":1}'

            def json(self):
                import json as _j
                return _j.loads(self.text)

        class _FakeClient:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def post(self, url, **kw):
                return _FakeResp()

        fake_client.return_value = _FakeClient()
        out = media.generate_image_ref(
            "https://apihub.agnes-ai.com/v1", "sk-test", "img",
            "a cat", "1K", data_uri, "",
        )
        assert out.get("ok") is not False or "padding" not in str(out.get("error", "")).lower(), \
            f"data-URI ref should normalize cleanly: {out}"


def test_transient_upstream_500_is_retried(tmp_backend, monkeypatch):
    """On transient upstream 500 ('Failed to reach upstream') the ref path must
    retry and succeed on a later attempt instead of surfacing the blip.
    Pinned by the 1.1.23 agnes-hub flaking observed in the live WS run."""
    from unittest import mock
    png = _tiny_png_bytes()
    calls = {"n": 0}

    class _Resp500:
        status_code = 500
        text = '500 {"error":{"message":"Failed to reach upstream, please retry later","type":"do_request_failed"}}'

        def json(self):
            import json as _j
            return _j.loads(self.text)

    class _Resp200:
        status_code = 200
        text = '{"data":[{"url":"https://x","b64_json":""}],"created":1}'

        def json(self):
            import json as _j
            return _j.loads(self.text)

    class _FakeClient:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def post(self, url, **kw):
            calls["n"] += 1
            # First 2 attempts → transient 500; 3rd → success.
            return _Resp500() if calls["n"] <= 2 else _Resp200()

    with mock.patch.object(media, "_client") as fake_client, \
         mock.patch.object(media.time, "sleep") as fake_sleep:
        fake_client.return_value = _FakeClient()
        out = media.generate_image_ref(
            "https://apihub.agnes-ai.com/v1", "sk-test", "img",
            "a cat", "1K", png, "",
        )
        # Succeeded after retries; sleep was used for backoff.
        assert out.get("ok") is True, f"expected success after transient retry: {out}"
        assert calls["n"] >= 3, f"expected multiple attempts, got {calls['n']}"
        assert fake_sleep.called, "backoff sleep should be invoked on transient retries"
