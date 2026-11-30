"""Tests for provider_registry.py — F3."""
from ai_engine.provider_registry import ProviderRegistry


def test_register_and_resolve():
    pr = ProviderRegistry()
    pr.register("virt", "qemu", {"name": "qemu"}, detect_fn=lambda: True)
    result = pr.resolve("virt")
    assert result is not None
    assert result["name"] == "qemu"


def test_resolve_fallback_none():
    pr = ProviderRegistry()
    pr.register("virt", "qemu", {"name": "qemu"}, detect_fn=lambda: False)
    result = pr.resolve("virt")
    assert result is None


def test_resolve_fallback_default():
    pr = ProviderRegistry()
    fallback = {"name": "default"}
    result = pr.resolve("virt", fallback=fallback)
    assert result is fallback


def test_list_providers():
    pr = ProviderRegistry()
    pr.register("media", "openai", {"name": "openai"}, detect_fn=lambda: True)
    pr.register("media", "local", {"name": "local"}, detect_fn=lambda: True)
    providers = pr.list_providers("media")
    assert len(providers) == 2
    names = {p["name"] for p in providers}
    assert "openai" in names
    assert "local" in names


def test_all_namespaces():
    pr = ProviderRegistry()
    pr.register("virt", "qemu", {"name": "qemu"})
    pr.register("media", "openai", {"name": "openai"})
    namespaces = pr.all_namespaces()
    assert "virt" in namespaces
    assert "media" in namespaces


def test_idempotent_register():
    pr = ProviderRegistry()
    pr.register("virt", "qemu", {"name": "qemu-v1"})
    pr.register("virt", "qemu", {"name": "qemu-v2"})
    result = pr.resolve("virt")
    assert result["name"] == "qemu-v2"


def test_unregister():
    pr = ProviderRegistry()
    pr.register("virt", "qemu", {"name": "qemu"})
    pr.unregister("virt", "qemu")
    result = pr.resolve("virt")
    assert result is None


def test_unregister_namespace():
    pr = ProviderRegistry()
    pr.register("virt", "qemu", {"name": "qemu"})
    pr.register("virt", "kvm", {"name": "kvm"})
    pr.unregister_namespace("virt")
    assert pr.list_providers("virt") == []
