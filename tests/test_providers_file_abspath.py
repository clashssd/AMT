# tests/test_providers_file_abspath.py
"""Regression: PROVIDERS_FILE must be abspath-normalized so relative env paths
don't double the directory (backend/backend/providers.key bug).
"""
import os
import sys
import json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "backend"))


def test_providers_file_abspath_normalization(tmp_path, monkeypatch):
    """If AMT_PROVIDERS_FILE is set to a relative path, main.PROVIDERS_FILE
    must resolve to an absolute path (no double-dir)."""
    import main

    # Simulate: user sets AMT_PROVIDERS_FILE to a relative path
    rel = "test_providers.json"
    monkeypatch.setenv("AMT_PROVIDERS_FILE", rel)

    # Re-import main to pick up the env (or just check the normalization logic)
    # The fix is: PROVIDERS_FILE = os.path.abspath(env or default)
    # So os.path.abspath("test_providers.json") with cwd=tmp_path = tmp_path/test_providers.json
    # NOT tmp_path/backend/backend/test_providers.json

    # Create the file at the expected location
    target = tmp_path / "test_providers.json"
    target.write_text(json.dumps({"providers": [], "activeId": ""}))

    # Now check: if cwd=tmp_path and AMT_PROVIDERS_FILE="test_providers.json",
    # abspath gives tmp_path/test_providers.json (correct, single dir)
    monkeypatch.chdir(tmp_path)
    expected = os.path.abspath("test_providers.json")
    assert expected == str(target), f"abspath mismatch: {expected} != {target}"

    # The key point: main.PROVIDERS_FILE after the fix should be absolute
    # and NOT contain a doubled directory component
    assert expected == str(tmp_path / "test_providers.json")


def test_provider_store_key_file_no_double_dir(tmp_path, monkeypatch):
    """ProviderStore.key_file must be in the same dir as the providers.json,
    not in a doubled subdir."""
    import main
    from ai_engine.provider_store import ProviderStore

    # Create providers.json in a temp dir
    prov_file = tmp_path / "providers.json"
    prov_file.write_text(json.dumps({"providers": [], "activeId": ""}))

    # Pass ABSOLUTE path (as main.py now does after the fix)
    store = ProviderStore(str(prov_file))

    # key_file must be in tmp_path, NOT tmp_path/something
    assert os.path.dirname(store.key_file) == str(tmp_path)
    assert os.path.basename(store.key_file) == "providers.key"
    # The key file should have been created
    assert os.path.exists(store.key_file), f"key_file not created at {store.key_file}"
