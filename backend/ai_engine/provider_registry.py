# backend/ai_engine/provider_registry.py
"""ProviderRegistry — swappable backends по образцу ToolRegistry.

P0 capability: плагин регистрирует провайдеров в произвольных namespace;
ядро выбирает через detect_fn. Ядро не знает про конкретные
namespace/proвайдеры — это механизм, не конкретика.
"""
from __future__ import annotations
import logging
from dataclasses import dataclass
from typing import Any, Callable, Optional

log = logging.getLogger(__name__)


class ProviderNotRegisteredError(Exception):
    pass


@dataclass
class ProviderDef:
    namespace: str
    name: str
    detect_fn: Optional[Callable[[], bool]]
    provider: Any  # the actual provider object/instance
    meta: dict = None

    def __post_init__(self):
        if self.meta is None:
            self.meta = {}


class ProviderRegistry:
    """Registry of swappable backends.

    namespace — any string chosen by the plugin ("virt", "llm", "media", etc.).
    register(namespace, name, detect_fn, provider, meta)
    resolve(namespace) -> provider (first whose detect_fn() is True, else fallback=None)
    list_providers(namespace) -> [ProviderDef]
    """

    def __init__(self) -> None:
        self._providers: dict[str, list[ProviderDef]] = {}

    def register(
        self,
        namespace: str,
        name: str,
        provider: Any,
        detect_fn: Optional[Callable[[], bool]] = None,
        meta: dict | None = None,
    ) -> None:
        """Register a provider. Idempotent: re-registering replaces the old entry."""
        if namespace not in self._providers:
            self._providers[namespace] = []
        # Replace existing entry with same name
        self._providers[namespace] = [
            p for p in self._providers[namespace] if p.name != name
        ]
        self._providers[namespace].append(
            ProviderDef(namespace=namespace, name=name, detect_fn=detect_fn, provider=provider, meta=meta or {})
        )
        log.info("provider_registry: registered %s.%s", namespace, name)

    def resolve(self, namespace: str, fallback: Any = None) -> Any:
        """Return the first provider in namespace whose detect_fn() returns True.

        If detect_fn is None, the provider is considered always-available.
        If no provider matches, return fallback (default None).
        """
        for p in self._providers.get(namespace, []):
            if p.detect_fn is None or p.detect_fn():
                return p.provider
        return fallback

    def list_providers(self, namespace: str) -> list[dict]:
        """Return provider dicts (name + meta) for a namespace.
        
        Returns list of {"name": ..., "meta": ...} dicts so callers
        can inspect provider identity without accessing ProviderDef internals.
        """
        return [
            {"name": p.name, "meta": p.meta or {}, "provider": p.provider}
            for p in self._providers.get(namespace, [])
        ]

    def all_namespaces(self) -> list[str]:
        return list(self._providers.keys())

    def unregister(self, namespace: str, name: str) -> bool:
        """Remove a provider by namespace+name. Returns True if found."""
        lst = self._providers.get(namespace, [])
        before = len(lst)
        self._providers[namespace] = [p for p in lst if p.name != name]
        return len(self._providers[namespace]) < before

    def unregister_namespace(self, namespace: str) -> int:
        """Remove all providers in a namespace. Returns count removed."""
        lst = self._providers.pop(namespace, [])
        return len(lst)
