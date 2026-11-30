# backend/ai_engine/plugin_config.py
"""PluginConfig — secure data-channel для плагинов (Ф9).

Два типа данных, два пути:
  1. Секреты (ключи, токены, приватные URL) — Fernet-шифр + per-plugin
     namespace-хранилище, 0600, in-memory на runtime.
     Плагин получает scoped-руку ctx.config.get_secret(name).
     Зеркало providers.key + _in_memory_secrets из main.py.

  2. Не-секреты (ссылки, URL, конфиг, метки) — plain-JSON per-plugin
     config-хранилище в extensions_state.json (расширяем на "config" namespace).

Safety:
  - capability-gate: плагин получает руки только если объявил "config" в
    manifest capabilities.
  - No exfil: плагин не перечисляет чужие секреты. Ключ не уходит в
    extensions_state.json / manifest / settings.json.
  - Trace: каждый доступ к секрету логируется JSONL (trace_id).
"""
from __future__ import annotations
import json
import logging
import os
import sys
import time
from typing import Optional

log = logging.getLogger(__name__)

# ---- Fernet key management (mirrors providers.key pattern) ----


def _plugin_key_file() -> str:
    if os.environ.get("AMT_PLUGIN_KEY_FILE"):
        return os.environ["AMT_PLUGIN_KEY_FILE"]
    if getattr(sys, "frozen", False):
        return os.path.join(os.path.dirname(sys.executable), "_internal", "plugin_secrets.key")
    return os.path.join(os.path.dirname(__file__), "..", "..", "plugin_secrets.key")


def _get_fernet():
    """Lazily create/load the Fernet key for plugin secrets."""
    from cryptography.fernet import Fernet
    key_file = _plugin_key_file()
    os.makedirs(os.path.dirname(key_file), exist_ok=True)
    if os.path.exists(key_file):
        with open(key_file, "rb") as f:
            return Fernet(f.read().strip())
    key = Fernet.generate_key()
    with open(key_file, "wb") as f:
        f.write(key)
    # 0600
    try:
        os.chmod(key_file, 0o600)
    except OSError:
        pass
    return Fernet(key)


# ---- In-memory secrets store (like _in_memory_secrets in main.py) ----
_in_memory_plugin_secrets: dict[str, dict] = {}
# plugin_name -> {secret_name: ciphertext}


def _plugin_secrets_file() -> str:
    """Per-plugin Fernet-encrypted secrets file."""
    if os.environ.get("AMT_PLUGIN_SECRETS_FILE"):
        return os.environ["AMT_PLUGIN_SECRETS_FILE"]
    if getattr(sys, "frozen", False):
        return os.path.join(os.path.dirname(sys.executable), "_internal", "plugin_secrets.json")
    return os.path.join(os.path.dirname(__file__), "..", "..", "plugin_secrets.json")


def _load_secrets_store() -> dict:
    """Load persisted secrets (encrypted) into memory."""
    global _in_memory_plugin_secrets
    p = _plugin_secrets_file()
    if os.path.exists(p):
        try:
            with open(p, "r", encoding="utf-8") as f:
                _in_memory_plugin_secrets = json.load(f)
            if not isinstance(_in_memory_plugin_secrets, dict):
                _in_memory_plugin_secrets = {}
        except Exception:
            _in_memory_plugin_secrets = {}
    return _in_memory_plugin_secrets


def _save_secrets_store():
    p = _plugin_secrets_file()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(_in_memory_plugin_secrets, f, ensure_ascii=False, indent=2)
    try:
        os.chmod(p, 0o600)
    except OSError:
        pass


