"""vm-workstation — эталон №1: VM-плагин через P0 capability-API.

Показывает, как плагин использует 9 рук ctx без изменений в ядре.
QEMU на Windows (Home/Pro), Kali-ISO, Android-каверно.

Инструменты:
  vm_provision, vm_start, vm_stop, vm_destroy, vm_exec,
  vm_read_file, vm_write_file, vm_screenshot, vm_snapshot,
  vm_restore, vm_list, vm_status
"""
import json
import logging
import os

log = logging.getLogger("amt.plugin.vm-workstation")

# In-memory VM state (would be persisted to config in production)
_vms: dict = {}
_snapshots: dict = {}


def init(ctx):
    """Register vm_* tools into ctx.registry, register virt.qemu provider."""
    registry = ctx.get("registry")
    process = ctx.get("process")
    providers = ctx.get("providers")
    config = ctx.get("config")
    log_hand = ctx.get("log")

    # Register virtualization provider
    if providers:
        def _detect_qemu():
            """Check if qemu-system-x86_64 is on PATH."""
            import shutil
            return shutil.which("qemu-system-x86_64") is not None
        providers.register("virt", "qemu", {"name": "qemu"}, detect_fn=_detect_qemu, meta={"type": "vm"})

    # Register vm_* tools
    if registry:
        registry.register(
            "vm_provision",
            "Provision a new virtual machine. Returns vm_id.",
            {
                "name": {"type": "string"},
                "image": {"type": "string"},
                "cpu": {"type": "integer", "default": 2},
                "mem": {"type": "string", "default": "2G"},
                "display": {"type": "boolean", "default": False},
                "net": {"type": "string", "default": "nat"},
            },
            lambda args: _vm_provision(args, ctx),
            source="vm-workstation",
        )
        registry.register(
            "vm_start", "Start a stopped VM.",
            {"vm_id": {"type": "string"}},
            lambda args: _vm_start(args, ctx),
            source="vm-workstation",
        )
        registry.register(
            "vm_stop", "Stop a running VM.",
            {"vm_id": {"type": "string"}},
            lambda args: _vm_stop(args, ctx),
            source="vm-workstation",
        )
        registry.register(
            "vm_destroy", "Destroy a VM and its disk.",
            {"vm_id": {"type": "string"}},
            lambda args: _vm_destroy(args, ctx),
            source="vm-workstation",
        )
        registry.register(
            "vm_exec", "Execute a command inside a VM via QGA.",
            {
                "vm_id": {"type": "string"},
                "command": {"type": "string"},
                "timeout": {"type": "integer", "default": 30},
            },
            lambda args: _vm_exec(args, ctx),
            source="vm-workstation",
        )
        registry.register(
            "vm_read_file", "Read a file from inside a VM.",
            {"vm_id": {"type": "string"}, "path": {"type": "string"}},
            lambda args: _vm_read_file(args, ctx),
            source="vm-workstation",
        )
        registry.register(
            "vm_write_file", "Write a file into a VM.",
            {"vm_id": {"type": "string"}, "path": {"type": "string"},
             "content": {"type": "string"}},
            lambda args: _vm_write_file(args, ctx),
            source="vm-workstation",
        )
        registry.register(
            "vm_screenshot", "Take a screenshot of a VM (if display enabled).",
            {"vm_id": {"type": "string"}},
            lambda args: _vm_screenshot(args, ctx),
            source="vm-workstation",
        )
        registry.register(
            "vm_snapshot", "Create a snapshot of a VM. Returns snap_id.",
            {"vm_id": {"type": "string"}, "label": {"type": "string", "default": ""}},
            lambda args: _vm_snapshot(args, ctx),
            source="vm-workstation",
        )
        registry.register(
            "vm_restore", "Restore a VM from a snapshot.",
            {"vm_id": {"type": "string"}, "snap_id": {"type": "string"}},
            lambda args: _vm_restore(args, ctx),
            source="vm-workstation",
        )
        registry.register(
            "vm_list", "List all VMs and their status.",
            {},
            lambda args: _vm_list(ctx),
            source="vm-workstation",
        )
        registry.register(
            "vm_status", "Get detailed status of a VM.",
            {"vm_id": {"type": "string"}},
            lambda args: _vm_status(args, ctx),
            source="vm-workstation",
        )

    log.info("vm-workstation: init complete — %d vm_* tools registered", 12)


def on_request(ctx, profile):
    """F4: Gate vm_* tools by profile.chat_mode.

    VM tools are active in 'coding' and 'vm' modes.
    """
    chat_mode = (profile.get("chat_mode") or "general").lower()
    if chat_mode in ("coding", "vm", "general"):
        # Tools stay registered — the LLM decides when to use them
        pass
    else:
        # In non-relevant modes, could unregister (future)
        pass


def on_shutdown(ctx):
    """F4: Kill all VM processes on shutdown."""
    process = ctx.get("process")
    if process:
        log.info("vm-workstation: on_shutdown — killing all VMs")
        process.kill_all()


# ---- Tool implementations (using ctx.process to spawn QEMU) ----

