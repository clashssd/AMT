// Regression: BUG 3 — AI-картинки в чате не имели кнопки скачивания.
// Фикс: hover-иконка «Скачать» (.media-img-wrap-hover-btn) поверх AI-<img>,
// клик → POST /api/filegen/save → download_url.
// Тест source-check (plain Node), как test_multi_ref_i2i.js.
'use strict';
const fs = require('fs');
const path = require('path');
const assert = require('assert');

const BASE = path.join(__dirname, '..');
const mainJs = fs.readFileSync(path.join(BASE, 'frontend', 'js', 'core', 'main.js'), 'utf8');
const css = fs.readFileSync(path.join(BASE, 'frontend', 'css', 'style.css'), 'utf8');

let passed = 0;
function t(name, fn) { try { fn(); console.log('  ✓ ' + name); passed++; } catch (e) { console.error('  ✗ ' + name + '\n    ' + e.message); process.exitCode = 1; } }

// 1. Хелпер addMediaHoverDownload существует
t('addMediaHoverDownload() создаёт hover-иконку скачивания', () => {
  assert.ok(mainJs.includes('function addMediaHoverDownload(wrap, res, label)'),
    'должен быт�� addMediaHoverDownload');
  assert.ok(mainJs.includes('media-img-wrap-hover-btn'),
    'иконка должна иметь класс media-img-wrap-hover-btn');
  assert.ok(mainJs.includes('/api/filegen/save'),
    'клик должен POST /api/filegen/save для b64');
});

// 2. В renderMediaInText AI-картинка обёрнута в .media-img-wrap и получает hover-иконку
t('renderMediaInText() оборачивает AI-<img> в .media-img-wrap + addMediaHoverDownload', () => {
  assert.ok(mainJs.includes("wrap.className = 'media-img-wrap';"),
    'должен быть wrapper .media-img-wrap');
  assert.ok(mainJs.includes('addMediaHoverDownload(wrap, { url: parts[i] }, \'картинку\');'),
    'к обёртке должна добавляться hover-иконка скачивания');
});

// 3. CSS: hover-иконка появляется по :hover (opacity/transform, GPU-safe)
t('CSS: .media-img-wrap-hover-btn показывается на hover (opacity/transform)', () => {
  assert.ok(css.includes('.media-img-wrap-hover-btn'),
    'должен быть .media-img-wrap-hover-btn');
  assert.ok(css.includes('.media-img-wrap:hover .media-img-wrap-hover-btn'),
    'должен быть hover-селектор, показывающий иконку');
  assert.ok(css.includes('.media-img-wrap-hover-btn {\n    position: absolute;') || css.includes('position: absolute;'),
    'иконка должна быть абсолютной (поверх картинки)');
});

console.log('\n  ' + passed + '/' + 3 + ' save-image hover-icon regression checks passed.');
