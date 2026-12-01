# backend/ai_engine/ui_contributes.py
"""Declarative UI contribution points for plugins (P1 WS3).

A plugin's manifest.json may declare a `contributes` block:
  {
    "commands":    [{"id": "...", "title": "...", "category": "..."}],
    "menus":       [{"id": "chat.attachments", "command": "cmd.id"}],
    "views":       [{"id": "vm-list", "type": "list", "title": "VM Pool"}],
    "configuration":[{"key": "vm.defaultCpu", "type": "number", "default": 2,
                     "description": "..."}]
  }

The engine parses this declaratively (no plugin code runs) and exposes
structured lists so the frontend can build its command palette / menus /
views / settings BEFORE the plugin's own JS loads. index.js (if present)
still handles plugin-specific UI logic; the STRUCTURE comes from here.
"""
from __future__ import annotations
from typing import Any


class UiContributes:
    """Parse + expose the declarative `contributes` of one manifest."""

    def __init__(self, manifest: dict | None = None) -> None:
        m = (manifest or {}).get("contributes") or {}
        self._commands = list(m.get("commands", []))
        self._menus = list(m.get("menus", []))
        self._views = list(m.get("views", []))
        self._config = list(m.get("configuration", []))

    # ---- accessors (each returns a clean, JSON-serializable list) ----
    def commands(self) -> list[dict]:
        return [self._norm_command(c) for c in self._commands]

    def menus(self) -> list[dict]:
        return [
            {"id": (m or {}).get("id", ""), "command": (m or {}).get("command", "")}
            for m in self._menus
            if isinstance(m, dict)
        ]

    def views(self) -> list[dict]:
        return [
            {
                "id": (v or {}).get("id", ""),
                "type": (v or {}).get("type", "list"),
                "title": (v or {}).get("title", ""),
            }
            for v in self._views
            if isinstance(v, dict)
        ]

    def configuration(self) -> list[dict]:
        return [
            {
                "key": (c or {}).get("key", ""),
                "type": (c or {}).get("type", "string"),
                "default": c.get("default") if isinstance(c, dict) else None,
                "description": (c or {}).get("description", ""),
            }
            for c in self._config
            if isinstance(c, dict)
        ]

    @staticmethod
    def _norm_command(c: Any) -> dict:
        c = c if isinstance(c, dict) else {}
        return {
            "id": c.get("id", ""),
            "title": c.get("title", ""),
            "category": c.get("category", ""),
        }

    def all(self) -> dict:
        """Full structured blob for the aggregated /api/extensions/contributes endpoint."""
        return {
            "commands": self.commands(),
            "menus": self.menus(),
            "views": self.views(),
            "configuration": self.configuration(),
        }


def parse_contributes(manifest: dict) -> UiContributes:
    """Convenience: build a UiContributes from a manifest dict."""
    return UiContributes(manifest)
