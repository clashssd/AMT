"""
Задуги (extensions) backend.

Система расширений: папка `extensions/` содержит подпапки, каждая из них —
расширение. В каждом может быть:
- `manifest.json` — метаданные (name, version, description, frontend/backend flags,
  capabilities, permissions, provides, requires, signatures)
- `backend.py` — опциональный Python-модуль с функциями `init(ctx)`,
  `on_request(ctx, profile)`, `on_session(ctx, sess)`, `on_shutdown(ctx)`
- `index.js` — опциональный JS для фронтенда

Безопасность: одно расширение НЕ должно ронять приложение. Каждая ошибка
ловится, логируется, расширение пропускается.

P0 capability-API (9 рук):
  ctx = {
      "tools", "extensions_dir", "registry", "log", "process",
      "config", "agents", "providers", "ui", "events"
  }
  Плагин получает ТОЛЬКО руки, объявленные в manifest.capabilities (scoped grant).
"""
import os
import json
import importlib.util
import logging
import atexit
from typing import Optional

logger = logging.getLogger("amt-chat.extensions")

# Глобальный реестр загруженных расширений (по имени)
_REGISTRY: dict = {}
_LOADED = False

# ---- P0 capability-API: глобальные модули (одиночные, переиспользуются) ----
from ai_engine.process_manager import ProcessManager
from ai_engine.provider_registry import ProviderRegistry
from ai_engine.event_bus import EventBus
from ai_engine.plugin_config import PluginConfig
from ai_engine import manifest_v2

_process_manager = ProcessManager(declared_binaries=[])
_provider_registry = ProviderRegistry()
_event_bus = EventBus()
_plugin_configs: dict = {}  # plugin_name -> PluginConfig


def _get_plugin_config(plugin_name: str, capabilities: list, grants: dict) -> PluginConfig:
    """Return or create a PluginConfig for the plugin."""
    if plugin_name not in _plugin_configs:
        _plugin_configs[plugin_name] = PluginConfig(
            plugin_name=plugin_name,
            capabilities=capabilities,
        )
    return _plugin_configs[plugin_name]


def _extensions_dir() -> str:
    """Корневая папка расширений. Можно переопределить через AMT_EXTENSIONS_DIR.
    В замороженном бинарнике (PyInstaller) — _internal/extensions, в dev — ../.. /extensions."""
    import sys
    if os.environ.get("AMT_EXTENSIONS_DIR"):
        return os.environ["AMT_EXTENSIONS_DIR"]
    if getattr(sys, "frozen", False):
        return os.path.join(os.path.dirname(sys.executable), "_internal", "extensions")
    return os.path.join(os.path.dirname(__file__), "..", "..", "extensions")


def extensions_root() -> str:
    """Публичная обёртка: абсолютный путь к корневому каталогу расширений."""
    return os.path.abspath(_extensions_dir())


def _manifest_path(ext_dir: str) -> str:
    return os.path.join(ext_dir, "manifest.json")


