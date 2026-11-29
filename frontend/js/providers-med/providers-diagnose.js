/**
 * Provider Diagnostics — на странице «Подключение» (sec-connect).
 *
 * Две кнопки:
 *   1. «Диагностировать» (pxd-btn-primary) — берёт Base URL + API Key из полей ВЫШЕ
 *      (baseUrl, apiKey в sec-connect). Не трогает override.
 *   2. «Проверить» (pxd-btn-outline) — берёт override-поля (pxdOverrideUrl, pxdOverrideKey).
 *      Если override пустой → берёт из полей выше. НЕ записывает в форму.
 *
 * Результат: статус подключения, провайдер, endpoints, модели, recommended.
 * Кнопка «Заполнить автоматически» автозаполняет медиа-поля + base_url + model.
 *
 * Provider-neutral: без хардкода имён провайдеров.
 */
(function () {
    'use strict';

    const btn = document.getElementById('diagnoseProviderBtn');
    const fillRow = document.getElementById('diagnoseAutoFillRow');
    const fillCoding = document.getElementById('fillCodingBtn');
    const fillChat = document.getElementById('fillChatBtn');
    const fillMedia = document.getElementById('fillMediaBtn');
    const fillAll = document.getElementById('fillAllBtn');
    const result = document.getElementById('diagnoseResult');
    const overrideUrl = document.getElementById('pxdOverrideUrl');
    const overrideKey = document.getElementById('pxdOverrideKey');
    const overrideCheckBtn = document.getElementById('pxdOverrideCheck');
    if (!btn || !result) return;

    let lastDiagnosis = null;

    // === SVG icon helpers (Phosphor-Light style, stroke 1.6, currentColor) ===
    function iconCheck() {
        return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" width="14" height="14"><path d="M20 6L9 17l-5-5"/></svg>';
    }
    function iconX() {
        return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" width="14" height="14"><path d="M18 6L6 18M6 6l12 12"/></svg>';
    }
    function iconServer() {
        return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" width="16" height="16"><rect x="2" y="2" width="20" height="8" rx="2"/><rect x="2" y="14" width="20" height="8" rx="2"/><path d="M6 6h.01M6 18h.01"/></svg>';
    }

    // === Read form fields (baseUrl + apiKey from sec-connect) ===
    function getFormInputs() {
        return {
            base_url: (document.getElementById('baseUrl')?.value || '').trim(),
            api_key: (document.getElementById('apiKey')?.value || '').trim(),
        };
    }

    // === Read override inputs (pxdOverrideUrl + pxdOverrideKey) ===
    // If both empty → fall back to form fields.
    function getOverrideInputs() {
        const ovUrl = (overrideUrl?.value || '').trim();
        const ovKey = (overrideKey?.value || '').trim();
        if (ovUrl || ovKey) {
            // Use whatever override has (either or both), fill missing from form
            const form = getFormInputs();
            return {
                base_url: ovUrl || form.base_url,
                api_key: ovKey || form.api_key,
                source: 'override',
            };
        }
        // No override → use form fields
        return Object.assign(getFormInputs(), { source: 'form' });
    }

    // === Core diagnose: call backend with given base_url + api_key ===
    async function runDiagnose(baseUrl, apiKey, source) {
        btn.disabled = true;
        if (fillRow) fillRow.style.display = 'none';
        lastDiagnosis = null;

        if (!baseUrl || !apiKey) {
            result.innerHTML = `
                <div class="pxd-conn failed">
                    <div class="pxd-conn-icon">${iconX()}</div>
                    <div>
                        <div class="pxd-conn-label">Нужны Base URL и API Key</div>
                        <div class="pxd-conn-detail">${source === 'override' ? 'Заполните override-поля ниже или поля выше' : 'Заполните поля Base URL и API Key выше'}</div>
                    </div>
                </div>`;
            btn.disabled = false;
            return;
        }

        result.innerHTML = '<div class="pxd-loading"><div class="pxd-spinner"></div>Диагностирую…</div>';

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
            result.innerHTML = `
                <div class="pxd-conn failed">
                    <div class="pxd-conn-icon">${iconX()}</div>
                    <div>
                        <div class="pxd-conn-label">Ошибка сети</div>
                        <div class="pxd-conn-detail">${escapeHtml(e.message)}</div>
                    </div>
                </div>`;
        }
        btn.disabled = false;
    }

    // === Primary button: use form fields above ===
    function handlePrimaryDiagnose() {
        const { base_url, api_key } = getFormInputs();
        runDiagnose(base_url, api_key, 'form');
    }

    // === Override check button: use override inputs (or fall back to form) ===
    function handleOverrideCheck() {
        const { base_url, api_key, source } = getOverrideInputs();
        runDiagnose(base_url, api_key, source);
    }

    // === Render result ===
    function renderResult(data) {
        if (!data) { result.innerHTML = ''; return; }

        let html = '';
        const conn = data.connection || {};
        const isConn = conn.status === 'connected';

        // Connection status
        html += `
            <div class="pxd-conn ${isConn ? 'connected' : 'failed'}">
                <div class="pxd-conn-icon">${isConn ? iconCheck() : iconX()}</div>
                <div>
                    <div class="pxd-conn-label">${isConn ? 'Подключено' : 'Проблема с подключением'}</div>
                    ${conn.detail ? `<div class="pxd-conn-detail">${escapeHtml(conn.detail)}</div>` : ''}
                </div>
            </div>`;

        // Provider badge
        if (data.provider_name) {
            html += `
                <div class="pxd-provider">
                    ${iconServer()}
                    <strong>${escapeHtml(data.provider_name)}</strong>
                    ${data.provider_match ? `<span class="pxd-provider-id">${escapeHtml(data.provider_match)}</span>` : ''}
                </div>`;
        }

        // Endpoints
        if (data.endpoints && data.endpoints.length) {
            html += '<div class="pxd-section-label">Endpoints</div>';
            html += '<div class="pxd-endpoints">';
            data.endpoints.forEach(ep => {
                const mc = ep.method === 'GET' ? 'get' : 'post';
                html += `
                    <div class="pxd-endpoint-row">
                        <span class="pxd-ep-label">${escapeHtml(ep.label)}</span>
                        <span class="pxd-method-badge ${mc}">${ep.method}</span>
                        <code class="pxd-ep-url">${escapeHtml(ep.url)}</code>
                    </div>`;
            });
            html += '</div>';
        }

        // Models
        if (data.model_count > 0) {
            html += `<div class="pxd-section-label">Модели (${data.model_count})</div>`;
            html += '<div class="pxd-models-list">';
            (data.models || []).forEach(m => {
                const caps = m.capabilities || [];
                const dots = caps.map(c => `<span class="pxd-cap-dot ${c}" title="${c}"></span>`).join('');
                html += `
                    <div class="pxd-model-row">
                        <span class="pxd-model-name">${escapeHtml(m.id)}</span>
                        <span class="pxd-caps">${dots}</span>
                    </div>`;
            });
            html += '</div>';
        } else {
            html += '<div style="color:var(--text-dim,#64748b);font-size:12px;padding:8px 10px">Модели не обнаружены — использованы дефолты из шаблонов</div>';
        }

        // Recommended values
        const rec = data.recommended || {};
        if (rec.image_model || rec.video_model || rec.audio_model || rec.chat_model) {
            html += '<div class="pxd-recommended">';
            html += '<div class="pxd-section-label">Рекомендуемое заполнение</div>';
            if (rec.chat_model) html += `<div class="pxd-rec-row"><span class="pxd-rec-label">Chat</span><code>${escapeHtml(rec.chat_model)}</code></div>`;
            if (rec.image_model) html += `<div class="pxd-rec-row"><span class="pxd-rec-label">Image</span><code>${escapeHtml(rec.image_model)}</code>${rec.image_base_url ? `<span class="pxd-rec-arrow">→</span><code>${escapeHtml(rec.image_base_url)}</code>` : ''}</div>`;
            if (rec.video_model) html += `<div class="pxd-rec-row"><span class="pxd-rec-label">Video</span><code>${escapeHtml(rec.video_model)}</code>${rec.video_base_url ? `<span class="pxd-rec-arrow">→</span><code>${escapeHtml(rec.video_base_url)}</code>` : ''}</div>`;
            if (rec.audio_model) html += `<div class="pxd-rec-row"><span class="pxd-rec-label">Audio</span><code>${escapeHtml(rec.audio_model)}</code>${rec.audio_base_url ? `<span class="pxd-rec-arrow">→</span><code>${escapeHtml(rec.audio_base_url)}</code>` : ''}${rec.audio_voice ? ` <span class="pxd-rec-arrow" style="font-size:11px">(voice: ${escapeHtml(rec.audio_voice)})</span>` : ''}</div>`;
            html += '</div>';
        }

        result.innerHTML = html;

        if (fillRow && data.ok) {
            fillRow.style.display = '';
        }
    }

    // === Auto-fill with scope options ===
    // scope: 'coding' | 'chat' | 'media' | 'all'
    function autoFill(scope) {
        if (!lastDiagnosis || !lastDiagnosis.recommended) return;
        const r = lastDiagnosis.recommended;
        const conn = lastDiagnosis.connection || {};
        const { api_key: formKey } = getFormInputs();

        if (conn.status === 'unreachable') {
            result.innerHTML = `
                <div class="pxd-conn failed">
                    <div class="pxd-conn-icon">${iconX()}</div>
                    <div>
                        <div class="pxd-conn-label">Сервер недоступен</div>
                        <div class="pxd-conn-detail">Проверьте Base URL. Автозаполнение не рекомендуется.</div>
                    </div>
                </div>`;
            return;
        }

        // Build fill list based on scope
        let fills = [];
        const include = (s, id, val) => {
            if (val === undefined || val === null || val === '') return;
            if (s === 'chat') fills.push([id, val]);
            else if (s === 'media') { if (scope === 'media' || scope === 'all') fills.push([id, val]); }
            else if (s === 'coding') { if (scope === 'coding' || scope === 'all') fills.push([id, val]); }
            else { if (scope === 'all' || scope === s) fills.push([id, val]); }
        };

        // Chat/base fields (always included for 'chat' or 'all')
        if (scope === 'chat' || scope === 'all') {
            if (r.base_url) fills.push(['baseUrl', r.base_url]);
            if (r.chat_model) fills.push(['model', r.chat_model]);
        }
        // Media fields
        if (scope === 'media' || scope === 'all') {
            if (formKey) fills.push(['imageKey', formKey]);
            if (r.image_base_url) fills.push(['imageBaseUrl', r.image_base_url]);
            if (r.image_model) fills.push(['imageModel', r.image_model]);
            if (formKey) fills.push(['videoKey', formKey]);
            if (r.video_base_url) fills.push(['videoBaseUrl', r.video_base_url]);
            if (r.video_model) fills.push(['videoModel', r.video_model]);
            if (formKey) fills.push(['audioKey', formKey]);
            if (r.audio_base_url) fills.push(['audioBaseUrl', r.audio_base_url]);
            if (r.audio_model) fills.push(['audioModel', r.audio_model]);
            if (r.audio_voice) fills.push(['audioVoiceId', r.audio_voice]);
        }
        // Coding fields
        if (scope === 'coding' || scope === 'all') {
            if (r.base_url) fills.push(['codingBaseUrl', r.base_url]);
            if (formKey) fills.push(['codingKey', formKey]);
            if (r.chat_model) fills.push(['codingModel', r.chat_model]);
        }

        fills.forEach(([id, val]) => {
            const el = document.getElementById(id);
            if (el && val !== undefined && val !== null) {
                el.value = val;
            }
        });

        if (typeof saveSettings === 'function') {
            saveSettings();
        }

        const scopeLabel = { coding: 'кодинг', chat: 'модель для чаттинга', media: 'медиа', all: 'всё' };
        result.innerHTML = `
            <div class="pxd-flash">
                ${iconCheck()}
                Заполнено: ${scopeLabel[scope] || scope}
            </div>`;
    }

    function escapeHtml(s) {
        return String(s || '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
    }

    // === Event listeners ===
    btn.addEventListener('click', handlePrimaryDiagnose);
    if (fillCoding) fillCoding.addEventListener('click', () => autoFill('coding'));
    if (fillChat) fillChat.addEventListener('click', () => autoFill('chat'));
    if (fillMedia) fillMedia.addEventListener('click', () => autoFill('media'));
    if (fillAll) fillAll.addEventListener('click', () => autoFill('all'));
    if (overrideCheckBtn) overrideCheckBtn.addEventListener('click', handleOverrideCheck);

    // Expose for testing
    window._providerDiagnose = {
        handlePrimaryDiagnose,
        handleOverrideCheck,
        getFormInputs,
        getOverrideInputs,
        autoFill,
        escapeHtml,
    };
})();
