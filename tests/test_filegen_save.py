# tests/test_filegen_save.py
"""Regression: BUG 3 — AI images in chat lack a download button.

The hover «Скачать» icon POSTs the image b64 to /api/filegen/save, which writes
the file to FILES_DIR and returns a download_url. This pins the backend side.
"""
import base64
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "backend"))

from fastapi.testclient import TestClient  # noqa: E402
import main  # noqa: E402


def test_save_b64_writes_file(tmp_backend):
    c = TestClient(main.app)
    # A tiny 1x1 PNG.
    import struct, zlib
    sig = b"\x89PNG\r\n\x1a\n"
    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0)
    ihdr_chunk = b"IHDR" + ihdr + struct.pack(">I", zlib.crc32(b"IHDR" + ihdr))
    raw = zlib.compress(b"\x00\x00\x00\x00\x00")
    idat_chunk = b"IDAT" + raw + struct.pack(">I", zlib.crc32(b"IDAT" + raw))
    iend_chunk = b"IEND" + struct.pack(">I", zlib.crc32(b"IEND"))
    png = sig + ihdr_chunk + idat_chunk + iend_chunk
    b64 = base64.b64encode(png).decode()

    r = c.post("/api/filegen/save", json={"b64": b64, "mime": "image/png", "label": "картинка"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["status"] == "ok"
    assert d["filename"].endswith(".png")
    assert d["download_url"].startswith("/api/filegen/download/")
    # The file must be retrievable via the download endpoint with the exact bytes.
    dl = c.get(d["download_url"])
    assert dl.status_code == 200
    assert dl.content == png


def test_save_data_uri_prefix_stripped(tmp_backend):
    c = TestClient(main.app)
    import struct, zlib
    sig = b"\x89PNG\r\n\x1a\n"
    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0)
    ihdr_chunk = b"IHDR" + ihdr + struct.pack(">I", zlib.crc32(b"IHDR" + ihdr))
    raw = zlib.compress(b"\x00\x00\x00\x00\x00")
    idat_chunk = b"IDAT" + raw + struct.pack(">I", zlib.crc32(b"IDAT" + raw))
    iend_chunk = b"IEND" + struct.pack(">I", zlib.crc32(b"IEND"))
    png = sig + ihdr_chunk + idat_chunk + iend_chunk
    data_uri = "data:image/png;base64," + base64.b64encode(png).decode()
    r = c.post("/api/filegen/save", json={"b64": data_uri, "mime": "image/png"})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "ok"


def test_save_empty_b64_rejected(tmp_backend):
    c = TestClient(main.app)
    r = c.post("/api/filegen/save", json={"b64": "", "mime": "image/png"})
    assert r.status_code == 400


def test_save_download_roundtrip(tmp_backend):
    c = TestClient(main.app)
    import struct, zlib
    sig = b"\x89PNG\r\n\x1a\n"
    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0)
    ihdr_chunk = b"IHDR" + ihdr + struct.pack(">I", zlib.crc32(b"IHDR" + ihdr))
    raw = zlib.compress(b"\x00\x00\x00\x00\x00")
    idat_chunk = b"IDAT" + raw + struct.pack(">I", zlib.crc32(b"IDAT" + raw))
    iend_chunk = b"IEND" + struct.pack(">I", zlib.crc32(b"IEND"))
    png = sig + ihdr_chunk + idat_chunk + iend_chunk
    b64 = base64.b64encode(png).decode()
    d = c.post("/api/filegen/save", json={"b64": b64, "mime": "image/png"}).json()
    dl = c.get(d["download_url"])
    assert dl.status_code == 200
    assert dl.content == png
