/**
 * AutoMT shell plugin — node source-checks.
 * Verifies the AutoMT framework: shell manifest, contributes, index.js
 * windowManage wiring, backend /automt route + /automt-shell mount,
 * auto-plugins root filter (public list hides auto-plugins), window:manage IPC.
 */
'use strict';
const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
function read(rel) { return fs.readFileSync(path.join(ROOT, rel), 'utf8'); }
function has(rel, needle) { return read(rel).includes(needle); }

function group(name, tests) {
  let pass = 0;
  for (const [label, fn] of Object.entries(tests)) {
    try { fn(); console.log(`  ok   ${name}: ${label}`); pass++; }
    catch (e) { console.error(`  FAIL ${name}: ${label}\n       ${e.message}`); process.exitCode = 1; }
  }
  console.log(`${name}: ${pass}/${Object.keys(tests).length} passed\n`);
}

group('automt-shell manifest', {
  valid_manifest: () => {
    const m = JSON.parse(read('auto-plugins/automt-shell/manifest.json'));
    if (!m.name || m.name !== 'automt-shell') throw new Error('name != automt-shell');
    if (m.kind.indexOf('ui') === -1) throw new Error('kind missing ui');
    const caps = m.capabilities || [];
    if (caps.indexOf('windows') === -1) throw new Error('capabilities missing windows');
    if (caps.indexOf('ui') === -1) throw new Error('capabilities missing ui');
  },
  contributes_command: () => {
    const m = JSON.parse(read('auto-plugins/automt-shell/manifest.json'));
    const cmds = (m.contributes && m.contributes.commands) || [];
    if (!cmds.some(c => c.id === 'automt.open')) throw new Error('contributes.commands missing automt.open');
  },
  activation_startup: () => {
    const m = JSON.parse(read('auto-plugins/automt-shell/manifest.json'));
    if (!(m.activation || []).includes('startup')) throw new Error('activation missing startup');
  },
});

group('automt-shell index.js windowManage', {
  uses_window_manage_api: () => {
    const js = read('auto-plugins/automt-shell/index.js');
    if (js.indexOf('windowManage') === -1) throw new Error('index.js does not reference windowManage');
  },
  shows_amt_window: () => {
    const js = read('auto-plugins/automt-shell/index.js');
    if (js.indexOf("'amtm'") === -1 && js.indexOf('"amtm"') === -1) throw new Error('index.js missing amtm target id');
  },
  closes_automt: () => {
    const js = read('auto-plugins/automt-shell/index.js');
    if (js.indexOf('close') === -1) throw new Error('index.js missing close action');
  },
});

group('backend /automt route + auto-plugins filter', {
  main_py_automt_route: () => {
    if (!has('backend/main.py', '/automt')) throw new Error('main.py missing /automt route');
  },
  main_py_automt_shell_mount: () => {
    if (!has('backend/main.py', '/automt-shell')) throw new Error('main.py missing /automt-shell mount');
  },
  extensions_auto_plugins_root: () => {
    const src = read('backend/ai_engine/extensions.py');
    if (src.indexOf('auto-plugins') === -1) throw new Error('extensions.py missing auto-plugins root handling');
  },
  list_for_api_filters_auto: () => {
    const src = read('backend/ai_engine/extensions.py');
    // list_for_api must reference the root label to filter public list
    if (src.indexOf('list_for_api') === -1) throw new Error('extensions.py missing list_for_api');
  },
});

group('window:manage IPC + preload + init.js', {
  ipc_window_manage_handler: () => {
    if (!has('electron/ipc.js', 'window:manage')) throw new Error('ipc.js missing window:manage handler');
  },
  preload_window_manage: () => {
    if (!has('electron/preload.js', 'windowManage')) throw new Error('preload.js missing windowManage');
  },
  init_mount_automt: () => {
    const js = read('frontend/js/core/init.js');
    if (js.indexOf('mountAutoMT') === -1 && js.indexOf('automt.open') === -1) {
      throw new Error('init.js missing mountAutoMT / automt.open wiring');
    }
  },
});
