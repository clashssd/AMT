"""Tests for ui_contributes.py — WS3 declarative UI."""
import json
import os
import pytest
from ai_engine import ui_contributes as uc
from ai_engine.ui_contributes import UiContributes, parse_contributes


def test_commands_parsing():
    manifest = {
        "contributes": {
            "commands": [
                {"id": "amtvm.provision", "title": "VM Provision", "category": "VM"},
                {"id": "amtvm.screenshot", "title": "Screenshot"},
            ]
        }
    }
    uic = UiContributes(manifest)
    cmds = uic.commands()
    assert len(cmds) == 2
    assert cmds[0]["id"] == "amtvm.provision"
    assert cmds[0]["title"] == "VM Provision"
    assert cmds[0]["category"] == "VM"
    # Normalized: missing category → empty string
    assert cmds[1]["category"] == ""


def test_menus_parsing():
    manifest = {
        "contributes": {
            "menus": [
                {"id": "chat.attachments", "command": "amtvm.provision"},
            ]
        }
    }
    uic = UiContributes(manifest)
    menus = uic.menus()
    assert len(menus) == 1
    assert menus[0]["id"] == "chat.attachments"
    assert menus[0]["command"] == "amtvm.provision"


def test_views_parsing():
    manifest = {
        "contributes": {
            "views": [
                {"id": "vm-list", "type": "list", "title": "VM Pool"},
            ]
        }
    }
    uic = UiContributes(manifest)
    views = uic.views()
    assert len(views) == 1
    assert views[0]["id"] == "vm-list"
    assert views[0]["type"] == "list"
    assert views[0]["title"] == "VM Pool"


def test_configuration_parsing():
    manifest = {
        "contributes": {
            "configuration": [
                {"key": "vm.defaultCpu", "type": "number", "default": 2, "description": "Default CPU cores"},
                {"key": "vm.imagePath", "type": "string", "default": "", "description": "ISO path"},
            ]
        }
    }
    uic = UiContributes(manifest)
    cfgs = uic.configuration()
    assert len(cfgs) == 2
    assert cfgs[0]["key"] == "vm.defaultCpu"
    assert cfgs[0]["type"] == "number"
    assert cfgs[0]["default"] == 2
    assert cfgs[1]["key"] == "vm.imagePath"


def test_all_returns_dict_with_four_keys():
    manifest = {
        "contributes": {
            "commands": [{"id": "a", "title": "A"}],
            "menus": [{"id": "m", "command": "a"}],
            "views": [{"id": "v", "type": "list", "title": "V"}],
            "configuration": [{"key": "k", "type": "string", "default": ""}],
        }
    }
    uic = UiContributes(manifest)
    all_data = uic.all()
    assert set(all_data.keys()) == {"commands", "menus", "views", "configuration"}
    assert len(all_data["commands"]) == 1
    assert len(all_data["menus"]) == 1
    assert len(all_data["views"]) == 1
    assert len(all_data["configuration"]) == 1


def test_empty_manifest_all_empty():
    uic = UiContributes({})
    assert uic.all() == {"commands": [], "menus": [], "views": [], "configuration": []}


def test_parse_contributes_helper():
    manifest = {"contributes": {"commands": [{"id": "x"}]}}
    parsed = parse_contributes(manifest)
    assert isinstance(parsed, UiContributes)
    assert parsed.commands() == [{"id": "x", "title": "", "category": ""}]
    assert parsed.menus() == []
    assert parsed.views() == []
    assert parsed.configuration() == []


def test_collect_contributes_with_plugins(tmp_path, monkeypatch):
    """Integration: create two activated plugins with contributes, verify collect_contributes."""
    import sys
    ext_root = tmp_path / "extensions"
    ext_root.mkdir()

    # Plugin 1: startup-activated with contributes
    p1 = ext_root / "plugin-a"
    p1.mkdir()
    (p1 / "manifest.json").write_text(json.dumps({
        "name": "plugin-a", "version": "1.0",
        "kind": ["tool", "ui"],
        "capabilities": ["registry", "ui", "log"],
        "activation": ["startup"],
        "contributes": {
            "commands": [{"id": "pa.cmd1", "title": "Command 1"}],
            "views": [{"id": "pa.list", "type": "list", "title": "Plugin A List"}],
        },
    }), encoding="utf-8")
    (p1 / "backend.py").write_text(
        "def init(ctx):\n    ctx['pa_loaded'] = True\n",
        encoding="utf-8",
    )

    # Plugin 2: tool-activated (NOT startup) with contributes
    p2 = ext_root / "plugin-b"
    p2.mkdir()
    (p2 / "manifest.json").write_text(json.dumps({
        "name": "plugin-b", "version": "1.0",
        "kind": ["tool"],
        "capabilities": ["registry", "ui"],
        "activation": ["tool:pb.do_thing"],
        "provides": {"tools": ["pb.do_thing"]},
        "contributes": {
            "configuration": [{"key": "pb.maxSize", "type": "number", "default": 100}],
        },
    }), encoding="utf-8")
    (p2 / "backend.py").write_text(
        "def init(ctx):\n    ctx['registry'].register('pb.do_thing', 'does a thing', {}, lambda: 'ok')\n",
        encoding="utf-8",
    )

    monkeypatch.setenv("AMT_EXTENSIONS_DIR", str(ext_root))

    # Reset module state
    import ai_engine.extensions as ext
    ext._REGISTRY.clear()
    ext._LOADED = False

    reg = ext.load_extensions()
    # plugin-a activated (startup), plugin-b NOT activated (tool-activated)
    assert reg.get("plugin-a", {}).get("activated") is True
    assert reg.get("plugin-b", {}).get("activated") is False

    agg = ext.collect_contributes()
    # plugin-a contributes should be present (activated + ui cap)
    cmd_ids = [c["id"] for c in agg["commands"]]
    assert "pa.cmd1" in cmd_ids
    # Each entry tagged with plugin name
    pa_cmd = next(c for c in agg["commands"] if c["id"] == "pa.cmd1")
    assert pa_cmd.get("plugin") == "plugin-a"

    # plugin-b NOT activated → its contributes NOT in aggregate
    cfg_keys = [c["key"] for c in agg["configuration"]]
    assert "pb.maxSize" not in cfg_keys

    # Now activate plugin-b via tool event
    n = ext.activate_on_event("tool", {"tool": "pb.do_thing"})
    assert n == 1
    reg2 = ext.get_registry()
    assert reg2.get("plugin-b", {}).get("activated") is True

    agg2 = ext.collect_contributes()
    cfg_keys2 = [c["key"] for c in agg2["configuration"]]
    assert "pb.maxSize" in cfg_keys2
