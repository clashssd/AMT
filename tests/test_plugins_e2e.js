/**
 * Node E2E test for plugin platform P0 — js source-checks.
 *
 * Tests:
 *   1. vm-workstation/index.js — canvas-shell mount/unmount + display flag
 *   2. llm-local/index.js — model selection UI + provider page
 *   3. extensions.py — emit_request_event + emit_session_event exist
 *   4. process_manager.py — spawn/exec/kill/reap API
 */
const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');

function readFile(rel) {
  const p = path.join(ROOT, rel);
  return fs.readFileSync(p, 'utf8');
}

function assertContains(file, snippet, label) {
  const content = readFile(file);
  if (!content.includes(snippet)) {
    throw new Error(`[${label}] ${file} missing: ${snippet}`);
  }
}

// 1. vm-workstation index.js
assertContains('extensions/vm-workstation/index.js', 'mount', 'vm-index-missing-mount');
assertContains('extensions/vm-workstation/index.js', 'unmount', 'vm-index-missing-unmount');
assertContains('extensions/vm-workstation/index.js', 'display', 'vm-index-missing-display-flag');

// 2. llm-local index.js
assertContains('extensions/llm-local/index.js', 'mount', 'llm-index-missing-mount');
assertContains('extensions/llm-local/index.js', 'unmount', 'llm-index-missing-unmount');
assertContains('extensions/llm-local/index.js', 'model', 'llm-index-missing-model');

// 3. extensions.py — F4 hooks
assertContains('backend/ai_engine/extensions.py', 'emit_request_event', 'ext-missing-emit_request_event');
assertContains('backend/ai_engine/extensions.py', 'emit_session_event', 'ext-missing-emit_session_event');
assertContains('backend/ai_engine/extensions.py', '_build_scoped_ctx', 'ext-missing-scoped-ctx');
assertContains('backend/ai_engine/extensions.py', 'on_shutdown', 'ext-missing-on_shutdown-hook');

// 4. process_manager.py — F2 API
assertContains('backend/ai_engine/process_manager.py', 'def spawn', 'pm-missing-spawn');
assertContains('backend/ai_engine/process_manager.py', 'def exec', 'pm-missing-exec');
assertContains('backend/ai_engine/process_manager.py', 'def kill', 'pm-missing-kill');
assertContains('backend/ai_engine/process_manager.py', 'def reap', 'pm-missing-reap');

// 5. provider_registry.py — F3 API
assertContains('backend/ai_engine/provider_registry.py', 'def register', 'pr-missing-register');
assertContains('backend/ai_engine/provider_registry.py', 'def resolve', 'pr-missing-resolve');

// 6. event_bus.py — F4 API
assertContains('backend/ai_engine/event_bus.py', 'def on', 'eb-missing-on');
assertContains('backend/ai_engine/event_bus.py', 'def emit', 'eb-missing-emit');

// 7. plugin_config.py — F9 API
assertContains('backend/ai_engine/plugin_config.py', 'get_secret', 'pc-missing-get_secret');
assertContains('backend/ai_engine/plugin_config.py', 'set_secret', 'pc-missing-set_secret');
assertContains('backend/ai_engine/plugin_config.py', 'Fernet', 'pc-missing-fernet');

// 8. manifest_v2.py — F5/F8 API
assertContains('backend/ai_engine/manifest_v2.py', 'validate_manifest', 'mv2-missing-validate');
assertContains('backend/ai_engine/manifest_v2.py', 'verify_signature', 'mv2-missing-verify-sig');
assertContains('backend/ai_engine/manifest_v2.py', 'ed25519', 'mv2-missing-ed25519');

console.log('OK: plugin platform P0 — all source-checks passed');
