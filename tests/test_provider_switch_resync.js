// Regression: BUG 2 — vanishing model / 404 after provider switch.
// После переключения активного медиа-провайдера фронтенд обновляет поля
// медиа-моделей (imageModel/videoModel/audioModel) из response.mediaDefaults,
// чтобы дропдаун не показывал устаревшую модель.
// Тест source-check (plain Node), как test_multi_ref_i2i.js.
'use strict';
const fs = require('fs');
const path = require('path');
const assert = require('assert');

const BASE = path.join(__dirname, '..');
const pmJs = fs.readFileSync(path.join(BASE, 'frontend', 'js', 'providers-med', 'providers-med.js'), 'utf8');

let passed = 0;
function t(name, fn) { try { fn(); console.log('  ✓ ' + name); passed++; } catch (e) { console.error('  ✗ ' + name + '\n    ' + e.message); process.exitCode = 1; } }

// 1. Есть хелпер _syncMediaDefaultsFromResponse, который читает d.mediaDefaults
t('_syncMediaDefaultsFromResponse() синхронизирует mediaDefaults из ответа', () => {
  assert.ok(pmJs.includes('function _syncMediaDefaultsFromResponse(d)'),
    'должен быть хелпер _syncMediaDefaultsFromResponse');
  assert.ok(pmJs.includes('const md = (d && d.mediaDefaults) || {};'),
    'должен читать d.mediaDefaults из ответа');
  assert.ok(pmJs.includes("setField('imageModel', md.imageModel);"),
    'должен обновлять поле imageModel');
  assert.ok(pmJs.includes("setField('videoModel', md.videoModel);"),
    'должен обновлять поле videoModel');
  assert.ok(pmJs.includes("setField('audioModel', md.audioModel);"),
    'должен обновлять поле audioModel');
});

// 2. Кнопки activate/deactivate вызывают _syncMediaDefaultsFromResponse (ранее — только loadProvidersMedUI)
t('кнопки activate/deactivate после POST вызывают _syncMediaDefaultsFromResponse', () => {
  assert.ok(pmJs.includes('.then(d => { _syncMediaDefaultsFromResponse(d); loadProvidersMedUI(); })'),
    'activate/deactivate должны синхронизировать mediaDefaults ДО reload UI');
  // Должно быть 2 вызова (global activate + per-kind toggle)
  assert.ok(pmJs.split('_syncMediaDefaultsFromResponse(d);').length - 1 >= 2,
    'обе кнопки активации должны вызывать _syncMediaDefaultsFromResponse');
});

console.log('\n  ' + passed + '/' + 2 + ' provider-switch re-sync regression checks passed.');
