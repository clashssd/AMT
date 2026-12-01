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

P1 AutoMT-каркас: два корня каталога.
  - `extensions/`   — публичный каталог (виден в GET /api/extensions/list)
  - `auto-plugins/` — платный/скрытый каталог (НЕ виден в публичном списке,
    но активен и отдаёт contributes). Плагин "не светится" в общем доступе.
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
from ai_engine.manifest_v2 import DEFAULT_ACTIVATION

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


def _auto_plugins_dir() -> str:
    """P1 AutoMT: отдельный каталог платных плагинов (auto-plugins/),
    скрытый из публичного списка расширений. Override через AMT_AUTO_PLUGINS_DIR.
    PyInstaller: _internal/auto-plugins; dev: ../.. /auto-plugins."""
    import sys
    if os.environ.get("AMT_AUTO_PLUGINS_DIR"):
        return os.environ["AMT_AUTO_PLUGINS_DIR"]
    if getattr(sys, "frozen", False):
        return os.path.join(os.path.dirname(sys.executable), "_internal", "auto-plugins")
    return os.path.join(os.path.dirname(__file__), "..", "..", "auto-plugins")


def _scan_roots() -> list:
    """P1 AutoMT: список пар (root_path, root_label) для сканирования плагинов.
    extensions/ = публичный каталог; auto-plugins/ = платный/скрытый каталог."""
    roots = [
        (os.path.abspath(_extensions_dir()), "extensions"),
        (os.path.abspath(_auto_plugins_dir()), "auto-plugins"),
    ]
    return [r for r in roots if os.path.isdir(r[0])]


def extensions_root() -> str:
    """Публичная обёртка: абсолютный путь к публичному каталогу расширений."""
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


