"""Tests for vm-workstation эталон plugin — F1/F4/F6 + vm_* tools."""
import json
import os
import pytest


def _load_vm_manifest():
    path = os.path.join(os.path.dirname(__file__), "..", "extensions", "vm-workstation", "manifest.json")
    with open(path) as f:
        return json.load(f)


def test_vm_manifest_valid():
    from ai_engine.manifest_v2 import is_valid_manifest
    m = _load_vm_manifest()
    assert is_valid_manifest(m), f"manifest errors: {m}"


def test_vm_manifest_kind():
    m = _load_vm_manifest()
    assert "tool" in m["kind"]
    assert "process" in m["kind"]
    assert "ui" in m["kind"]


def test_vm_manifest_capabilities():
    m = _load_vm_manifest()
    caps = m["capabilities"]
    assert "registry" in caps
    assert "process" in caps
    assert "log" in caps
    assert "config" in caps
    assert "events" in caps


def test_vm_manifest_provides_tools():
    m = _load_vm_manifest()
    tools = m["provides"]["tools"]
    for required in ["vm_provision", "vm_start", "vm_stop", "vm_destroy", "vm_exec",
                      "vm_read_file", "vm_write_file", "vm_screenshot", "vm_snapshot",
                      "vm_restore", "vm_list", "vm_status"]:
        assert required in tools, f"missing tool: {required}"


def test_vm_manifest_permissions():
    m = _load_vm_manifest()
    perm = m["permissions"]
    assert perm["process"]["spawn"] == ["qemu-system-x86_64"]
    assert perm["process"]["caps"]["pool"] == 1
    assert perm["network"] == "nat"
    assert perm["mount"] == "none"


def test_vm_backend_module_exists():
    path = os.path.join(os.path.dirname(__file__), "..", "extensions", "vm-workstation", "backend.py")
    assert os.path.exists(path)


def test_vm_backend_has_init():
    """vm-workstation backend.py must define init(ctx)."""
    import ast
    path = os.path.join(os.path.dirname(__file__), "..", "extensions", "vm-workstation", "backend.py")
    with open(path, encoding="utf-8") as f:
        tree = ast.parse(f.read())
    func_names = [n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]
    assert "init" in func_names


def test_vm_backend_has_on_request():
    import ast
    path = os.path.join(os.path.dirname(__file__), "..", "extensions", "vm-workstation", "backend.py")
    with open(path, encoding="utf-8") as f:
        tree = ast.parse(f.read())
    func_names = [n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]
    assert "on_request" in func_names


def test_vm_backend_has_on_shutdown():
    import ast
    path = os.path.join(os.path.dirname(__file__), "..", "extensions", "vm-workstation", "backend.py")
    with open(path, encoding="utf-8") as f:
        tree = ast.parse(f.read())
    func_names = [n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]
    assert "on_shutdown" in func_names


def test_vm_index_js_exists():
    path = os.path.join(os.path.dirname(__file__), "..", "extensions", "vm-workstation", "index.js")
    assert os.path.exists(path)
