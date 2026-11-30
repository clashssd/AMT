// Regression: BUG 4 + BUG 5.
// BUG 4 — «сделай фото» при перегенерации не догенерировало картинку:
//   regenerateMessage не вызывал processGenTokens на новом ответе,
//   не сбрасывал lastAssistantMedia и не обновлял _lastChatAttachments
//   (ref-картинки из вложений не передавались в генерацию).
// BUG 5 — редактирование своего сообщения меняло текст, но ИИ не пере-
//   отвечал: saveMessageEdit только сохранял и закрывал модалку.
// Фикс в frontend/js/core/main.js. Тест source-check (plain Node).
'use strict';
const fs = require('fs');
const path = require('path');
const assert = require('assert');

const BASE = path.join(__dirname, '..');
const mainJs = fs.readFileSync(path.join(BASE, 'frontend', 'js', 'core', 'main.js'), 'utf8');

let passed = 0;
function t(name, fn) { try { fn(); console.log('  ✓ ' + name); passed++; } catch (e) { console.error('  ✗ ' + name + '\n    ' + e.message); process.exitCode = 1; } }

// 1. readDiskFileAsBase64 существует и читает файл с диска через /api/files
t('readDiskFileAsBase64() догружает файл с диска (regen после релоада)', () => {
  assert.ok(mainJs.includes('async function readDiskFileAsBase64(diskPath)'),
    'должен быть хелпер readDiskFileAsBase64');
  assert.ok(mainJs.includes('/api/files/${encodeURIComponent(diskPath)}'),
    'должен читать файл через /api/files/<path>');
});

// 2. attachedRefB64 падбэк на disk-пути (не только на in-memory File)
t('attachedRefB64() поддерживает disk-пути _attPaths (ref-картинки при перегене)', () => {
  // в renderGenInChat attachedRefB64 должен искать _diskPath
  assert.ok(mainJs.includes('_diskPath'),
    'attachedRefB64 должен знать про _diskPath');
  assert.ok(mainJs.includes('readDiskFileAsBase64(a._diskPath)'),
    'должен догружать disk-файлы через readDiskFileAsBase64');
});

// 3. BUG 4: regenerateMessage сбрасывает media-state + передаёт _attPaths
t('regenerateMessage() сбрасывает lastAssistantMedia и передаёт _attPaths (BUG 4)', () => {
  assert.ok(mainJs.includes('lastAssistantMedia = [];'),
    'должен сбрасывать lastAssistantMedia перед стримом');
  assert.ok(/_lastChatAttachments\s*=\s*\(attDicts\s*\|\|\s*\[\]\)/.test(mainJs),
    'должен выставлять _lastChatAttachments из attDicts');
});

// 4. BUG 4: regenerateMessage вызывает processGenTokens на новом ответе
t('regenerateMessage() обрабатывает [[GEN:...]] в новом ответе (BUG 4)', () => {
  assert.ok(mainJs.includes('await processGenTokens(reply)'),
    'должен вызывать processGenTokens(reply) после стрима');
  assert.ok(mainJs.includes('target._media = lastAssistantMedia.slice();'),
    'должен привязать сгенерированное медиа к сообщению');
});

// 5. BUG 5: saveMessageEdit автотриггерит переответ
t('saveMessageEdit() автоматически перезапускает ответ (BUG 5)', () => {
  // после сохранения — либо regen следующего assistant, либо новый send
  assert.ok(mainJs.includes('shouldAutoResend'),
    'должен определять, regen ли это или fresh send');
  assert.ok(mainJs.includes('regenerateMessage(editIdx + 1)'),
    'должен вызвать regenerateMessage на следующий отве��');
  assert.ok(mainJs.includes('streamViaWebSocket(um.content, historyForApi, currentAgentId, attDicts)'),
    'fresh-send ветка должна отправить отредактированный вопрос');
});

console.log('\n  ' + passed + '/' + 5 + ' regen/edit-resend regression checks passed.');
