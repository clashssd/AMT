# P3–P4: Paid Plugins + 4-Repo Model

## Architecture

```
amt-core (public, MIT)
  ├── backend/ai_engine/         # capability-API + safety-пол
  ├── backend/main.py            # FastAPI + hooks
  ├── extensions/                # open plugins (example, vm-workstation, llm-local)
  ├── docs/PLUGINS.md            # this doc
  └── .github/workflows/         # CI (tests, security-audit)

amt-plugins-open (public, MIT)
  ├── extensions/
  │   ├── vm-workstation/        # (mirrored from core or symlinked)
  │   ├── llm-local/             # (mirrored from core)
  │   └── <future-open-plugin>/
  └── README.md                  # "clone + drop into amt-core/extensions/"

amt-plugins-pro (PRIVATE)
  ├── plugins/
  │   ├── <paid-plugin-A>/
  │   │   ├── manifest.json      # signed (ed25519)
  │   │   ├── backend.bin        # PyInstaller-compiled (no source)
  │   │   ├── index.js           # frontend (optional, no source secrets)
  │   │   └── LICENSE.proprietary
  │   └── <paid-plugin-B>/
  ├── amt-signing-keys/
  │   ├── public.pub             # ed25519 public key (embedded in amt-core)
  │   └── private.key            # NEVER in git (CI secret / HSM)
  └── README.md                  # NDA + proprietary notice

amt-registry (PRIVATE)
  ├── registry.json              # catalog: {name, version, license, price, url}
  ├── manifests/
  │   ├── <plugin-a>-v1.0.0.json # signed manifests (ed25519)
  │   └── <plugin-b>-v2.1.0.json
  ├── licenses/
  │   └── <plugin-a>.license     # license key validation
  └── README.md
```

## One-way dependency

```
amt-plugins-pro ──(manifest.requires.engine)──> amt-core
amt-registry ──(signed manifests)──> amt-plugins-pro
amt-core ──(public key)──> verify amt-plugins-pro + amt-registry
```

Core NEVER knows about paid plugins. They are "just another extension" in `extensions/`.
No `if user.is_paid` in core. Monetization logic = plugin + registry.

## Plugin install flow (amt-core)

1. Read `amt-registry` (open = public URL; pro = private URL + token)
2. Download artifact (open = source + binary; pro = signed binary only)
3. Verify ed25519 manifest signature (public key in core = open)
4. Check `requires.engine` compatibility (semver)
5. Grant scoped permissions (per safety-пол: `network=nat`, `mount=ro`, `caps`)
6. Register in capability-API (`init(ctx)` with 9 hands)

## CI/CD isolation

- Pro pipeline has NO access to open repo (and vice versa) except signing
- Open CI: `pytest tests/ && node tests/run_js_tests.js` (hermetic)
- Pro CI: build + sign + upload to registry (private)
- Signing key: CI secret (env `AMT_SIGNING_PRIVATE_KEY`) or HSM

## License firewall

- `amt-core` = MIT
- `amt-plugins-open` = MIT
- `amt-plugins-pro` = proprietary + NDA
- No `.py` source of paid plugin in open repo
- Paid plugin = compiled binary only (PyInstaller onefile / native / Wasm)

## What this spec does NOT create (requires GitHub private repos)

- Actual `amt-plugins-pro` repo
- Actual `amt-registry` repo
- Signing key generation + distribution
- License key validation service
- Monetization / billing integration

These require:
1. Creating GitHub private repos (user account action)
2. Generating ed25519 keypair (`openssl genpkey -algorithm ed25519`)
3. CI secret configuration
4. A registry API service (FastAPI, separate deployment)

Until those exist, P3–P4 is **spec-only** — the architecture, install flow, and
security model are defined but the private infrastructure is not yet built.
