/**
 * P1 integration — source-checks for the three new modules + endpoint.
 */
const fs = require('fs');
const path = require('path');
const ROOT = path.resolve(__dirname, '..');
const BE = p => path.join(ROOT, p);

function read(rel) {
  const p = BE(rel);
  if (!fs.existsSync(p)) throw new Error('missing file: ' + rel);
  return fs.readFileSync(p, 'utf8');
}

let pass = 0, fail = 0;
function check(name, fn) {
  try { fn(); console.log('  ok - ' + name); pass++; }
  catch (e) { console.error('  FAIL - ' + name + ': ' + e.message); fail++; }
}

console.log('P1 integration (node source-checks):');

// 1. ui_contributes.py exists with UiContributes class
check('ui_contributes.py defines UiContributes', () => {
  const src = read('backend/ai_engine/ui_contributes.py');
  if (!/class\s+UiContributes/.test(src)) throw new Error('no UiContributes class');
  for (const m of ['commands', 'menus', 'views', 'configuration']) {
    if (!new RegExp('def\\s+' + m + '\\s*\\(').test(src)) throw new Error('missing method ' + m);
  }
});

// 2. extensions.py has collect_contributes
check('extensions.py defines collect_contributes', () => {
  const src = read('backend/ai_engine/extensions.py');
  if (!/def\s+collect_contributes/.test(src)) throw new Error('no collect_contributes');
});

// 3. main.py has GET /api/extensions/contributes route
check('main.py routes GET /api/extensions/contributes', () => {
  const src = read('backend/main.py');
  if (!/app\.get\(\s*["']\/api\/extensions\/contributes["']/.test(src)) throw new Error('no /api/extensions/contributes route');
});

// 4. sandbox.py exists with SandboxedModule + SAFE_ALLOWLIST
check('sandbox.py defines SandboxedModule + SAFE_ALLOWLIST', () => {
  const src = read('backend/ai_engine/sandbox.py');
  if (!/class\s+SandboxedModule/.test(src)) throw new Error('no SandboxedModule');
  if (!/SAFE_ALLOWLIST/.test(src)) throw new Error('no SAFE_ALLOWLIST');
});

// 5. extensions.py wires sandbox into _import_backend
check('extensions.py wires sandbox_enabled', () => {
  const src = read('backend/ai_engine/extensions.py');
  if (!/sandbox_enabled/.test(src)) throw new Error('sandbox_enabled not referenced');
});

// 6. manifest_v2.py has activation + contributes
check('manifest_v2.py has activation + contributes fields', () => {
  const src = read('backend/ai_engine/manifest_v2.py');
  if (!/DEFAULT_ACTIVATION/.test(src)) throw new Error('no DEFAULT_ACTIVATION');
  if (!/["']activation["']/.test(src)) throw new Error('no activation field');
  if (!/["']contributes["']/.test(src)) throw new Error('no contributes field');
});

console.log('\nP1 integration: ' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