def _import_backend(ext_dir: str, ctx: dict, manifest: dict | None = None):
    """Загрузить backend.py расширения и вызвать init(ctx).

    P1 WS2: if manifest declares permissions.sandbox, the plugin code runs
    under a restricted __import__ (only SAFE_ALLOWLIST + declared imports).
    P0 backward-compat: no permissions.sandbox -> normal import, unchanged.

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
        # P1 sandbox: opt-in via manifest.permissions.sandbox
        from ai_engine import sandbox as _sb
        sb = None
        if manifest is not None and _sb.sandbox_enabled(manifest):
            allowed = _sb.allowed_imports_from_manifest(manifest)
            sb = _sb.SandboxedModule(allowed)
            logger.info("extensions: sandbox ENABLED for %s (allowed=%s)",
                        os.path.basename(ext_dir), allowed)
        if sb is not None:
            sb.run_module(module)
        else:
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
        # P1 WS3: declarative UI hand — parses manifest.contributes so the
        # frontend can build commands/menus/views/config without running plugin code.
        from ai_engine.ui_contributes import UiContributes
        ctx["ui"] = UiContributes(manifest)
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
    """Сканирует extensions/ и auto-plugins/ и загружает все backend-расширения.

    P0: каждый плагин получает scoped-ctx (9 рук по capabilities).
    Ф4: lifecycle hooks (init, on_request, on_session, on_shutdown).
    Ф5: manifest v2 validation + engine compatibility check.
    Ф8: ed25519 signature verification (if signatures present).
    P1 AutoMT: два корня (extensions публичный + auto-plugins скрытый).
    Идемпотентно: второй вызов не повторяет init (кроме как при AMT_EXT_RELOAD=1).
    """
    global _LOADED
    if _LOADED and not os.environ.get("AMT_EXT_RELOAD"):
        return _REGISTRY

    _scan_manifests()
    for ext_name, info in list(_REGISTRY.items()):
        if info.get("activated"):
            continue
        activation = info.get("activation") or ["startup"]
        if "startup" in activation:
            _activate(ext_name)

    _LOADED = True
    logger.info("extensions: loaded %d manifest(s), %d activated",
                len(_REGISTRY), sum(1 for i in _REGISTRY.values() if i.get("activated")))
    return _REGISTRY


def _scan_manifests() -> None:
    """P1 cheap scan: register manifest metadata WITHOUT importing backend.py.

    Сканирует ОБА корня (extensions/ + auto-plugins/), тегит каждый реестр-вход
    меткой "root" ("extensions" или "auto-plugins"). Заполняет declared_binaries
    ProcessManager. Проверки engine-compat (F5) и подписи (F8) выполняются здесь.
    Публичный каталог и скрытый каталог разделяются меткой root, чтобы
    list_for_api() мог скрыть auto-plugins из общего списка.
    """
    roots = _scan_roots()
    if not roots:
        logger.info("extensions: no plugin roots found, skipping")
        return

    all_binaries: list[str] = []
    seen_names: set[str] = set()

    for root_path, root_label in roots:
        for name in sorted(os.listdir(root_path)):
            ext_dir = os.path.join(root_path, name)
            if not os.path.isdir(ext_dir):
                continue
            manifest = _load_manifest(ext_dir)
            if manifest is None:
                continue
            ext_name = manifest.get("name", name)
            seen_names.add(ext_name)
            activation = manifest.get("activation") or DEFAULT_ACTIVATION

            errors = manifest_v2.validate_manifest(manifest)
            if errors:
                logger.warning("extensions: %s manifest errors: %s", ext_name, errors)

            req_engine = manifest.get("requires", {}).get("engine")
            if req_engine and not manifest_v2.check_engine_compatibility(req_engine):
                logger.warning("extensions: %s requires engine %s, current=%s — skipping",
                               ext_name, req_engine, manifest_v2.ENGINE_VERSION)
                _REGISTRY[ext_name] = {"name": ext_name, "manifest": manifest,
                                        "dir": ext_dir, "ok": False, "activated": False,
                                        "activation": activation, "root": root_label,
                                        "error": "engine_compat"}
                continue

            sigs = manifest.get("signatures", [])
            if sigs and not any(manifest_v2.verify_signature(manifest, s) for s in sigs):
                logger.error("extensions: %s signature verification FAILED — skipping", ext_name)
                _REGISTRY[ext_name] = {"name": ext_name, "manifest": manifest,
                                        "dir": ext_dir, "ok": False, "activated": False,
                                        "activation": activation, "root": root_label,
                                        "error": "bad_signature"}
                continue

            _REGISTRY[ext_name] = {"name": ext_name, "manifest": manifest,
                                    "dir": ext_dir, "ok": False, "activated": False,
                                    "activation": activation, "root": root_label}
            proc_perms = manifest.get("permissions", {}).get("process", {})
            if isinstance(proc_perms, dict):
                all_binaries.extend(proc_perms.get("spawn", []))

    # Drop stale registry entries that no longer exist on disk (any root).
    for ext_name in [k for k, v in _REGISTRY.items()
                     if k not in seen_names and not v.get("activated")]:
        _REGISTRY.pop(ext_name, None)

    _process_manager.declared_binaries = list(set(all_binaries))


def _activate(ext_name: str) -> bool:
    """P1: import one extension's backend.py and run init(ctx). Fault-isolated."""
    info = _REGISTRY.get(ext_name)
    if not info or info.get("activated"):
        return False
    manifest = info["manifest"]
    ext_dir = info["dir"]
    has_backend = manifest.get("backend", False) or os.path.exists(os.path.join(ext_dir, "backend.py"))
    ok = False
    if has_backend:
        # ext_root for the plugin's own data dir = its own catalog root
        root = info.get("root") or "extensions"
        ctx_root = os.path.abspath(_auto_plugins_dir()) if root == "auto-plugins" else os.path.abspath(_extensions_dir())
        ctx = _build_scoped_ctx(ext_name, manifest, ctx_root)
        ok = _import_backend(ext_dir, ctx, manifest)
        if ok:
            def _shutdown_hook(ctx=ctx, name=ext_name):
                for reg_name, reg_info in _REGISTRY.items():
                    mod = reg_info.get("_module")
                    if mod:
                        _call_extension_hook(
                            mod, "on_shutdown",
                            ctx if reg_name == name else reg_info.get("_ctx", {}))
            atexit.register(_shutdown_hook)
    info["ok"] = ok or not has_backend
    info["activated"] = True
    logger.info("extensions: activated %s (ok=%s, root=%s)", ext_name, info["ok"], info.get("root"))
    return ok


