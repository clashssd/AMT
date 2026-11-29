/**
 * tests/test_update.js — guard test for the (removed) auto-update system.
 *
 * AMT used to ship an electron-updater-based auto-update pipeline
 * (electron/update-manager.js, electron/update-ipc.js, frontend/js/core/update-ui.js).
 * That system was REMOVED from the app — the update flow now relies on the
 * GitHub Releases page + electron-builder's `latest.yml` for manual updates.
 *
 * This test documents the removal and guards against accidental
 * reintroduction:
 *   - the update-manager / update-ipc modules must NOT exist;
 *   - main.js must NOT require or register them;
 *   - the update-ui frontend must NOT exist;
 *   - the still-valid surrounding config (build.publish github target,
 *     changelog version, README release docs) is asserted to remain correct.
 *
 * Same style as test_secrets.js: plain Node, no Electron.
 */
'use strict';

const assert = require('assert');
const path = require('path');
const fs = require('fs');

const root = path.join(__dirname, '..');
const read = (rel) => fs.readFileSync(path.join(root, rel), 'utf8');
const has = (rel) => fs.existsSync(path.join(root, rel));

// --- 1. update-manager module is gone (removed feature) ---
assert.ok(!has('electron/update-manager.js'), 'electron/update-manager.js must NOT exist (auto-update system was removed)');
assert.ok(!has('electron/update-ipc.js'), 'electron/update-ipc.js must NOT exist (auto-update system was removed)');

// --- 2. main.js must not wire the removed update pipeline ---
const mainSrc = read('main.js');
assert.ok(!mainSrc.includes("require('./electron/update-ipc')"), 'main.js must NOT require the removed update-ipc module');
assert.ok(!mainSrc.includes("require('./electron/update-manager')"), 'main.js must NOT require the removed update-manager module');
assert.ok(!mainSrc.includes('registerUpdateIpc'), 'main.js must NOT call the removed registerUpdateIpc');

// --- 3. the update-ui frontend is gone ---
assert.ok(!has('frontend/js/core/update-ui.js'), 'frontend/js/core/update-ui.js must NOT exist (auto-update system was removed)');

// --- 4. preload.js must not expose the removed updates API ---
const preloadSrc = read('electron/preload.js');
assert.ok(!preloadSrc.includes("updates:"), 'preload.js must NOT expose the removed window.api.updates surface');

// --- 5. still-valid config around updates ---
// electron-builder publish target (used for `latest.yml`-based updates) is intact.
const pkg = JSON.parse(read('package.json'));
assert.ok(pkg.build && pkg.build.publish, 'package.json build must have publish config');
assert.strictEqual(pkg.build.publish.provider, 'github', 'publish provider must be github');
assert.strictEqual(pkg.build.publish.owner, 'clashssd', 'publish owner must be clashssd');
assert.strictEqual(pkg.build.publish.repo, 'AMT', 'publish repo must be AMT');
// electron-updater was the runtime dep for the removed system; it is no longer a required dep.
assert.ok(!pkg.dependencies || !pkg.dependencies['electron-updater'], 'package.json must NOT list electron-updater in dependencies (removed)');

// --- 6. changelog top-level version tracks the newest release ---
const changelog = JSON.parse(read('backend/changelog.json'));
assert.ok(changelog.version, 'changelog top-level version must be set');
assert.ok(Array.isArray(changelog.releases) && changelog.releases.length > 0, 'changelog.json must have at least one release entry');

// --- 7. README documents the release / update process ---
const readme = read('README.md');
assert.ok(readme.toLowerCase().includes('release') || readme.includes('v1.0.8') || readme.toLowerCase().includes('update'), 'README.md must document the release/update process');

console.log('PASS test_update: removed auto-update system is guarded; surrounding config intact');
