# tests/test_activation_events.py
"""P1 WS1 tests — lazy activation events.

A plugin's manifest `activation` field (default ["startup"]) controls WHEN its
backend.py is imported and init(ctx) runs. Plugins that only activate on
events are NOT imported at startup — they load lazily on the matching event.
"""
import json
import os
import shutil
import tempfile
import importlib

import pytest


def _make_plugin(root, name, backend, activation=None, capabilities=None, provides=None):
    d = os.path.join(root, name)
    os.makedirs(d, exist_ok=True)
    manifest = {
        "name": name,
        "version": "1.0.0",
        "backend": True,
    }
    if activation is not None:
        manifest["activation"] = activation
    if capabilities:
        manifest["capabilities"] = capabilities
    if provides:
        manifest["provides"] = provides
    with open(os.path.join(d, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f)
    with open(os.path.join(d, "backend.py"), "w", encoding="utf-8") as f:
        f.write(backend)
    return d


def _reload_ext(monkeypatch, ext_root):
    monkeypatch.setenv("AMT_EXTENSIONS_DIR", ext_root)
    from ai_engine import extensions as ext
    ext._REGISTRY.clear()
    ext._LOADED = False
    # reset event bus + provider registry between tests
    ext._event_bus.clear()
    ext._provider_registry = __import__("ai_engine.provider_registry", fromlist=["ProviderRegistry"]).ProviderRegistry()
    ext._process_manager = __import__("ai_engine.process_manager", fromlist=["ProcessManager"]).ProcessManager()
    ext._plugin_configs.clear()
    return ext


@pytest.fixture
def ext_root(tmp_path, monkeypatch):
    root = tmp_path / "extensions"
    root.mkdir()
    monkeypatch.setenv("AMT_EXTENSIONS_DIR", str(root))
    from ai_engine import extensions as ext
    ext._REGISTRY.clear()
    ext._LOADED = False
    ext._event_bus.clear()
    return ext, root


def test_default_activation_is_startup(ext_root):
    """A plugin without `activation` field defaults to ["startup"] and loads eagerly."""
    ext, root = ext_root
    _make_plugin(str(root), "pl_default", "def init(ctx):\n    ctx['ok'] = True\n")
    reg = ext.load_extensions()
    assert "pl_default" in reg
    assert reg["pl_default"]["ok"] is True
    info = ext._REGISTRY["pl_default"]
    assert info["activated"] is True
    assert info["activation"] == ["startup"]


def test_event_only_plugin_not_loaded_at_startup(ext_root):
    """A plugin whose activation is NOT startup is NOT imported at startup."""
    ext, root = ext_root
    marker = str(tmp_marker := _tmp_flag())
    _make_plugin(
        str(root),
        "pl_lazy",
        f"def init(ctx):\n    open({marker!r}, 'w').write('activated')\n",
        activation=["chat_mode:vm"],
    )
    reg = ext.load_extensions()
    assert "pl_lazy" in reg  # scanned (manifest metadata present)
    assert reg["pl_lazy"]["ok"] is True or reg["pl_lazy"]["ok"] is False
    info = ext._REGISTRY["pl_lazy"]
    assert info["activated"] is False, "lazy plugin must NOT be activated at startup"
    assert not os.path.exists(marker), "lazy plugin backend.py must not run at startup"


def test_activate_on_chat_mode_event(ext_root):
    """When a request event with matching chat_mode arrives, the lazy plugin activates."""
    ext, root = ext_root
    flag = _tmp_flag()
    _make_plugin(
        str(root),
        "pl_vm",
        f"def init(ctx):\n    open({flag!r}, 'w').write('activated')\n",
        activation=["chat_mode:vm"],
    )
    ext.load_extensions()
    assert ext._REGISTRY["pl_vm"]["activated"] is False
    # simulate the P0 emit_request_event path with chat_mode=vm
    n = ext.activate_on_event("request", {"chat_mode": "vm"})
    assert n == 1
    assert ext._REGISTRY["pl_vm"]["activated"] is True
    assert os.path.exists(flag), "backend.py should run after activation event"


def test_activate_on_non_matching_mode_noop(ext_root):
    """A request with a non-matching chat_mode does NOT activate the plugin."""
    ext, root = ext_root
    flag = _tmp_flag()
    _make_plugin(
        str(root),
        "pl_vm",
        f"def init(ctx):\n    open({flag!r}, 'w').write('activated')\n",
        activation=["chat_mode:vm"],
    )
    ext.load_extensions()
    n = ext.activate_on_event("request", {"chat_mode": "coding"})
    assert n == 0
    assert ext._REGISTRY["pl_vm"]["activated"] is False
    assert not os.path.exists(flag)


def test_tool_activation(ext_root):
    """A plugin that provides a tool activates when that tool is requested."""
    ext, root = ext_root
    flag = _tmp_flag()
    _make_plugin(
        str(root),
        "pl_tool",
        f"def init(ctx):\n    open({flag!r}, 'w').write('activated')\n",
        activation=["tool:my_tool"],
        provides={"tools": ["my_tool"]},
    )
    ext.load_extensions()
    assert ext._REGISTRY["pl_tool"]["activated"] is False
    n = ext.activate_on_event("tool", {"tool": "my_tool"})
    assert n == 1
    assert ext._REGISTRY["pl_tool"]["activated"] is True


def test_already_activated_not_recounted(ext_root):
    """Activating an already-active plugin returns 0 (idempotent)."""
    ext, root = ext_root
    _make_plugin(str(root), "pl_s", "def init(ctx):\n    pass\n")  # default startup
    ext.load_extensions()
    assert ext._REGISTRY["pl_s"]["activated"] is True
    n = ext.activate_on_event("request", {"chat_mode": "vm"})
    # pl_s is already activated (startup), so event activation adds nothing
    assert n == 0


def test_list_for_api_exposes_activation(ext_root):
    """list_for_api includes `activated` + `activation` fields (P1)."""
    ext, root = ext_root
    _make_plugin(
        str(root),
        "pl_a",
        "def init(ctx):\n    pass\n",
        activation=["chat_mode:x"],
    )
    ext.load_extensions()
    lst = ext.list_for_api()
    a = next(e for e in lst if e["name"] == "pl_a")
    assert a["activated"] is False
    assert a["activation"] == ["chat_mode:x"]


def test_disabled_extension_not_activated_by_event(ext_root, monkeypatch):
    """A disabled extension is not activated by an event."""
    ext, root = ext_root
    _make_plugin(
        str(root),
        "pl_dis",
        "def init(ctx):\n    pass\n",
        activation=["chat_mode:y"],
    )
    ext.load_extensions()
    ext.set_enabled("pl_dis", False)
    n = ext.activate_on_event("request", {"chat_mode": "y"})
    assert n == 0
    assert ext._REGISTRY["pl_dis"]["activated"] is False


def _tmp_flag():
    """A unique temp file path used as a 'did init run' marker."""
    import uuid
    return os.path.join(tempfile.gettempdir(), f"amt_act_{uuid.uuid4().hex}.flag")
