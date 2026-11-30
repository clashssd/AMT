"""Tests for manifest_v2.py — F5 + F8."""
import json
import pytest
from ai_engine.manifest_v2 import (
    validate_manifest,
    is_valid_manifest,
    check_engine_compatibility,
    ENGINE_VERSION,
)


def test_minimal_valid_manifest():
    m = {"name": "test", "version": "1.0.0"}
    assert is_valid_manifest(m)


def test_missing_name_fails():
    m = {"version": "1.0.0"}
    assert not is_valid_manifest(m)


def test_missing_version_fails():
    m = {"name": "test"}
    assert not is_valid_manifest(m)


def test_unknown_capability_fails():
    m = {"name": "test", "version": "1.0.0", "capabilities": ["nonexistent_cap"]}
    errs = validate_manifest(m)
    assert any("unknown capability" in e for e in errs)


def test_valid_capabilities_pass():
    m = {"name": "test", "version": "1.0.0", "capabilities": ["registry", "process", "log", "config"]}
    assert is_valid_manifest(m)


def test_provides_must_be_dict():
    m = {"name": "test", "version": "1.0.0", "provides": ["bad"]}
    errs = validate_manifest(m)
    assert any("provides" in e for e in errs)


def test_provides_tools_must_be_list():
    m = {"name": "test", "version": "1.0.0", "provides": {"tools": "not_a_list"}}
    errs = validate_manifest(m)
    assert any("provides.tools" in e for e in errs)


def test_permissions_process_spawn_must_be_list():
    m = {"name": "test", "version": "1.0.0", "permissions": {"process": {"spawn": "bad"}}}
    errs = validate_manifest(m)
    assert any("spawn" in e for e in errs)


def test_requires_engine_must_be_string():
    m = {"name": "test", "version": "1.0.0", "requires": {"engine": 123}}
    errs = validate_manifest(m)
    assert any("requires.engine" in e for e in errs)


def test_engine_compatibility_satisfied():
    assert check_engine_compatibility(">=1.0.0")
    assert check_engine_compatibility(">=1.1.0")
    assert check_engine_compatibility("=" + ENGINE_VERSION)


def test_engine_compatibility_not_satisfied():
    # ENGINE_VERSION is 1.1.49 — requiring >=9.9.9 should fail
    assert not check_engine_compatibility(">=9.9.9")


def test_engine_compatibility_no_constraint():
    assert check_engine_compatibility("")
    assert check_engine_compatibility(None)


def test_full_vm_manifest_valid():
    m = {
        "name": "vm-workstation",
        "version": "0.1.0",
        "kind": ["tool", "process", "ui", "data", "event"],
        "capabilities": ["registry", "process", "log", "config", "events"],
        "provides": {
            "tools": ["vm_provision", "vm_start", "vm_stop"],
            "providers": ["virt.qemu"],
        },
        "permissions": {
            "process": {
                "spawn": ["qemu-system-x86_64"],
                "atexit": True,
                "caps": {"cpu": 2, "ram_gb": 2, "disk_gb": 8, "pool": 1},
            },
            "network": "nat",
            "mount": "none",
        },
        "requires": {"engine": ">=1.2.0"},
        "entry": "backend.py",
        "frontend": "index.js",
        "license": "MIT",
        "publisher": "org",
    }
    assert is_valid_manifest(m)


def test_full_llm_local_manifest_valid():
    m = {
        "name": "llm-local",
        "version": "0.1.0",
        "kind": ["tool", "media", "provider", "ui", "data"],
        "capabilities": ["registry", "providers", "ui", "config", "log"],
        "provides": {
            "tools": ["generate_image_local", "generate_video_local"],
            "providers": ["media.local"],
        },
        "permissions": {
            "process": {
                "spawn": ["llama-server", "ollama"],
                "atexit": True,
                "caps": {"cpu": 4, "ram_gb": 8, "disk_gb": 32, "pool": 1},
            },
            "network": "none",
            "mount": "ro",
        },
        "requires": {"engine": ">=1.2.0"},
    }
    assert is_valid_manifest(m)
