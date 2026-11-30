# AMT Chat — Plugin Platform (P0)

## Architecture

AMT-ядро = ПЛАТФОРМА. Плагин = тонкая композиция capability-рук.

```
┌─────────────────────────────────────────────────────────┐
│  Ядро (amt-core, MIT, public)                          │
│                                                         │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐    │
│  │ ToolRegistry│  │ProviderReg. │  │ EventBus    │    │
│  │  (Ф1 hand)  │  │  (Ф3)       │  │  (Ф4)       │    │
│  └─────────────┘  └─────────────┘  └─────────────┘    │
│                                                         │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────���───┐    │
│  │ProcessMgr   │  │PluginConfig │  │ManifestV2   │    │
│  │  (Ф2)       │  │  (Ф9)      │  │  (Ф5+Ф8)   │    │
│  └─────────────┘  └─────────────┘  └─────────────┘    │
│                                                         │
│  extensions.py — load_extensions(), 9 hands ctx,        │
│  scoped grants, hook calling (init/on_request/          │
│  on_session/on_shutdown)                                 │
└─────────────────────────────────────────────────────────┘
                          │
                          │ manifest v2 (F5)
                          │ ed25519 sig (F8)
                          │
              ┌───────────┴───────────┐
              │                       │
    ┌─────────▼─────────┐   ┌────────▼──────────┐
    │ extensions/       │   │ extensions/       │
    │ vm-workstation    │   │ llm-local         │
    │ (эталон P1)      │   │ (эталон P2)       │
    │                   │   │                   │
    │ kind: tool,proc,  │   │ kind: tool,media, │
    │  ui,data,event    │   │  provider,ui,data  │
    │ caps: registry,   │   │ caps: registry,    │
    │  process,log,     │   │  providers,ui,    │
    │  config,events    │   │  config,log        │
    └───────────────────┘   └───────────────────┘
```

## The 9 Hands (Capability API)

| Hand | Type | Plugin calls, does NOT own |
|------|------|----------------------------|
| `registry` | `ToolRegistry` | Register/unregister `X_*` tools |
| `process` | `ProcessManager` | Spawn/kill declared binaries with caps |
| `log` | `logging.Logger` | Structured trace_id logging |
| `config` | `PluginConfig` | Per-plugin JSON + Fernet secrets |
| `agents` | `AgentSkillManager` | Roles/skills management |
| `providers` | `ProviderRegistry` | Swappable backends by namespace |
| `ui` | `dict` | Frontend page/widget registration |
| `events` | `EventBus` | Hook bus (on_request/on_session/on_shutdown) |
| `tools` | `ToolRegistry` | Legacy hand (same as registry) |

**Scoped grant:** Plugin gets ONLY hands declared in `manifest.json` → `capabilities`.
No `process` capability → no `process` hand. No `secrets` capability → no `get_secret`.

## Manifest v2 (F5)

```json
{
  "name": "vm-workstation",
  "version": "0.1.0",
  "kind": ["tool", "process", "ui", "data", "event"],
  "capabilities": ["registry", "process", "log", "config", "events"],
  "provides": {
    "tools": ["vm_provision", "vm_start", ...],
    "providers": ["virt.qemu"],
    "ui": ["page:vm-workstation", "widget:vm-pool"]
  },
  "permissions": {
    "process": {
      "spawn": ["qemu-system-x86_64"],
      "atexit": true,
      "caps": {"cpu": 2, "ram_gb": 2, "disk_gb": 8, "pool": 1}
    },
    "network": "nat",
    "mount": "none"
  },
  "requires": {"engine": ">=1.2.0"},
  "entry": "backend.py",
  "frontend": "index.js",
  "license": "MIT",
  "publisher": "org",
  "signatures": ["ed25519:base64sig..."]
}
```

## Safety Floor (F6)

- `network`: `nat` | `none` (bridge = explicit flag + auto-approve + log)
- `mount`: `none` | `ro` (rw = explicit + confirmation)
- `caps`: `cpu / ram_gb / disk_gb / pool` (hard limits)
- `process`: only DECLARED binaries
- `atexit`: reaping all plugin processes
- `tool`: handler in try/except → JSON error to model (never crashes)

## Fault Isolation (F7)

- `init(ctx)` error → plugin skipped (logged, others continue)
- `tool` handler exception → JSON error to model
- `process` crash → ProcessManager reap + `on_exit` callback
- `ui` canvas isolated (does not crash app)

## Signing (F8)

- `signatures` in manifest: ed25519 signature
- Public key in `ai_engine/signing_pubkey.pub` (open source)
- Private key in `amt-signing-keys` (private repo)
- Engine verifies on install; rejects if signature invalid

## Secure Data-Channel (F9)

Two types, two paths:

| Type | Storage | Access |
|------|---------|--------|
| Secrets (keys, tokens) | Fernet-encrypted, 0600, `plugin_secrets.json` | `ctx.config.get_secret(name)` — scoped to plugin |
| Non-secrets (URLs, config) | Plain JSON, `extensions_state.json` | `ctx.config.get(key)` / `set(key, value)` |

Never in: `extensions_state.json`, `manifest.json`, `settings.json`, logs.

## Etalons (P1, P2)

### vm-workstation (P1)
- QEMU/Kali VM: `vm_provision`, `vm_start/stop/destroy`, `vm_exec` (QGA),
  `vm_read_file/write_file`, `vm_screenshot`, `vm_snapshot/restore`, `vm_list/status`
- noVNC canvas (display flag), ISO downloader, pool/snapshot panel
- `permissions.process.spawn = [qemu-system-x86_64]`, caps `{cpu:2, ram_gb:2, disk_gb:8, pool:1}`
- network=nat, mount=none

### llm-local (P2)
- Local LLM/media: `generate_image_local`, `generate_video_local`
- Provider `media.local`, UI for model selection
- `permissions.process.spawn = [llama-server, ollama]`, caps `{cpu:4, ram_gb:8, disk_gb:32, pool:1}`
- network=none, mount=ro

## Paid Plugins (P3–P4)

4-repo model:
- `amt-core` (public, MIT) — engine (capability-API + safety + manifest v2 + signing)
- `amt-plugins-open` (public, MIT) — free plugins
- `amt-plugins-pro` (PRIVATE) — paid plugins (binary only, no source)
- `amt-registry` (PRIVATE) — catalog + signed manifests + pricing

Paid plugin install flow:
1. Read `amt-registry` (open = public URL; pro = private + token)
2. Download artifact (open = source + artifact; pro = signed artifact only)
3. Verify ed25519 signature (public key in engine)
4. Check `requires.engine` compatibility
5. Grant scoped permissions (safety floor)
6. Register in capability-API
