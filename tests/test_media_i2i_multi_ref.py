# tests/test_media_i2i_multi_ref.py
"""Regression: media.generate_image_ref must accept N reference images
(a list of b64 strings or bytes) and forward ALL of them to the backend.

Pinned by BUG 1 — only the first ref used to work; now N refs (N=2,3,5)
must all flow through _try_edits (multipart image[] loop) and
_try_agnes_ref (extra_body.image list).
"""
import base64
import struct
import zlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "backend"))

from ai_engine import media  # noqa: E402


def _tiny_png_bytes() -> bytes:
    sig = b"\x89PNG\r\n\x1a\n"
    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0)
    ihdr_chunk = b"IHDR" + ihdr + struct.pack(">I", zlib.crc32(b"IHDR" + ihdr))
    raw_pixel = b"\x00\x00\x00\x00\x00"
    idat_data = zlib.compress(raw_pixel)
    idat_chunk = b"IDAT" + idat_data + struct.pack(">I", zlib.crc32(b"IDAT" + idat_data))
    iend_chunk = b"IEND" + struct.pack(">I", zlib.crc32(b"IEND"))
    return sig + ihdr_chunk + idat_chunk + iend_chunk


def _png_b64() -> str:
    return base64.b64encode(_tiny_png_bytes()).decode()


class _FakeResp200:
    status_code = 200
    text = '{"data":[{"url":"https://x","b64_json":""}],"created":1}'

    def json(self):
        import json as _j
        return _j.loads(self.text)


def _make_fake_client(captured, n_parts_expect=None):
    class _FakeClient:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def post(self, url, **kw):
            captured["url"] = url
            captured["json"] = kw.get("json")
            content = kw.get("content")
            if isinstance(content, bytes):
                # Count image[] parts in the multipart body.
                n = content.count(b'name="image[]"')
                captured["n_image_parts"] = n
            elif isinstance(content, dict):
                j = kw.get("json")
                if j and isinstance(j.get("extra_body"), dict):
                    refs = j["extra_body"].get("image", [])
                    captured["n_refs_in_extra_body"] = len(refs) if isinstance(refs, list) else 1
            return _FakeResp200()
    return _FakeClient()


def test_multi_ref_n2_uses_multipart_image_parts(tmp_backend, monkeypatch):
    """N=2: multipart body must carry 2 image[] parts (primary i2i path).
    The agnes extra_body fallback only fires if _try_edits fails, which it
    won't with a 200 fake — so we assert the multipart part count instead."""
    from unittest import mock
    refs = [_png_b64(), _png_b64()]
    captured = {}
    with mock.patch.object(media, "_client") as fake_client:
        fake_client.return_value = _make_fake_client(captured)
        out = media.generate_image_ref(
            "https://apihub.agnes-ai.com/v1", "sk-test", "img",
            "a cat", "1K", refs, "",
        )
        assert out.get("ok") is True, f"expected success: {out}"
        assert captured.get("n_image_parts") == 2, \
            f"expected 2 image[] parts for N=2, got {captured.get('n_image_parts')}"


def test_multi_ref_agnes_fallback_extra_body_list(tmp_backend, monkeypatch):
    """When _try_edits fails (non-agnes-200) on an agnes host, the extra_body
    path must forward ALL N refs as a list. Force the edits path to fail."""
    from unittest import mock

    class _Resp405:
        status_code = 405
        text = '{"error":"Method Not Allowed"}'
        def json(self):
            import json as _j
            return _j.loads(self.text)

    class _FakeClient:
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def post(self, url, **kw):
            # edits endpoint (multipart) → 405; extra_body endpoint → 200.
            j = kw.get("json")
            if j and isinstance(j.get("extra_body"), dict):
                refs = j["extra_body"].get("image", [])
                _extra_body_calls["n"] += 1
                _extra_body_calls["refs"] = refs if isinstance(refs, list) else [refs]
                return _FakeResp200()
            return _Resp405()

    _extra_body_calls = {"n": 0, "refs": []}
    refs = [_png_b64(), _png_b64(), _png_b64()]  # N=3
    with mock.patch.object(media, "_client") as fake_client:
        fake_client.return_value = _FakeClient()
        out = media.generate_image_ref(
            "https://apihub.agnes-ai.com/v1", "sk-test", "img",
            "a cat", "1K", refs, "",
        )
        # The extra_body path must have received all 3 refs as a list.
        assert _extra_body_calls["n"] >= 1, "extra_body fallback was not called"
        assert len(_extra_body_calls["refs"]) == 3, \
            f"expected 3 refs in extra_body.image list, got {len(_extra_body_calls['refs'])}"


