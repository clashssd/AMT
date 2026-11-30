"""Tests for plugin_config.py — F9 secure data-channel."""
import os
import json
import tempfile
import pytest
from ai_engine.plugin_config import PluginConfig


def _make_config(tmpdir, plugin="myplugin", caps=None, grants=None):
    caps = caps or ["config", "secrets"]
    cfg = PluginConfig(plugin, capabilities=caps, state_path=os.path.join(tmpdir, "extensions_state.json"),
                       secrets_path=os.path.join(tmpdir, "plugin_secrets.json"))
    return cfg


def test_set_get_plain_json(tmp_path):
    cfg = _make_config(str(tmp_path))
    cfg.set("url", "https://example.com")
    cfg.set("model", "llama3")
    assert cfg.get("url") == "https://example.com"
    assert cfg.get("model") == "llama3"
    assert cfg.get("missing", "default") == "default"


def test_plain_json_persisted(tmp_path):
    cfg = _make_config(str(tmp_path))
    cfg.set("key", "value")
    # Re-create config from same state file
    cfg2 = _make_config(str(tmp_path))
    assert cfg2.get("key") == "value"


def test_set_get_secret(tmp_path):
    cfg = _make_config(str(tmp_path))
    cfg.set_secret("api_key", "sk-12345")
    assert cfg.get_secret("api_key") == "sk-12345"
    assert cfg.get_secret("nonexistent") is None


def test_secret_not_in_state_json(tmp_path):
    """F9: secrets must NOT be in extensions_state.json (plain JSON)."""
    cfg = _make_config(str(tmp_path))
    cfg.set("plain", "visible")
    cfg.set_secret("secret", "hidden_value")

    state_file = os.path.join(str(tmp_path), "extensions_state.json")
    with open(state_file) as f:
        state = json.load(f)

    # Plain config is in state
    assert "visible" in json.dumps(state)
    # Secret value must NOT be in state file
    assert "hidden_value" not in json.dumps(state)


def test_secret_in_secrets_file(tmp_path):
    cfg = _make_config(str(tmp_path))
    cfg.set_secret("key", "secret-value")

    secrets_file = os.path.join(str(tmp_path), "plugin_secrets.json")
    assert os.path.exists(secrets_file)
    with open(secrets_file) as f:
        data = json.load(f)
    # Value should be encrypted (Fernet), not plain
    assert data["myplugin"]["key"] != "secret-value"


def test_capability_gate_no_config(tmp_path):
    """Plugin without 'config' capability gets no config hands."""
    cfg = _make_config(str(tmp_path), caps=["secrets"])
    with pytest.raises(PermissionError):
        cfg.set("url", "test")


def test_capability_gate_no_secrets(tmp_path):
    """Plugin without 'secrets' capability gets no secret access."""
    cfg = _make_config(str(tmp_path), caps=["config"])
    with pytest.raises(PermissionError):
        cfg.set_secret("key", "value")


def test_list_secret_names(tmp_path):
    cfg = _make_config(str(tmp_path))
    cfg.set_secret("a", "1")
    cfg.set_secret("b", "2")
    names = cfg.list_secret_names()
    assert "a" in names
    assert "b" in names


def test_delete_secret(tmp_path):
    cfg = _make_config(str(tmp_path))
    cfg.set_secret("to_delete", "x")
    cfg.delete_secret("to_delete")
    assert cfg.get_secret("to_delete") is None


def test_delete_secret_not_found(tmp_path):
    cfg = _make_config(str(tmp_path))
    cfg.delete_secret("never_existed")  # Should not raise


def test_scoped_grants(tmp_path):
    """Plugin without 'secrets' cap cannot access secrets (capability gate)."""
    cfg = _make_config(str(tmp_path), caps=["config"])
    with pytest.raises(PermissionError):
        cfg.get_secret("any_key")
    with pytest.raises(PermissionError):
        cfg.set_secret("any_key", "v")
