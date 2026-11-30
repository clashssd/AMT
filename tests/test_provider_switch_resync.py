# tests/test_provider_switch_resync.py
"""Regression: BUG 2 — vanishing model / 404 after provider switch.

Root: when the active media provider changes, the media generation layer kept
using a stale model (from settings.json / provider cache) that the NEW provider
doesn't serve → 404. The model only "came back" after re-typing in settings.

Fix: on provider activate/deactivate the backend re-syncs the active provider's
media defaults (image/video/audio base+model) into server_settings and returns
them as `mediaDefaults` so the frontend can refresh its dropdowns.

These tests pin the re-sync logic at the ProviderStore level (main.py is not
importable standalone in the test harness): the effective media defaults for the
active provider are computable and change on switch.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "backend"))

from ai_engine.provider_store import ProviderStore  # noqa: E402


def _make_store(tmp_path, providers, active_id="", active_by_kind=None):
    path = tmp_path / "providers.json"
    store = ProviderStore(str(path))
    for p in providers:
        store.add(p)
    if active_id:
        store.set_active(active_id)
    if active_by_kind:
        for kind, pid in active_by_kind.items():
            store.set_active_kind(kind, pid)
    store.save()
    return store


def _media_defaults(store) -> dict:
    """Mirror of main._active_provider_media_defaults at the ProviderStore level."""
    out = {"imageBaseUrl": "", "imageModel": "",
           "videoBaseUrl": "", "videoModel": "",
           "audioBaseUrl": "", "audioModel": ""}
    mkey_map = {"imageModel": "default_image_model", "videoModel": "default_video_model",
                "audioModel": "default_audio_model"}
    for kind, bkey, mkey in (("image", "imageBaseUrl", "imageModel"),
                              ("video", "videoBaseUrl", "videoModel"),
                              ("audio", "audioBaseUrl", "audioModel")):
        p = store.get_active(kind) or store.get_active()
        if not p:
            continue
        out[bkey] = p.get("base_url", "") or out.get(bkey, "")
        out[mkey] = p.get(mkey_map[mkey], "") or p.get("model", "") or out.get(mkey, "")
    return out


def test_defaults_follow_active_provider_switch(tmp_path):
    """Switching the active provider must change the effective media models."""
    providers = [
        {"id": "p_a", "name": "A", "base_url": "https://a.example/v1", "model": "chat-a",
         "default_image_model": "img-a", "default_video_model": "vid-a",
         "default_audio_model": "aud-a",
         "capabilities": {"image": True, "video": True, "audio": True}},
        {"id": "p_b", "name": "B", "base_url": "https://b.example/v1", "model": "chat-b",
         "default_image_model": "img-b", "default_video_model": "vid-b",
         "default_audio_model": "aud-b",
         "capabilities": {"image": True, "video": True, "audio": True}},
    ]
    store = _make_store(tmp_path, providers, active_id="p_a")
    d_a = _media_defaults(store)
    assert d_a["imageModel"] == "img-a"
    assert d_a["videoModel"] == "vid-a" and d_a["audioModel"] == "aud-a"

    # Switch active provider → B; effective media models must follow.
    store.set_active("p_b")
    d_b = _media_defaults(store)
    assert d_b["imageModel"] == "img-b"
    assert d_b["videoModel"] == "vid-b"
    assert d_b["audioModel"] == "aud-b"
    # They actually CHANGED (this is what re-sync must propagate to settings).
    assert d_b["imageModel"] != d_a["imageModel"]


def test_deactivate_clears_media_defaults(tmp_path):
    """After deactivating, the effective media defaults become empty (no 404 model)."""
    providers = [
        {"id": "p_a", "name": "A", "base_url": "https://a.example/v1", "model": "chat-a",
         "default_image_model": "img-a",
         "capabilities": {"image": True, "video": False, "audio": False}},
    ]
    store = _make_store(tmp_path, providers, active_id="p_a")
    assert _media_defaults(store)["imageModel"] == "img-a"
    store.clear_active()
    d = _media_defaults(store)
    assert d["imageModel"] == "", "after deactivate there must be no active provider model"


def test_per_kind_active_provider_wins_for_its_slot(tmp_path):
    """A per-kind active provider supplies its slot even when global active differs."""
    providers = [
        {"id": "p_global", "name": "G", "base_url": "https://g.example/v1", "model": "chat-g",
         "default_image_model": "img-g",
         "capabilities": {"image": True, "video": True, "audio": True}},
        {"id": "p_vid", "name": "V", "base_url": "https://v.example/v1", "model": "chat-v",
         "default_video_model": "vid-v",
         "capabilities": {"image": True, "video": True, "audio": True}},
    ]
    store = _make_store(tmp_path, providers, active_id="p_global",
                        active_by_kind={"video": "p_vid"})
    d = _media_defaults(store)
    # video slot comes from the per-kind active provider
    assert d["videoModel"] == "vid-v"
    # image slot falls back to the global active provider
    assert d["imageModel"] == "img-g"
