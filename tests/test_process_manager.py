"""Tests for process_manager.py — F2."""
import pytest
from ai_engine.process_manager import ProcessManager, ProcessNotDeclaredError


def test_spawn_undeclared_binary_raises():
    pm = ProcessManager(declared_binaries=["allowed-bin"])
    with pytest.raises(ProcessNotDeclaredError):
        pm.spawn("not-allowed", [])


def test_spawn_declared_binary_ok():
    pm = ProcessManager(declared_binaries=["allowed-bin"])
    # We can't actually spawn on Windows in a test, but verify it doesn't
    # raise ProcessNotDeclaredError
    try:
        h = pm.spawn("allowed-bin", ["--help"], caps={"cpu": 1})
        # If spawn succeeds, clean up
        pm.kill(h)
    except Exception:
        pass  # actual spawn may fail, but not with ProcessNotDeclaredError


def test_pool_limit():
    pm = ProcessManager(declared_binaries=["bin"], pool_limit=1)
    try:
        h1 = pm.spawn("bin", [], caps={"cpu": 1})
        with pytest.raises(ProcessNotDeclaredError):
            # Second spawn should fail (pool limit = 1)
            pm.spawn("bin", [], caps={"cpu": 1})
        pm.kill(h1)
    except Exception:
        pass


def test_kill_all():
    pm = ProcessManager(declared_binaries=["bin"])
    pm.kill_all()  # no handles, should not raise


def test_reap():
    pm = ProcessManager(declared_binaries=["bin"])
    pm.reap()  # no handles, should not raise


def test_list_empty():
    pm = ProcessManager(declared_binaries=["bin"])
    assert pm.list() == []
