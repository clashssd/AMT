# tests/test_media_active_key_fallback.py
"""Regression: media tool-calling must fall back to the ACTIVE CHAT KEY.

Root cause being pinned: when a user chats with a multi-key (keys.json) or a
session key_id, the LLM's active key works for chat but the media handlers
(_media_cfg) only read server_settings.imageKey/apiKey. If those are empty,
generate_image wrongly returns {"ok":false,"code":"no_key"} and the model then
explains in plain text why it can't do image-to-image.

Fix: main.py pushes the active chat key via set_active_chat_media(); _media_cfg
uses it as the LAST fallback when dedicated + global keys are empty.

These tests are ORDERING-SAFE: they monkeypatch _media_cfg's settings source
(the in-memory server_settings object AND the disk-reload path) so prior tests
cannot pollute the result.
"""
import json


def _clean_settings(monkeypatch, **overrides):
    """Build a fresh main.Settings with keys/bases/models blanked out and
    redirect the disk-reload so it can't reintroduce state from a previous
    test. Returns the Settings object to point _media_cfg at."""
    import main
    s = main.Settings(**{k: "" for k in (
        "baseUrl", "apiKey", "model",
        "imageKey", "imageBaseUrl", "imageModel",
        "videoKey", "videoBaseUrl", "videoModel",
        "audioKey", "audioBaseUrl", "audioModel")})
    for k, v in overrides.items():
        setattr(s, k, v)
    # Point the module-global server_settings at this clean object for the
    # duration of the test, and disable the on-disk reload that would clobber
    # our in-memory state.
    monkeypatch.setattr(main, "server_settings", s)
    monkeypatch.setattr(main, "load_persisted_settings", lambda: None)
    return s


def test_active_chat_key_is_media_fallback(tmp_backend, monkeypatch):
    import main
    from ai_engine.tool_registry import _media_cfg, set_active_chat_media

    _clean_settings(monkeypatch, baseUrl="https://api.openai.com/v1")

    # Nothing set yet -> empty key.
    set_active_chat_media("", "", "")
    cfg = _media_cfg("image")
    assert cfg["key"] == "", "no key expected when chat key not set"

    # Now the user is chatting with a working multi-key. main.py records it.
    set_active_chat_media("https://agnesapi.example/v1", "sk-live-multi-key", "agnes-3.0")
    cfg = _media_cfg("image")
    assert cfg["key"] == "sk-live-multi-key"
    # No dedicated image base -> chat base wins over the generic chat baseUrl.
    assert cfg["base"].startswith("https://agnesapi.example")
    # The chat MODEL must NOT leak into the media model: it's the LLM chat model,
    # not an image model. Sending it to /images/generations yields HTTP 400
    # ("Model agnes-3.0-flash is a chat model. Use /v1/chat/completions").
    assert cfg["model"] == "", "chat model must not be inherited as the media model"


def test_dedicated_image_key_wins_over_chat_key(tmp_backend, monkeypatch):
    """A real imageKey in settings must NOT be shadowed by the active chat key."""
    import main
    from ai_engine.tool_registry import _media_cfg, set_active_chat_media

    _clean_settings(monkeypatch, imageKey="sk-dedicated-image",
                    imageBaseUrl="https://img.example/v1")
    set_active_chat_media("https://chat.example", "sk-chat", "chat-model")
    cfg = _media_cfg("image")
    assert cfg["key"] == "sk-dedicated-image", "dedicated imageKey must win"
    assert cfg["base"].startswith("https://img.example")


def test_chat_key_fallback_for_video_and_audio(tmp_backend, monkeypatch):
    """The fallback applies to all media kinds, not just image."""
    import main
    from ai_engine.tool_registry import _media_cfg, set_active_chat_media

    _clean_settings(monkeypatch)
    set_active_chat_media("https://provider.example/v1", "sk-all", "m")
    assert _media_cfg("video")["key"] == "sk-all"
    assert _media_cfg("audio")["key"] == "sk-all"


def test_chat_key_fallback_does_not_overwrite_explicit_base(tmp_backend, monkeypatch):
    """If a dedicated base exists for the kind, the chat key fills only the key."""
    import main
    from ai_engine.tool_registry import _media_cfg, set_active_chat_media

    _clean_settings(monkeypatch, videoBaseUrl="https://video.example")
    set_active_chat_media("https://chat.example", "sk-chat", "chat-model")
    cfg = _media_cfg("video")
    assert cfg["key"] == "sk-chat"
    # Video's own dedicated base must be preserved, not clobbered by the chat base.
    assert cfg["base"] == "https://video.example"


def test_chat_model_never_reaches_media_layer(tmp_backend, monkeypatch):
    """Regression: the LLM chat model (e.g. agnes-3.0-flash) must never be passed
    to the media handlers as the media model — it would trigger HTTP 400.

    With only the active chat key present and no image model configured anywhere,
    cfg["model"] stays empty so the media layer falls back to its own default
    (_FB_IMAGE_MODEL / env) or omits the model field and lets the provider choose.
    """
    import main
    from ai_engine.tool_registry import _media_cfg, set_active_chat_media

    _clean_settings(monkeypatch)
    set_active_chat_media("https://provider.example/v1", "sk-chat", "agnes-3.0-flash")
    cfg = _media_cfg("image")
    assert cfg["key"] == "sk-chat"
    assert cfg["base"].startswith("https://provider.example")
    # The chat model "agnes-3.0-flash" must NOT appear as the media model.
    assert cfg["model"] != "agnes-3.0-flash"
    assert cfg["model"] == ""


