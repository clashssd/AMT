"""Tests for llm-local эталон plugin — F1/F4/F6 + media tools."""
import json
import os
import ast
import pytest


def _load_manifest():
    path = os.path.join(os.path.dirname(__file__), "..", "extensions", "llm-local", "manifest.json")
    with open(path) as f:
        return json.load(f)


def test_llm_local_manifest_valid():
    from ai_engine.manifest_v2 import is_valid_manifest
    m = _load_manifest()
    assert is_valid_manifest(m)


def test_llm_local_capabilities():
    m = _load_manifest()
    caps = m["capabilities"]
    assert "registry" in caps
    assert "providers" in caps
    assert "ui" in caps
    assert "config" in caps
    assert "log" in caps


def test_llm_local_provides_tools():
    m = _load_manifest()
    tools = m["provides"]["tools"]
    assert "generate_image_local" in tools
    assert "generate_video_local" in tools


def test_llm_local_provides_provider():
    m = _load_manifest()
    providers = m["provides"]["providers"]
    assert "media.local" in providers


def test_llm_local_permissions():
    m = _load_manifest()
    perm = m["permissions"]
    assert "llama-server" in perm["process"]["spawn"]
    assert "ollama" in perm["process"]["spawn"]
    assert perm["network"] == "none"
    assert perm["mount"] == "ro"


def test_llm_local_backend_has_init():
    path = os.path.join(os.path.dirname(__file__), "..", "extensions", "llm-local", "backend.py")
    with open(path, encoding="utf-8") as f:
        tree = ast.parse(f.read())
    func_names = [n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]
    assert "init" in func_names


def test_llm_local_backend_has_on_request():
    path = os.path.join(os.path.dirname(__file__), "..", "extensions", "llm-local", "backend.py")
    with open(path, encoding="utf-8") as f:
        tree = ast.parse(f.read())
    func_names = [n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]
    assert "on_request" in func_names


def test_llm_local_index_js_exists():
    path = os.path.join(os.path.dirname(__file__), "..", "extensions", "llm-local", "index.js")
    assert os.path.exists(path)
