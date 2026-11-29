"""Regression tests for /api/providers/diagnose endpoint."""
import json
import os
import sys
import pytest
from fastapi.testclient import TestClient

# Make backend importable (conftest does this, but be explicit)
BACKEND_DIR = os.path.join(os.path.dirname(__file__), "..", "backend")
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, os.path.abspath(BACKEND_DIR))

import main


def _clean_env(monkeypatch, tmp_path):
    """Isolate providers.json to a temp file."""
    providers_file = tmp_path / "providers.json"
    providers_file.write_text(json.dumps({
        "providers": [
            {
                "id": "p_agnes_test",
                "name": "Agnes Test",
                "base_url": "https://apihub.agnes-ai.com",
                "capabilities": {"image": True, "video": True, "audio": False},
                "dialect": {"v1_suffix": True, "extra_body_ref": True},
                "default_image_model": "agnes-image-2.1-flash",
                "default_video_model": "agnes-video-2.5",
                "default_audio_model": "",
            },
            {
                "id": "p_openai_test",
                "name": "OpenAI Test",
                "base_url": "https://api.openai.com",
                "capabilities": {"image": True, "audio": True},
                "dialect": {},
                "default_image_model": "dall-e-3",
                "default_video_model": "",
                "default_audio_model": "tts-1",
            },
        ],
        "activeId": "",
    }), encoding="utf-8")
    monkeypatch.setenv("AMT_PROVIDERS_FILE", str(providers_file))
    return providers_file


class TestProviderDiagnose:
    def test_match_template_by_host(self, monkeypatch, tmp_path):
        _clean_env(monkeypatch, tmp_path)
        tpl = main._match_provider_template("https://apihub.agnes-ai.com/v1")
        assert tpl["id"] == "p_agnes_test"
        assert tpl["default_image_model"] == "agnes-image-2.1-flash"

    def test_match_template_no_match(self, monkeypatch, tmp_path):
        _clean_env(monkeypatch, tmp_path)
        tpl = main._match_provider_template("https://unknown-provider.example.com")
        assert tpl == {}

    def test_match_template_without_v1(self, monkeypatch, tmp_path):
        _clean_env(monkeypatch, tmp_path)
        tpl = main._match_provider_template("https://api.openai.com")
        assert tpl["id"] == "p_openai_test"

    def test_match_template_with_v1_suffix(self, monkeypatch, tmp_path):
        _clean_env(monkeypatch, tmp_path)
        tpl = main._match_provider_template("https://api.openai.com/v1")
        assert tpl["id"] == "p_openai_test"

    def test_empty_base_url(self, tmp_backend, monkeypatch):
        """API: empty base_url returns failed connection."""
        main.PROVIDERS_FILE = str(tmp_backend["tmp"] / "providers.json")
        with open(main.PROVIDERS_FILE, "w") as f:
            json.dump({"providers": [], "activeId": ""}, f)
        client = TestClient(main.app)
        r = client.post("/api/providers/diagnose", json={"base_url": "", "api_key": "sk-test"})
        assert r.status_code == 200
        data = r.json()
        assert data["ok"] is False
        assert "Base URL" in data.get("connection", {}).get("detail", "")

    def test_empty_api_key(self, tmp_backend, monkeypatch):
        """API: empty api_key returns failed connection."""
        main.PROVIDERS_FILE = str(tmp_backend["tmp"] / "providers.json")
        with open(main.PROVIDERS_FILE, "w") as f:
            json.dump({"providers": [], "activeId": ""}, f)
        client = TestClient(main.app)
        r = client.post("/api/providers/diagnose", json={"base_url": "https://api.example.com", "api_key": ""})
        assert r.status_code == 200
        data = r.json()
        assert data["ok"] is False
        assert "API Key" in data.get("connection", {}).get("detail", "")

    def test_diagnose_returns_endpoints(self, tmp_backend, monkeypatch):
        """API: diagnose returns structured endpoints list."""
        _providers = tmp_backend["tmp"] / "providers.json"
        _providers.write_text(json.dumps({
            "providers": [
                {
                    "id": "p_test",
                    "name": "Test Provider",
                    "base_url": "https://api.test.com",
                    "capabilities": {"image": True, "video": True, "audio": True},
                    "dialect": {"v1_suffix": True},
                    "default_image_model": "test-img",
                    "default_video_model": "test-vid",
                    "default_audio_model": "test-aud",
                }
            ],
            "activeId": "",
        }), encoding="utf-8")
        monkeypatch.setenv("AMT_PROVIDERS_FILE", str(_providers))
        main.PROVIDERS_FILE = str(_providers)

        client = TestClient(main.app)
        # This will try to connect to api.test.com (unreachable in test) — that's fine,
        # we just check the structure of the response.
        r = client.post("/api/providers/diagnose", json={"base_url": "https://api.test.com", "api_key": "sk-test"})
        assert r.status_code == 200
        data = r.json()
        # Even if connection fails, the structure should be present
        assert "connection" in data
        assert "endpoints" in data
        assert "recommended" in data
        assert "models" in data

    def test_no_double_v1_in_endpoints(self, tmp_backend, monkeypatch):
        """When base_url already has /v1 AND template v1_suffix, endpoints must NOT
        contain /v1/v1 (the double-suffix bug)."""
        _providers = tmp_backend["tmp"] / "providers.json"
        _providers.write_text(json.dumps({
            "providers": [
                {
                    "id": "p_v1",
                    "name": "V1 Provider",
                    "base_url": "https://gen.pollinations.ai",
                    "capabilities": {"image": True, "video": True, "audio": True},
                    "dialect": {"v1_suffix": True},
                }
            ],
            "activeId": "",
        }), encoding="utf-8")
        monkeypatch.setenv("AMT_PROVIDERS_FILE", str(_providers))
        main.PROVIDERS_FILE = str(_providers)

        client = TestClient(main.app)
        # base_url ALREADY has /v1 (user typed it that way)
        r = client.post("/api/providers/diagnose",
                        json={"base_url": "https://gen.pollinations.ai/v1", "api_key": "sk-test"})
        assert r.status_code == 200
        data = r.json()
        for ep in data.get("endpoints", []):
            assert "/v1/v1/" not in ep["url"], f"double /v1 in {ep['label']}: {ep['url']}"
        # The chat endpoint should be exactly .../v1/chat/completions (single /v1)
        chat_ep = next(e for e in data["endpoints"] if e["label"].startswith("Chat"))
        assert chat_ep["url"].endswith("/v1/chat/completions")
        assert "/v1/v1" not in chat_ep["url"]
