# backend/ai_engine/sandbox.py
"""Sandbox — restricted __import__ for Python plugin backends.

P1 WS2: in-process isolation for plugins that opt in. A plugin that declares
`manifest.permissions.sandbox.imports` gets a restricted import shim: only the
declared modules (plus a small safe allow-list) can be imported. Everything
else raises ImportError, so `import os; os.system(...)` / `subprocess` /
`socket` are blocked unless explicitly granted.

P0 backward-compat: if a manifest has NO `permissions.sandbox` key, the sandbox
is DISABLED and the plugin imports with the normal __import__ (unchanged P0).

The plugin keeps its capability hands (ctx.process is still the only way to
spawn binaries; ctx.config the only data path). The sandbox blocks *direct*
standard-library access in plugin code that the plugin did not declare.
"""
from __future__ import annotations

import builtins
import importlib
import logging
from typing import Any

log = logging.getLogger(__name__)


# Modules every plugin may import (safe, pure-data). The dangerous I/O /
# process / network modules are NOT here and must be explicitly granted.
SAFE_ALLOWLIST = frozenset({
    "json", "logging", "dataclasses", "typing", "collections",
    "abc", "contextlib", "functools", "itertools", "enum",
    "re", "threading", "queue", "time", "math", "random",
    "string", "base64", "hashlib", "hmac", "binascii", "copy",
})


class SandboxImportError(ImportError):
    """Raised when a plugin tries to import a module not in its allow-list."""
    pass


class SandboxedModule:
    """Wraps a plugin backend module exec under a restricted __import__.

    allowed_imports: explicit list of module names the plugin may import
    (e.g. ["os", "subprocess"]). Merged with SAFE_ALLOWLIST.
    """

    def __init__(self, allowed_imports: list[str] | None = None) -> None:
        self.allowed: frozenset[str] = frozenset(
            SAFE_ALLOWLIST | set(allowed_imports or [])
        )

    def make_import(self) -> Any:
        """Return a restricted __import__ that enforces the allow-list."""
        allowed = self.allowed

        def _restricted_import(name, *args, **kwargs):
            # name may be dotted ("pkg.sub"); check top-level package.
            top = name.split(".")[0]
            if top not in allowed:
                raise SandboxImportError(
                    f"module {name!r} is not permitted by the plugin sandbox; "
                    f"declare it in manifest.permissions.sandbox.imports"
                )
            return importlib.__import__(name, *args, **kwargs)

        return _restricted_import

    def run_module(self, module: Any) -> None:
        """Re-exec the module code with the restricted __import__ in globals.

        module: a freshly-created module object (from importlib.util).
        This re-runs the module code using the sandboxed import so
        top-level `import X` statements inside the plugin are restricted.
        """
        spec = module.__spec__
        if spec is None:
            return
        loader = spec.loader
        if loader is None:
            return
        code = loader.get_code(spec.name)
        # Put __import__ into the module's globals so IMPORT_NAME resolves it.
        # Also override __builtins__ with a restricted version.
        imp = self.make_import()
        module.__dict__["__import__"] = imp
        # If __builtins__ is a module, replace with a dict containing our shim
        import builtins as _b
        if isinstance(module.__dict__.get("__builtins__"), dict):
            module.__dict__["__builtins__"]["__import__"] = imp
        else:
            module.__dict__["__builtins__"] = {"__import__": imp}
        exec(code, module.__dict__)
        log.info("sandbox: exec'd %s with allowed=%d modules",
                 spec.name, len(self.allowed))


def sandbox_enabled(manifest: dict) -> bool:
    """A manifest opts into the sandbox when it has permissions.sandbox."""
    return "sandbox" in (manifest.get("permissions") or {})


def allowed_imports_from_manifest(manifest: dict) -> list[str]:
    """Extract the declared import allow-list from a manifest."""
    perms = manifest.get("permissions") or {}
    sb = perms.get("sandbox") or {}
    imports = sb.get("imports") or []
    return [str(x) for x in imports if isinstance(x, str)]


def make_sandboxed_globals(allowed_imports: list[str] | None = None) -> dict:
    """Build a module-global dict whose __import__ is restricted.

    Returns a dict that can be passed as `locals`/`globals` when exec'ing a
    plugin backend, so all top-level imports go through the shim.
    """
    sb = SandboxedModule(allowed_imports)
    g: dict[str, Any] = {"__name__": "__sandbox__"}
    g["__import__"] = sb.make_import()
    return g
