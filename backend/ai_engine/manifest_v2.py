# backend/ai_engine/manifest_v2.py
"""Manifest v2 — schema + ed25519 signing для платных плагинов.

Ф5: Новый формат manifest (kind, capabilities, provides, permissions, requires, signatures)
Ф8: Подпись ed25519 — public key в ядре (open), приватный ключ в amt-signing-keys (private).

Ядро на install:
  1. Читает manifest
  2. Проверяет schema (required fields)
  3. Проверяет requires.engine (compat)
  4. Проверяет ed25519 подпись (если signatures есть)
  5. Даёт scoped grant (permissions, по safety-полу)
"""
from __future__ import annotations
import json
import logging
import os
import re
from typing import Any, Optional

log = logging.getLogger(__name__)

# ---- Engine version ----
ENGINE_VERSION = "1.2.0"


def _parse_semver(s: str) -> tuple:
    """Parse '1.2.3' -> (1, 2, 3). Returns (0,) on failure."""
    m = re.match(r"^(\d+)\.(\d+)(?:\.(\d+))?", s)
    if not m:
        return (0,)
    parts = [int(m.group(i)) for i in (1, 2, 3) if m.group(i)]
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)


def check_engine_compatibility(requires_engine: str) -> bool:
    """Check if ENGINE_VERSION satisfies requires_engine (e.g. '>=1.2.0')."""
    m = re.match(r"^\s*(>=|>|<=|<|=|==)?\s*(\d+\.\d+(?:\.\d+)?)", requires_engine or "")
    if not m:
        return True  # no constraint
    op = m.group(1) or ">="
    required = _parse_semver(m.group(2))
    current = _parse_semver(ENGINE_VERSION)
    if op == ">=":
        return current >= required
    elif op == ">":
        return current > required
    elif op == "<=":
        return current <= required
    elif op == "<":
        return current < required
    elif op in ("=", "=="):
        return current == required
    return True


# ---- ed25519 signing (using cryptography library) ----

def _public_key_file() -> str:
    """Path to the public ed25519 key embedded in the engine (open source)."""
    if os.environ.get("AMT_SIGNING_PUBKEY"):
        return os.environ["AMT_SIGNING_PUBKEY"]
    # Default: next to this file
    return os.path.join(os.path.dirname(__file__), "signing_pubkey.pub")


def verify_signature(manifest: dict, signature_b64: str) -> bool:
    """Verify the ed25519 signature of a manifest.

    manifest: the manifest dict WITHOUT the 'signatures' key.
    signature_b64: base64-encoded ed25519 signature.
    Returns True if valid, False otherwise.
    """
    import base64
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.serialization import load_der_public_key

    pub_key_file = _public_key_file()
    if not os.path.exists(pub_key_file):
        log.warning("manifest_v2: public key file not found: %s", pub_key_file)
        return False

    with open(pub_key_file, "rb") as f:
        pub_key = load_der_public_key(f.read())

    # Canonical JSON (sorted keys, no extra whitespace)
    manifest_copy = {k: v for k, v in manifest.items() if k != "signatures"}
    payload = json.dumps(manifest_copy, sort_keys=True, separators=(",", ":")).encode()

    try:
        sig = base64.b64decode(signature_b64)
        pub_key.verify(sig, payload)
        return True
    except InvalidSignature:
        log.warning("manifest_v2: signature verification FAILED for %s", manifest.get("name"))
        return False
    except Exception as e:
        log.error("manifest_v2: signature verification error: %s", e)
        return False


# ---- Schema validation ----

REQUIRED_FIELDS = {
    "name": str,
    "version": str,
}

OPTIONAL_FIELD_TYPES = {
    "description": str,
    "kind": list,
    "capabilities": list,
    "provides": dict,
    "permissions": dict,
    "requires": dict,
    "entry": str,
    "frontend": (str, bool),  # can be a path string or a boolean flag
    "license": str,
    "publisher": str,
    "signatures": list,
    "backend": bool,
    "coding": bool,
    "activation": list,       # P1: list of activation events (default ["startup"])
    "contributes": dict,       # P1: declarative UI (commands/menus/views/configuration)
}

# P1: default activation events (backward-compat — all plugins activate at startup)
DEFAULT_ACTIVATION = ["startup"]


def validate_manifest(manifest: dict) -> list[str]:
    """Validate a manifest dict against the v2 schema.

    Returns list of error strings (empty = valid).
    """
    errors: list[str] = []

    # Required fields
    for field, ftype in REQUIRED_FIELDS.items():
        if field not in manifest:
            errors.append(f"missing required field: {field}")
        elif not isinstance(manifest[field], ftype):
            errors.append(f"field {field} must be {ftype.__name__}")

    # Optional field types
    for field, ftype in OPTIONAL_FIELD_TYPES.items():
        if field in manifest:
            val = manifest[field]
            if isinstance(ftype, tuple):
                if not isinstance(val, ftype):
                    errors.append(f"field {field} must be {'|'.join(t.__name__ for t in ftype)}")
            elif not isinstance(val, ftype):
                errors.append(f"field {field} must be {ftype.__name__}")

    # capabilities must be a list of strings from known set
    KNOWN_CAPS = {"registry", "process", "log", "config", "events",
                  "providers", "ui", "agents", "secrets", "tools", "windows"}
    caps = manifest.get("capabilities", [])
    if isinstance(caps, list):
        for c in caps:
            if c not in KNOWN_CAPS:
                errors.append(f"unknown capability: {c!r}")

    # provides.tools must be a list
    provides = manifest.get("provides", {})
    if isinstance(provides, dict):
        for key in ("tools", "providers", "ui"):
            val = provides.get(key, [])
            if not isinstance(val, list):
                errors.append(f"provides.{key} must be a list")

    # permissions.process.spawn must be a list
    perms = manifest.get("permissions", {})
    if isinstance(perms, dict):
        proc = perms.get("process", {})
        if isinstance(proc, dict):
            spawn_list = proc.get("spawn", [])
            if not isinstance(spawn_list, list):
                errors.append("permissions.process.spawn must be a list")

    # requires.engine
    reqs = manifest.get("requires", {})
    if isinstance(reqs, dict):
        engine = reqs.get("engine")
        if engine is not None and not isinstance(engine, str):
            errors.append("requires.engine must be a string")

    return errors


def is_valid_manifest(manifest: dict) -> bool:
    return len(validate_manifest(manifest)) == 0