def test_dedicated_image_model_reaches_media_layer(tmp_backend, monkeypatch):
    """A real imageModel in settings DOES reach the media layer (only the chat
    model is excluded)."""
    import main
    from ai_engine.tool_registry import _media_cfg, set_active_chat_media

    _clean_settings(monkeypatch, imageModel="gpt-image-1")
    set_active_chat_media("https://provider.example/v1", "sk-chat", "agnes-3.0-flash")
    cfg = _media_cfg("image")
    assert cfg["key"] == "sk-chat"
    assert cfg["model"] == "gpt-image-1"


def test_active_provider_default_image_model_wins_over_chat_model(tmp_backend, monkeypatch):
    """@889 regression: when an active provider (providers.json) is set and the
    user chats via that provider, ss.model = the CHAT model (e.g. agnes-3.0-flash).
    The provider's default_image_model must win so the media request sends a real
    image model, not the chat model (which would 400 "chat model" on agnes).

    The provider layer fills the model UNCONDITIONALLY when model is empty —
    even if the key is already set — so that the provider's per-kind default
    model is always honored.
    """
    import main
    from ai_engine.tool_registry import _media_cfg, set_active_chat_media
    from ai_engine.provider_store import ProviderStore

    # Build a providers.json with an active agnes provider (default_image_model set).
    providers_doc = {
        "activeId": "p_agnes",
        "providers": [{
            "id": "p_agnes",
            "name": "Agnes",
            "base_url": "https://apihub.agnes-ai.com",
            "api_key_enc": "",
            "model": "",
            "capabilities": {"image": True, "video": True, "audio": False},
            "dialect": {"extra_body_ref": True, "v1_suffix": True},
            "default_image_model": "agnes-image-2.1-flash",
            "default_video_model": "agnes-video-2.5",
        }],
    }
    import tempfile, os, json as _json
    tmp = tempfile.mkdtemp()
    pjson = os.path.join(tmp, "providers.json")
    pkey = os.path.join(tmp, "providers.key")
    with open(pjson, "w") as f:
        _json.dump(providers_doc, f)
    # ProviderStore needs a Fernet key file; create one.
    from cryptography.fernet import Fernet
    with open(pkey, "wb") as f:
        f.write(Fernet.generate_key())

    ps = ProviderStore(pjson)
    # Add the provider with a key so get_active returns a record with api_key.
    monkeypatch.setattr(main, "providers_store", ps)

    # Simulate: user chats via the agnes provider → ss.model = chat model.
    _clean_settings(monkeypatch, model="agnes-3.0-flash",
                    baseUrl="https://apihub.agnes-ai.com/v1",
                    apiKey="sk-agnes-live")
    set_active_chat_media("https://apihub.agnes-ai.com/v1", "sk-agnes-live", "agnes-3.0-flash")

    cfg = _media_cfg("image")
    # The provider's default_image_model must be the media model, NOT the chat model.
    assert cfg["model"] == "agnes-image-2.1-flash", \
        f"expected agnes-image-2.1-flash, got {cfg['model']!r}"
    assert cfg["model"] != "agnes-3.0-flash"


def test_active_provider_default_video_model_wins_over_chat_model(tmp_backend, monkeypatch):
    """Same as above but for video kind."""
    import main
    from ai_engine.tool_registry import _media_cfg, set_active_chat_media
    from ai_engine.provider_store import ProviderStore
    import tempfile, os, json as _json
    from cryptography.fernet import Fernet

    providers_doc = {
        "activeId": "p_agnes",
        "providers": [{
            "id": "p_agnes",
            "name": "Agnes",
            "base_url": "https://apihub.agnes-ai.com",
            "api_key_enc": "",
            "model": "",
            "capabilities": {"image": True, "video": True, "audio": False},
            "dialect": {"extra_body_ref": True, "v1_suffix": True},
            "default_image_model": "agnes-image-2.1-flash",
            "default_video_model": "agnes-video-2.5",
        }],
    }
    tmp = tempfile.mkdtemp()
    pjson = os.path.join(tmp, "providers.json")
    pkey = os.path.join(tmp, "providers.key")
    with open(pjson, "w") as f:
        _json.dump(providers_doc, f)
    with open(pkey, "wb") as f:
        f.write(Fernet.generate_key())
    ps = ProviderStore(pjson)
    monkeypatch.setattr(main, "providers_store", ps)

    _clean_settings(monkeypatch, model="agnes-3.0-flash",
                    baseUrl="https://apihub.agnes-ai.com/v1",
                    apiKey="sk-agnes-live")
    set_active_chat_media("https://apihub.agnes-ai.com/v1", "sk-agnes-live", "agnes-3.0-flash")
    cfg = _media_cfg("video")
    assert cfg["model"] == "agnes-video-2.5", \
        f"expected agnes-video-2.5, got {cfg['model']!r}"
    assert cfg["model"] != "agnes-3.0-flash"