def test_multi_ref_n3_and_n5_use_multipart_image_parts(tmp_backend, monkeypatch):
    """N=3 and N=5: non-agnes path → multipart with N image[] parts."""
    from unittest import mock
    for n in (3, 5):
        captured = {}
        refs = [_png_b64() for _ in range(n)]
        with mock.patch.object(media, "_client") as fake_client:
            fake_client.return_value = _make_fake_client(captured)
            # Use a non-agnes base to force the _try_edits multipart path.
            out = media.generate_image_ref(
                "https://api.openai.com/v1", "sk-test", "gpt-image-1",
                "a cat", "1024x1024", refs, "",
            )
            # The multipart body must carry N image[] parts.
            assert captured.get("n_image_parts") == n, \
                f"expected {n} image[] parts, got {captured.get('n_image_parts')} (out={out})"


def test_multi_ref_mixed_str_and_bytes(tmp_backend, monkeypatch):
    """Mix of data-URI str, clean b64 str, and raw bytes in the same list."""
    from unittest import mock
    png = _tiny_png_bytes()
    data_uri = "data:image/png;base64," + base64.b64encode(png).decode()
    clean_b64 = base64.b64encode(png).decode()
    refs = [data_uri, clean_b64, png]  # 3 refs: data-uri, clean, raw-bytes
    captured = {}
    with mock.patch.object(media, "_client") as fake_client:
        fake_client.return_value = _make_fake_client(captured)
        out = media.generate_image_ref(
            "https://api.openai.com/v1", "sk-test", "gpt-image-1",
            "a cat", "1024x1024", refs, "",
        )
        # All 3 must survive normalization → 3 multipart image[] parts.
        assert captured.get("n_image_parts") == 3, \
            f"expected 3 image[] parts after normalization, got {captured.get('n_image_parts')} (out={out})"


def test_single_ref_backward_compat(tmp_backend, monkeypatch):
    """A single b64 string (legacy callers) must still work — coerced to [1]."""
    from unittest import mock
    refs = _png_b64()  # a single string, NOT a list
    captured = {}
    with mock.patch.object(media, "_client") as fake_client:
        fake_client.return_value = _make_fake_client(captured)
        out = media.generate_image_ref(
            "https://api.openai.com/v1", "sk-test", "gpt-image-1",
            "a cat", "1024x1024", refs, "",
        )
        assert captured.get("n_image_parts") == 1, \
            f"expected 1 image[] part for single ref, got {captured.get('n_image_parts')}"


def test_empty_refs_falls_back_to_text2img(tmp_backend, monkeypatch):
    """Empty list / all-blank refs → text2img fallback (no media i2i call)."""
    from unittest import mock
    with mock.patch.object(media, "_client") as fake_client:
        class _FC:
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False
            def post(self, url, **kw):
                return _FakeResp200()
        fake_client.return_value = _FC()
        # Empty list → no refs → should call text2img (generate_image), not i2i.
        # We just assert it does NOT raise and returns a dict with ok key.
        out = media.generate_image_ref(
            "https://api.openai.com/v1", "sk-test", "gpt-image-1",
            "a cat", "1024x1024", [], "",
        )
        assert isinstance(out, dict) and "ok" in out, f"expected dict with ok: {out}"