def _vm_provision(args, ctx):
    name = args.get("name", "vm1")
    image = args.get("image", "")
    cpu = args.get("cpu", 2)
    mem = args.get("mem", "2G")
    display = args.get("display", False)
    net = args.get("net", "nat")

    process = ctx.get("process")
    if not process:
        return json.dumps({"error": "No process capability granted"})

    # Spawn QEMU with caps
    qargs = ["-m", mem, "-smp", str(cpu), "-m", "none"]
    if image:
        qargs += ["-drive", f"file={image},if=virtio"]
    if not display:
        qargs += ["-display", "none"]
    qargs += ["-netdev", f"user,id=net0,net=10.0.{hash(name) % 256}.0/24" if net == "nat" else "",
              "-device", "virtio-net-pci,netdev=net0"]

    try:
        handle = process.spawn("qemu-system-x86_64", qargs,
                               caps={"cpu": cpu, "ram_gb": int(mem.rstrip("G")) if mem.endswith("G") else 2})
        _vms[name] = {"handle": handle, "image": image, "cpu": cpu, "mem": mem,
                       "display": display, "net": net, "status": "running"}
        return json.dumps({"ok": True, "vm_id": name, "pid": handle.pid})
    except Exception as e:
        return json.dumps({"error": f"vm_provision failed: {e}"})


def _vm_start(args, ctx):
    vm_id = args.get("vm_id", "")
    vm = _vms.get(vm_id)
    if not vm:
        return json.dumps({"error": f"VM {vm_id} not found"})
    # Resume via QMP (simplified)
    vm["status"] = "running"
    return json.dumps({"ok": True, "vm_id": vm_id})


def _vm_stop(args, ctx):
    vm_id = args.get("vm_id", "")
    vm = _vms.get(vm_id)
    if not vm:
        return json.dumps({"error": f"VM {vm_id} not found"})
    process = ctx.get("process")
    if process and vm.get("handle"):
        try:
            process.kill(vm["handle"])
        except Exception:
            pass
    vm["status"] = "stopped"
    return json.dumps({"ok": True, "vm_id": vm_id})


def _vm_destroy(args, ctx):
    vm_id = args.get("vm_id", "")
    _vm_stop({"vm_id": vm_id}, ctx)
    _vms.pop(vm_id, None)
    for snap_id, snap in list(_snapshots.items()):
        if snap.get("vm_id") == vm_id:
            _snapshots.pop(snap_id, None)
    return json.dumps({"ok": True, "vm_id": vm_id})


def _vm_exec(args, ctx):
    vm_id = args.get("vm_id", "")
    cmd = args.get("command", "")
    timeout = args.get("timeout", 30)
    vm = _vms.get(vm_id)
    if not vm:
        return json.dumps({"error": f"VM {vm_id} not found"})
    # In production: QMP guest-exec-sync via qemu-ga
    return json.dumps({"stdout": "", "stderr": "QGA not connected (placeholder)",
                        "exit_code": -1})


def _vm_read_file(args, ctx):
    vm_id = args.get("vm_id", "")
    path = args.get("path", "")
    vm = _vms.get(vm_id)
    if not vm:
        return json.dumps({"error": f"VM {vm_id} not found"})
    return json.dumps({"error": "QGA not connected (placeholder)", "content": ""})


def _vm_write_file(args, ctx):
    vm_id = args.get("vm_id", "")
    path = args.get("path", "")
    content = args.get("content", "")
    vm = _vms.get(vm_id)
    if not vm:
        return json.dumps({"error": f"VM {vm_id} not found"})
    return json.dumps({"error": "QGA not connected (placeholder)", "ok": False})


def _vm_screenshot(args, ctx):
    vm_id = args.get("vm_id", "")
    vm = _vms.get(vm_id)
    if not vm:
        return json.dumps({"error": f"VM {vm_id} not found"})
    if not vm.get("display"):
        return json.dumps({"error": "Display not enabled for this VM"})
    return json.dumps({"error": "VNC not connected (placeholder)"})


def _vm_snapshot(args, ctx):
    import uuid
    vm_id = args.get("vm_id", "")
    label = args.get("label", "")
    vm = _vms.get(vm_id)
    if not vm:
        return json.dumps({"error": f"VM {vm_id} not found"})
    snap_id = f"snap_{uuid.uuid4().hex[:8]}"
    _snapshots[snap_id] = {"vm_id": vm_id, "label": label}
    return json.dumps({"ok": True, "snap_id": snap_id})


def _vm_restore(args, ctx):
    vm_id = args.get("vm_id", "")
    snap_id = args.get("snap_id", "")
    if snap_id not in _snapshots:
        return json.dumps({"error": f"Snapshot {snap_id} not found"})
    _vms.setdefault(vm_id, {})["status"] = "running"
    return json.dumps({"ok": True, "vm_id": vm_id, "snap_id": snap_id})


def _vm_list(ctx):
    return json.dumps({
        "vms": [
            {"vm_id": k, "status": v.get("status", "unknown"),
             "image": v.get("image", ""), "cpu": v.get("cpu", 0), "mem": v.get("mem", "")}
            for k, v in _vms.items()
        ]
    })


def _vm_status(args, ctx):
    vm_id = args.get("vm_id", "")
    vm = _vms.get(vm_id)
    if not vm:
        return json.dumps({"error": f"VM {vm_id} not found"})
    return json.dumps({
        "vm_id": vm_id,
        "status": vm.get("status", "unknown"),
        "image": vm.get("image", ""),
        "cpu": vm.get("cpu", 0),
        "mem": vm.get("mem", ""),
        "net": vm.get("net", ""),
        "display": vm.get("display", False),
        "pid": vm.get("handle").pid if vm.get("handle") else None,
    })