class PluginConfig:
    """Secure data-channel for plugins.

    Per-plugin namespaced storage:
      - secrets: Fernet-encrypted, 0600, in-memory + on-disk
      - config:  plain-JSON in extensions_state.json under "config" key
    """

    def __init__(self, plugin_name: str, capabilities: list[str] | None = None,
                 state_path: str | None = None, secrets_path: str | None = None):
        self.plugin_name = plugin_name
        self._caps = set(capabilities or [])
        self._state_path = state_path
        self._secrets_path = secrets_path
        if "config" not in self._caps:
            # Scoped grant: no config capability → no hands
            self._has_config = False
            self._has_secrets = False
        else:
            self._has_config = True
            # secrets are a sub-capability of config
            self._has_secrets = "secrets" in self._caps

    # ---- Capability-gated access ----

    @property
    def can_access_config(self) -> bool:
        return self._has_config

    @property
    def can_access_secrets(self) -> bool:
        return self._has_secrets

    # ---- Plain JSON config (non-secrets) ----

    def get(self, key: str, default: Optional[Any] = None) -> Optional[Any]:
        """Get a plain config value (non-secret). Scoped to this plugin."""
        if not self._has_config:
            raise PermissionError(f"plugin {self.plugin_name!r} has no 'config' capability")
        state = self._load_state()
        plugin_cfg = state.get("config", {}).get(self.plugin_name, {})
        return plugin_cfg.get(key, default)

    def set(self, key: str, value: Any) -> None:
        """Set a plain config value. Scoped to this plugin."""
        if not self._has_config:
            raise PermissionError(f"plugin {self.plugin_name!r} has no 'config' capability")
        state = self._load_state()
        state.setdefault("config", {}).setdefault(self.plugin_name, {})[key] = value
        self._save_state(state)

    def _load_state(self) -> dict:
        if self._state_path:
            p = self._state_path
        else:
            p = _config_state_file()
        if os.path.exists(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    d = json.load(f)
                if isinstance(d, dict):
                    return d
            except Exception:
                pass
        return {}

    def _save_state(self, state: dict):
        if self._state_path:
            p = self._state_path
        else:
            p = _config_state_file()
        os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)

    # ---- Fernet-encrypted secrets ----

    def get_secret(self, name: str) -> Optional[str]:
        """Get a decrypted secret value. Returns None if not found.

        Raises PermissionError if the plugin lacks the 'secrets' capability.
        Each access is traced via log (plugin, name, result).
        """
        if not self._has_secrets:
            log.warning("plugin_config: %s attempted get_secret(%r) without 'secrets' capability",
                        self.plugin_name, name)
            raise PermissionError(f"plugin {self.plugin_name!r} has no 'secrets' capability")
        store = self._load_secrets()
        plugin_store = store.get(self.plugin_name, {})
        cipher = plugin_store.get(name)
        if cipher is None:
            log.info("plugin_config: %s.get_secret(%r) -> None (not set)", self.plugin_name, name)
            return None
        try:
            from cryptography.fernet import Fernet
            f = _get_fernet()
            plain = f.decrypt(cipher.encode()).decode()
            log.info("plugin_config: %s.get_secret(%r) -> ok (len=%d)",
                     self.plugin_name, name, len(plain))
            return plain
        except Exception as e:
            log.error("plugin_config: %s.get_secret(%r) decrypt failed: %s",
                      self.plugin_name, name, e)
            return None

    def set_secret(self, name: str, value: str) -> None:
        """Store an encrypted secret. Scoped to this plugin.

        Raises PermissionError if the plugin lacks the 'secrets' capability.
        """
        if not self._has_secrets:
            log.warning("plugin_config: %s attempted set_secret(%r) without 'secrets' capability",
                        self.plugin_name, name)
            raise PermissionError(f"plugin {self.plugin_name!r} has no 'secrets' capability")
        from cryptography.fernet import Fernet
        f = _get_fernet()
        cipher = f.encrypt(value.encode()).decode()
        store = self._load_secrets()
        store.setdefault(self.plugin_name, {})[name] = cipher
        self._save_secrets(store)
        log.info("plugin_config: %s.set_secret(%r) -> stored", self.plugin_name, name)

    def list_secret_names(self) -> list[str]:
        """List secret names for THIS plugin only (no cross-plugin enumeration)."""
        if not self._has_secrets:
            return []
        store = self._load_secrets()
        return list(store.get(self.plugin_name, {}).keys())

    def delete_secret(self, name: str) -> bool:
        if not self._has_secrets:
            return False
        store = self._load_secrets()
        plugin_store = store.get(self.plugin_name, {})
        if name in plugin_store:
            del plugin_store[name]
            self._save_secrets(store)
            return True
        return False

    def _load_secrets(self) -> dict:
        if self._secrets_path:
            p = self._secrets_path
        else:
            p = _plugin_secrets_file()
        if os.path.exists(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    d = json.load(f)
                if isinstance(d, dict):
                    return d
            except Exception:
                pass
        return {}

    def _save_secrets(self, store: dict):
        if self._secrets_path:
            p = self._secrets_path
        else:
            p = _plugin_secrets_file()
        os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(store, f, ensure_ascii=False, indent=2)
        try:
            os.chmod(p, 0o600)
        except OSError:
            pass


# ---- Plain-JSON config state (in extensions_state.json, "config" key) ----

def _config_state_file() -> str:
    # Same file as extensions._state_file() but we access via the same path
    if os.environ.get("AMT_EXTENSIONS_STATE"):
        return os.environ["AMT_EXTENSIONS_STATE"]
    if getattr(sys, "frozen", False):
        return os.path.join(os.path.dirname(sys.executable), "_internal", "extensions_state.json")
    return os.path.join(os.path.dirname(__file__), "..", "..", "extensions_state.json")


def _load_config_state() -> dict:
    p = _config_state_file()
    if os.path.exists(p):
        try:
            with open(p, "r", encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d, dict):
                return d
        except Exception:
            pass
    return {}


def _save_config_state(state: dict):
    p = _config_state_file()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