def _load_manifest(ext_dir: str) -> Optional[dict]:
    p = _manifest_path(ext_dir)
    if not os.path.exists(p):
        return None
    try:
        with open(p, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        logger.warning("extensions: bad manifest %s: %s", p, e)
        return None


def _import_backend(ext_dir: str, ctx: dict):
    """Загрузить backend.py расширения и вызвать init(ctx).

    Returns True if loaded successfully. Stores the module and ctx in
    the registry entry for later hook access (on_request, on_shutdown).
    """
    backend_py = os.path.join(ext_dir, "backend.py")
    if not os.path.exists(backend_py):
        return False
    spec = importlib.util.spec_from_file_location(
        "amt_ext_" + os.path.basename(ext_dir), backend_py
    )
    if not spec or not spec.loader:
        logger.warning("extensions: cannot import %s", backend_py)
        return False
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
        if hasattr(module, "init"):
            module.init(ctx)
        logger.info("extensions: loaded backend module for %s", os.path.basename(ext_dir))
        # Store module + ctx in the registry for hook access
        ext_name = os.path.basename(ext_dir)
        if ext_name in _REGISTRY:
            _REGISTRY[ext_name]["_module"] = module
            _REGISTRY[ext_name]["_ctx"] = ctx
        return True
    except Exception as e:
        logger.exception("extensions: failed to init %s: %s", os.path.basename(ext_dir), e)
        return False


def _build_scoped_ctx(ext_name: str, manifest: dict, ext_root: str) -> dict:
    """Build a scoped ctx for a plugin based on manifest.capabilities.

    P0: plugin gets ONLY the hands declared in capabilities.
    Unknown capabilities are ignored (fault isolation).
    """
    from ai_engine.tools import tools as _tools_sandbox
    from ai_engine.tool_registry import ToolRegistry, register_native_tools
    import logging as _stdlogging

    caps = set(manifest.get("capabilities", []))
    # Also grant 'tools' if 'registry' or 'tools' is in caps
    if "registry" in caps:
        caps.add("tools")

    # Create a ToolRegistry for the plugin (separate from global native tools)
    # so plugins register their own tools without polluting the global registry.
    plugin_registry = ToolRegistry()

    ctx: dict = {
        "extensions_dir": ext_root,
    }

    # Base hands (always available, not capability-gated):
    # - extensions_dir: path
    # - tools: the ToolSandbox (legacy, backward-compat — existing plugins use this)
    if "tools" in caps or "registry" in caps:
        ctx["tools"] = _tools_sandbox
        # registry hand: a NEW ToolRegistry for this plugin to register its own tools
        ctx["registry"] = plugin_registry

    # Capability-gated hands
    if "process" in caps:
        ctx["process"] = _process_manager
    if "log" in caps:
        ctx["log"] = _stdlogging.getLogger(f"amt.plugin.{ext_name}")
    if "config" in caps or "secrets" in caps:
        grants = manifest.get("permissions", {})
        ctx["config"] = _get_plugin_config(ext_name, manifest.get("capabilities", []), grants)
    if "agents" in caps:
        from ai_engine.agents import AgentSkillManager
        ctx["agents"] = AgentSkillManager()
    if "providers" in caps:
        ctx["providers"] = _provider_registry
    if "ui" in caps:
        ctx["ui"] = {}  # UI hand: registration of pages/widgets (frontend shell)
    if "events" in caps:
        ctx["events"] = _event_bus

    return ctx


def _call_extension_hook(ext_module, hook_name: str, *args) -> bool:
    """Call an optional hook on an extension module. Returns True if called."""
    if hasattr(ext_module, hook_name):
        try:
            getattr(ext_module, hook_name)(*args)
            return True
        except Exception as e:
            logger.exception("extensions: %s hook failed for %s: %s", hook_name, hook_name, e)
    return False


def load_extensions() -> dict:
    """Сканирует extensions/ и загружает все backend-расширения.

    P0: каждый плагин получает scoped-ctx (9 рук по capabilities).
    Ф4: lifecycle hooks (init, on_request, on_session, on_shutdown).
    Ф5: manifest v2 validation + engine compatibility check.
    Ф8: ed25519 signature verification (if signatures present).
    Идемпотентно: второй вызов не повторяет init (кроме как при AMT_EXT_RELOAD=1).
    """
    global _LOADED
    if _LOADED and not os.environ.get("AMT_EXT_RELOAD"):
        return _REGISTRY

    ext_root = os.path.abspath(_extensions_dir())
    if not os.path.isdir(ext_root):
        logger.info("extensions: dir %s not found, skipping", ext_root)
        _LOADED = True
        return _REGISTRY

    # Build declared_binaries for ProcessManager from all manifests
    all_binaries: list[str] = []
    manifests: dict[str, dict] = {}
    manifest_dirs: dict[str, str] = {}
    for name in sorted(os.listdir(ext_root)):
        ext_dir = os.path.join(ext_root, name)
        if not os.path.isdir(ext_dir):
            continue
        manifest = _load_manifest(ext_dir)
        if manifest is None:
            continue
        ext_name = manifest.get("name", name)
        manifests[ext_name] = manifest
        manifest_dirs[ext_name] = ext_dir
        # Collect declared binaries for ProcessManager
        proc_perms = manifest.get("permissions", {}).get("process", {})
        if isinstance(proc_perms, dict):
            all_binaries.extend(proc_perms.get("spawn", []))
    _process_manager.declared_binaries = list(set(all_binaries))

    for ext_name, manifest in manifests.items():
        ext_dir = manifest_dirs.get(ext_name, os.path.join(ext_root, ext_name))
        # Ф5: manifest v2 validation
        errors = manifest_v2.validate_manifest(manifest)
        if errors:
            logger.warning("extensions: %s manifest errors: %s", ext_name, errors)
            # Still load if basic fields are OK; log errors
        # Ф5: engine compatibility
        req_engine = manifest.get("requires", {}).get("engine")
        if req_engine and not manifest_v2.check_engine_compatibility(req_engine):
            logger.warning("extensions: %s requires engine %s, current=%s — skipping",
                          ext_name, req_engine, manifest_v2.ENGINE_VERSION)
            _REGISTRY[ext_name] = {"name": ext_name, "manifest": manifest,
                                    "ok": False, "dir": ext_root}
            continue
        # Ф8: ed25519 signature verification
        sigs = manifest.get("signatures", [])
        if sigs:
            sig_ok = False
            for sig_b64 in sigs:
                if manifest_v2.verify_signature(manifest, sig_b64):
                    sig_ok = True
                    break
            if not sig_ok:
                logger.error("extensions: %s signature verification FAILED — skipping", ext_name)
                _REGISTRY[ext_name] = {"name": ext_name, "manifest": manifest,
                                        "ok": False, "dir": ext_root, "error": "bad_signature"}
                continue

        has_backend = manifest.get("backend", False)
        ok = False
        if has_backend:
            # Ф1: scoped ctx (9 hands by capabilities)
            ctx = _build_scoped_ctx(ext_name, manifest, ext_root)
            ok = _import_backend(ext_dir, ctx)
            # Ф4: register on_shutdown hook via atexit
            if ok:
                def _shutdown_hook(ctx=ctx, name=ext_name):
                    # Call on_shutdown on all loaded modules
                    for reg_name, reg_info in _REGISTRY.items():
                        mod = reg_info.get("_module")
                        if mod:
                            _call_extension_hook(mod, "on_shutdown", ctx if reg_name == name else reg_info.get("_ctx", {}))
                atexit.register(_shutdown_hook)

        _REGISTRY[ext_name] = {
            "name": ext_name,
            "manifest": manifest,
            "ok": ok or not has_backend,
            "dir": ext_dir,
        }

    _LOADED = True
    logger.info("extensions: loaded %d extension(s)", len(_REGISTRY))
    return _REGISTRY


def emit_request_event(ctx: dict, profile: dict):
    """Ф4: Emit 'request' event before sending to the model.

    Called from main.py after MCP lazy-register.
    Each plugin's on_request hook is called (fault-isolated).
    """
    _event_bus.emit("request", ctx, profile)


def emit_session_event(sess: dict):
    """Ф4: Emit 'session' event on chat session start."""
    _event_bus.emit("session", sess)


def get_registry() -> dict:
    if not _LOADED:
        load_extensions()
    return _REGISTRY


# ---- Вкл/выкл расширений (persist) ----
# Состояние хранится в extensions_state.json: {name: bool}. По умолчанию все вкл.
def _state_file() -> str:
    import sys
    if os.environ.get("AMT_EXTENSIONS_STATE"):
        return os.environ["AMT_EXTENSIONS_STATE"]
    if getattr(sys, "frozen", False):
        return os.path.join(os.path.dirname(sys.executable), "_internal", "extensions_state.json")
    return os.path.join(os.path.dirname(__file__), "..", "..", "extensions_state.json")


def _load_state() -> dict:
    p = _state_file()
    if os.path.exists(p):
        try:
            with open(p, "r", encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d, dict):
                return d
        except Exception:
            pass
    return {}


def _save_state(state: dict):
    p = _state_file()
    os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def is_enabled(name: str) -> bool:
    """Включено ли расширение (по умолчанию True, если не выключено явно)."""
    st = _load_state()
    return st.get(name, True)


def set_enabled(name: str, enabled: bool) -> bool:
    """Вкл/выкл расширение. Записывает состояние в extensions_state.json."""
    st = _load_state()
    st[name] = bool(enabled)
    _save_state(st)
    return enabled


def list_for_api() -> list:
    """Публичный список для GET /api/extensions/list (с флагом enabled)."""
    reg = get_registry()
    out = []
    for name, info in reg.items():
        m = info.get("manifest", {})
        out.append({
            "name": name,
            "version": m.get("version", "0.0.0"),
            "description": m.get("description", ""),
            "frontend": m.get("frontend", False),
            "backend": m.get("backend", False),
            "ok": info.get("ok", False),
            "enabled": is_enabled(name),
            "coding": m.get("coding", False),
            # P0 manifest v2 fields
            "kind": m.get("kind", []),
            "capabilities": m.get("capabilities", []),
            "provides": m.get("provides", {}),
            "license": m.get("license", ""),
            "publisher": m.get("publisher", ""),
        })
    return out


def list_with_root_for_api() -> dict:
    """Список расширений + корневой каталог (для UI: показать путь)."""
    return {"extensions": list_for_api(), "dir": extensions_root()}


def remove_extension(name: str) -> dict:
    """Удаляет расширение: папку, запись состояния и запись в реестре.

    Returns: {"ok": bool, "error": str|None, "removed_dir": str|None}
    """
    import shutil
    reg = get_registry()
    info = reg.get(name)
    if not info:
        return {"ok": False, "error": "Неизвестное расширение", "code": "not_found"}

    ext_dir = info.get("dir")
    # Безопасность: только внутри корневого каталога расширений
    root = extensions_root()
    if ext_dir and os.path.abspath(ext_dir).startswith(os.path.abspath(root) + os.sep):
        try:
            shutil.rmtree(ext_dir)
        except Exception as e:
            logger.warning("extensions: failed to remove dir %s: %s", ext_dir, e)
            return {"ok": False, "error": f"Не удалось удалить папку: {e}"}
    # Удаляем запись состояния
    st = _load_state()
    st.pop(name, None)
    _save_state(st)
    # Убираем из реестра и пересканируем
    reg.pop(name, None)
    global _LOADED
    _LOADED = False
    load_extensions()
    return {"ok": True, "removed_dir": ext_dir}
