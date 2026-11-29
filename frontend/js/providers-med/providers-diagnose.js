/**
 * Provider Diagnosis — на странице «Подключение» (sec-connect).
 * Пользователь вводит base_url + api_key (уже есть в форме) → нажимает
 * «Диагностировать» → показывает:
 *   - статус подключения (connected / auth_failed / unreachable / not_found)
 *   - список моделей (live /v1/models + fallback из providers.json)
 *   - endpoints (Chat, Image, Video, Audio, STT)
 *   - кнопку «Заполнить автоматически» → автозаполняет все поля
 *     (base_url, chat model, imageKey/BaseUrl/Model, videoKey/BaseUrl/Model,
 *      audioKey/BaseUrl/Model, audioVoiceId) и сохраняет настройки.
 *
 * Coding-поля НЕ заполняют��я (по требованию пользователя).
 *
 * Provider-neutral: никакого хардкода провайдеров. Данные приходят с
 * бэкенд-эндпоинта /api/providers/diagnose (сам бэкенд матчит providers.json
 * и ходит в /v1/models).
 */
(function () {
    'use strict';

    const btn = document.getElementById('diagnoseProviderBtn');
    const autoBtn = document.getElementById('diagnoseAutoFillBtn');
    const result = document.getElementById('diagnoseResult');
    if (!btn || !result) return;

    let lastDiagnosis = null; // cached for auto-fill

    async function diagnose() {
        if (!btn) return;
        btn.disabled = true;
        if (autoBtn) autoBtn.style.display = 'none';
        lastDiagnosis = null;

        const baseUrl = (document.getElementById('baseUrl')?.value || '').trim();
        const apiKey = (document.getElementById('apiKey')?.value || '').trim();

        if (!baseUrl || !apiKey) {
            result.innerHTML = '<div class="model-item" style="color:#f87171">Заполните Base URL и API Key выше</div>';
            btn.disabled = false;
            return;
        }

        result.innerHTML = '<div class="model-item">Загружаю…</div>';

        try {
            const res = await fetch(`${API_BASE}/api/providers/diagnose`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ base_url: baseUrl, api_key: apiKey }),
            });
            const data = await res.json();
            lastDiagnosis = data;
            renderResult(data);
        } catch (e) {
            result.innerHTML = `<div class="model-item" style="color:#f87171">Ошибка: ${e.message}</div>`;
        }
        btn.disabled = false;
    }

    function renderResult(data) {
        if (!data) { result.innerHTML = ''; return; }

        let html = '';

        // Connection status
        const conn = data.connection || {};
        const statusColors = { connected: '#4ade80', auth_failed: '#f87171', unreachable: '#fb923c', not_found: '#fbbf24', error: '#f87171', unknown: '#94a3b8' };
        const statusLabels = {
            connected: '✅ Подключено',
            auth_failed: '❌ Неверный ключ',
            unreachable: '❌ Сервер недоступен',
            not_found: '⚠️ Endpoint не найден',
            error: '⚠️ Ошибка',
            unknown: '❓ Неизвестно',
        };
        const sc = statusColors[conn.status] || '#94a3b8';
        const sl = statusLabels[conn.status] || conn.status;
        html += `<div class="model-item" style="border-left:3px solid ${sc};padding-left:10px;margin-bottom:10px">
            <strong style="color:${sc}">${sl}</strong>
            ${conn.detail ? `<div style="font-size:12px;color:var(--text-dim);margin-top:3px">${escapeHtml(conn.detail)}</div>` : ''}
        </div>`;

        // Provider match
        if (data.provider_name) {
            html += `<div class="model-item" style="margin-bottom:8px">Провайдер: <strong>${escapeHtml(data.provider_name)}</strong> <span style="font-size:11px;color:var(--text-dim)">(${escapeHtml(data.provider_match || '')})</span></div>`;
        }

        // Endpoints
        if (data.endpoints && data.endpoints.length) {
            html += '<div style="margin:10px 0"><strong style="font-size:13px">Endpoints:</strong><div style="margin-top:6px">';
            data.endpoints.forEach(ep => {
                html += `<div style="font-size:12px;padding:4px 0;display:flex;gap:8px;align-items:center">
                    <span style="min-width:90px;font-weight:600;color:var(--text-dim)">${escapeHtml(ep.label)}</span>
                    <span style="font-size:10px;background:var(--surface-2);border-radius:4px;padding:1px 5px;color:var(--text-dim)">${ep.method}</span>
                    <code style="font-size:11px;word-break:break-all;color:var(--accent)">${escapeHtml(ep.url)}</code>
                </div>`;
            });
            html += '</div></div>';
        }

        // Models
        if (data.model_count > 0) {
            html += `<div style="margin:10px 0"><strong style="font-size:13px">Модели (${data.model_count}):</strong><div style="margin-top:6px;max-height:200px;overflow-y:auto">`;
            (data.models || []).forEach(m => {
                const caps = (m.capabilities || []).map(c => {
                    const icons = { text: '💬', image: '🖼️', video: '🎬', audio: '🔊', unknown: '❓' };
                    return `<span title="${c}" style="margin-right:2px">${icons[c] || c}</span>`;
                }).join('');
                html += `<div class="model-item" style="padding:3px 0;font-size:12px"><code>${escapeHtml(m.id)}</code> <span style="font-size:11px">${caps}</span></div>`;
            });
            html += '</div></div>';
        } else {
            html += '<div class="model-item" style="color:var(--text-dim);font-size:12px">Модели не обнаружены (live API не ответил). Используются дефолты из providers.json.</div>';
        }

        // Recommended values preview
        const rec = data.recommended || {};
        if (rec.image_model || rec.video_model || rec.audio_model || rec.chat_model) {
            html += '<div style="margin:10px 0;padding:10px;background:var(--surface-2);border-radius:8px"><strong style="font-size:13px">Рекомендуемое заполнение:</strong><div style="margin-top:6px;font-size:12px">';
            if (rec.chat_model) html += `<div>💬 Chat: <code>${escapeHtml(rec.chat_model)}</code></div>`;
            if (rec.image_model) html += `<div>🖼️ Image: <code>${escapeHtml(rec.image_model)}</code>${rec.image_base_url ? ` → <code>${escapeHtml(rec.image_base_url)}</code>` : ''}</div>`;
            if (rec.video_model) html += `<div>🎬 Video: <code>${escapeHtml(rec.video_model)}</code>${rec.video_base_url ? ` → <code>${escapeHtml(rec.video_base_url)}</code>` : ''}</div>`;
            if (rec.audio_model) html += `<div>🔊 Audio: <code>${escapeHtml(rec.audio_model)}</code>${rec.audio_base_url ? ` → <code>${escapeHtml(rec.audio_base_url)}</code>` : ''}${rec.audio_voice ? ` (voice: ${escapeHtml(rec.audio_voice)})` : ''}</div>`;
            html += '</div></div>';
        }

        result.innerHTML = html;

        // Show auto-fill button if we have something to fill
        if (autoBtn && data.ok) {
            autoBtn.style.display = '';
        }
    }

    function autoFill() {
        if (!lastDiagnosis || !lastDiagnosis.recommended) return;
        const r = lastDiagnosis.recommended;
        const conn = lastDiagnosis.connection || {};
        // Only auto-fill if connection is at least "auth_failed" or "connected"
        // (not "unreachable" — user probably has wrong base URL)
        if (conn.status === 'unreachable') {
            result.innerHTML = '<div class="model-item" style="color:#fb923c">⚠️ Сервер недоступен — проверьте Base URL. Автозаполнение не рекомендуется.</div>';
            return;
        }

        const apiKeyVal = (document.getElementById('apiKey')?.value || '').trim();
        const baseUrlVal = (document.getElementById('baseUrl')?.value || '').trim();

        // Fill base_url + chat model
        if (r.base_url) {
            const el = document.getElementById('baseUrl');
            if (el) el.value = r.base_url;
        }
        if (r.chat_model) {
            const el = document.getElementById('model');
            if (el) el.value = r.chat_model;
        }

        // Fill media keys (imageKey/BaseUrl/Model, videoKey/BaseUrl/Model, audioKey/BaseUrl/Model)
        // Use the same api_key for all media (user entered one key)
        const mediaKey = apiKeyVal;

        const fills = [
            ['imageKey', mediaKey],
            ['imageBaseUrl', r.image_base_url || baseUrlVal],
            ['imageModel', r.image_model || ''],
            ['videoKey', mediaKey],
            ['videoBaseUrl', r.video_base_url || baseUrlVal],
            ['videoModel', r.video_model || ''],
            ['audioKey', mediaKey],
            ['audioBaseUrl', r.audio_base_url || baseUrlVal],
            ['audioModel', r.audio_model || ''],
            ['audioVoiceId', r.audio_voice || ''],
        ];

        // Fill media path overrides (provider-specific)
        const providerMatch = lastDiagnosis.provider_match || '';
        const dialect = lastDiagnosis.provider_dialect || {};
        // (dialect flags are used by the backend's resolve_dialect — no need to fill path fields)

        fills.forEach(([id, val]) => {
            const el = document.getElementById(id);
            if (el && val !== undefined) {
                el.value = val;
            }
        });

        // Also fill coding fields if empty (don't overwrite)
        // (User said NOT to fill coding — skip)

        // Save settings to server
        if (typeof saveSettings === 'function') {
            saveSettings();
            result.innerHTML = '<div class="model-item" style="color:#4ade80">✅ Настройки заполнены и сохранены. Перейдите на вкладку «Медиа-ключи» для проверки.</div>';
        }
    }

    function escapeHtml(s) {
        return String(s || '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
    }

    // Event listeners
    btn.addEventListener('click', diagnose);
    if (autoBtn) autoBtn.addEventListener('click', autoFill);

    // Expose for testing
    window._providerDiagnose = { diagnose, autoFill, escapeHtml };
})();