def activate_on_event(event_type: str, payload: dict | None = None) -> int:
    """P1: lazily activate plugins whose activation list matches an event."""
    payload = payload or {}
    if event_type == "request":
        mode = payload.get("chat_mode")
        matched = [f"chat_mode:{mode}"] if mode else []
    elif event_type == "tool":
        matched = [f"tool:{payload.get('tool')}"]
    elif event_type == "command":
        matched = [f"command:{payload.get('command')}"]
    elif event_type == "provider":
        matched = [f"provider:{payload.get('namespace')}"]
    else:
        return 0
    activated = 0
    for ext_name, info in list(_REGISTRY.items()):
        if info.get("activated") or info.get("error"):
            continue
        if not is_enabled(ext_name):
            continue
        activation = info.get("activation") or ["startup"]
        if any(m in activation for m in matched):
            if _activate(ext_name):
                activated += 1
    return activated

def emit_request_event(ctx: dict, profile: dict):
    """P1: lazily activate chat_mode plugins, then emit 'request' event."""
    activate_on_event("request", {"chat_mode": profile.get("chat_mode")})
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
    """Публичный список для GET /api/extensions/list (с флагом enabled).

    P1 AutoMT: показывает ТОЛЬКО публичный каталог (root == "extensions").
    Платный/скрытый каталог (auto-plugins) НЕ светится в общем списке —
    плагин активен и отдаёт contributes, но не виден в каталоге.
    Записи без метки root (старые P0/P1, до введения двух корней) трактуются
    как публичные (root == "extensions") ради обратной совместимости.
    """
    reg = get_registry()
    out = []
    for name, info in reg.items():
        # Скрытый каталог (auto-plugins) исключается из публичного списка
        if info.get("root") == "auto-plugins":
            continue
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
            # P1 activation
            "activated": bool(info.get("activated", False)),
            "activation": info.get("activation") or m.get("activation") or ["startup"],
        })
    return out


def list_with_root_for_api() -> dict:
    """Список расширений + корневой каталог (для UI: показать путь)."""
    return {"extensions": list_for_api(), "dir": extensions_root()}


def collect_contributes() -> dict:
    """P1 WS3: aggregated declarative UI contribution points from all ACTIVATED
    plugins that expose a `ui` hand (Оба каталога, включая скрытый auto-plugins).
    Returns {"commands": [...], "menus": [...], "views": [...], "configuration": [...]}
    — каждый элемент помечен именем плагина.
    """
    from ai_engine.ui_contributes import UiContributes
    out = {"commands": [], "menus": [], "views": [], "configuration": []}
    for name, info in get_registry().items():
        if not info.get("activated"):
            continue
        manifest = info.get("manifest") or {}
        if "ui" not in set(manifest.get("capabilities", [])):
            continue
        # Prefer the live ctx.ui hand if present, else parse the manifest directly.
        ctx = info.get("_ctx") or {}
        ui = ctx.get("ui")
        if not isinstance(ui, UiContributes):
            ui = UiContributes(manifest)
        blob = ui.all()
        for key, entries in blob.items():
            for e in entries:
                e["plugin"] = name
                out[key].append(e)
    return out


def remove_extension(name: str) -> dict:
    """Удаляет расширение: папку, запись состояния и запись в реестре.

    Returns: {"ok": bool, "error": str|None, "removed_dir": str|None}

    P1 AutoMT: удаление разрешено только для публичного каталога
    (root == "extensions"). Платный каталог (auto-plugins) защищён от
    публичного удаления — его папка лежит за пределами публичного корня.
    """
    import shutil
    reg = get_registry()
    info = reg.get(name)
    if not info:
        return {"ok": False, "error": "Неизвестное расширение", "code": "not_found"}

    # Скрытый каталог (auto-plugins) нельзя удалить через публичный API
    if info.get("root") == "auto-plugins":
        return {"ok": False, "error": "Платные плагины нельзя удалить из публичного каталога",
                "code": "protected"}

    ext_dir = info.get("dir")
    # Безопасность: только внутри корневого каталога публичных расширений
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
