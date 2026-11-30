// Regression: BUG 1 — multi-reference image-to-image (i2i).
// Прикрепление N референс-картинок раньше работало только для ПЕРВОЙ
// (attachedRefB64().find(...) → first image only). Фикс: все image-вложения
// собираются в массив и передаются как ref_image_b64 (list) в /api/media/generate.
// Тест source-check (plain Node, без jsdom), как test_attachment_upload.js.
'use strict';
const fs = require('fs');
const path = require('path');
const assert = require('assert');

const BASE = path.join(__dirname, '..');
const mainJs = fs.readFileSync(path.join(BASE, 'frontend', 'js', 'core', 'main.js'), 'utf8');

let passed = 0;
function t(name, fn) { try { fn(); console.log('  ✓ ' + name); passed++; } catch (e) { console.error('  ✗ ' + name + '\n    ' + e.message); process.exitCode = 1; } }

// 1. attachedRefB64 собирает ВСЕ image-вложения (filter, не find)
t('attachedRefB64() собирает ВСЕ image-вложения (filter), не только первый', () => {
  assert.ok(mainJs.includes('const imgs = _lastChatAttachments.filter(a => a && a.file && /^image\\//.test(a.type || \'\'));'),
    'должен использовать filter() по всем image-вложениям (N референсов)');
  // НЕ должно остаться старого find( → first-only
  assert.ok(!mainJs.includes('const att = _lastChatAttachments.find(a => a && a.file && /^image\\//.test(a.type || \'\'));'),
    'старый first-only find() должен быть удалён');
});

// 2. Возвращает массив b64 (Promise.all по всем), не одиночную строку
t('attachedRefB64() возвращает массив b64 (Promise.all), не одиночный б64', () => {
  assert.ok(mainJs.includes('const refs = await Promise.all(imgs.map(a => readFileAsBase64(a.file).catch(() => \'\')));'),
    'должен Promise.all по всем file → массив b64');
  assert.ok(mainJs.includes('const clean = refs.filter(r => r && r.length > 0);'),
    'должен отфильтровать пустые b64');
  assert.ok(mainJs.includes('if (clean.length) return clean;'),
    'должен вернуть массив (N) при наличии');
  assert.ok(mainJs.includes("return '';"),
    'должен вернуть пустую строку (0) когда refs нет');
});

// 3. POST /api/media/generate передаёт ref_image_b64 как массив при N>0
t('POST /api/media/generate передаёт ref_image_b64 как массив (list) при N референсов', () => {
  assert.ok(mainJs.includes('const refField = (Array.isArray(ref) && ref.length) ? { ref_image_b64: ref } :'),
    'должен строить refField как { ref_image_b64: <массив> } когда ref — list');
  assert.ok(mainJs.includes('...refField });'),
    'POST-тело должно спредить refField (и массив, и одиночный string)');
});

console.log('\n  ' + passed + '/' + 3 + ' multi-ref i2i frontend regression checks passed.');
