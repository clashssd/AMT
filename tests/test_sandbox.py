"""Tests for the P1 WS2 plugin sandbox (restricted __import__)."""
from ai_engine import sandbox


def test_sandbox_enabled_detection():
    assert sandbox.sandbox_enabled({"permissions": {"sandbox": {"imports": ["os"]}}}) is True
    assert sandbox.sandbox_enabled({"permissions": {}}) is False
    assert sandbox.sandbox_enabled({}) is False


def test_allowed_imports_from_manifest():
    m = {"permissions": {"sandbox": {"imports": ["os", "subprocess"]}}}
    assert sandbox.allowed_imports_from_manifest(m) == ["os", "subprocess"]
    assert sandbox.allowed_imports_from_manifest({}) == []


def test_default_allowlist_has_safe_modules():
    sm = sandbox.SandboxedModule()
    assert "json" in sm.allowed
    assert "logging" in sm.allowed
    assert "os" not in sm.allowed  # dangerous, not in default allow-list


def test_blocked_import_raises():
    sm = sandbox.SandboxedModule()
    imp = sm.make_import()
    import pytest
    with pytest.raises(sandbox.SandboxImportError):
        imp("os")
    with pytest.raises(sandbox.SandboxImportError):
        imp("subprocess")
    with pytest.raises(sandbox.SandboxImportError):
        imp("socket")


def test_allowed_import_works():
    sm = sandbox.SandboxedModule(allowed_imports=["os"])
    imp = sm.make_import()
    # 'os' is now permitted; json is always permitted
    assert imp("json") is not None
    assert imp("os") is not None


def test_dotted_name_checks_top_level():
    sm = sandbox.SandboxedModule()
    imp = sm.make_import()
    import pytest
    with pytest.raises(sandbox.SandboxImportError):
        imp("os.path")  # top-level 'os' not allowed
    # 'json.x' would be blocked because 'json' allowed -> actually json allowed
    assert imp("json") is not None


def test_run_module_restricts_top_level_imports(tmp_path):
    # A plugin backend that does `import os` at top level — should fail exec
    # when sandbox is active with no 'os' grant.
    p = tmp_path / "backend.py"
    p.write_text("import os\nVALUE = 1\n", encoding="utf-8")
    import importlib.util
    spec = importlib.util.spec_from_file_location("t_backend", str(p))
    module = importlib.util.module_from_spec(spec)
    sb = sandbox.SandboxedModule()
    import pytest
    with pytest.raises(sandbox.SandboxImportError):
        sb.run_module(module)


def test_make_sandboxed_globals():
    g = sandbox.make_sandboxed_globals()
    assert "__import__" in g
    assert g["__name__"] == "__sandbox__"
    import pytest
    with pytest.raises(sandbox.SandboxImportError):
        g["__import__"]("subprocess")
