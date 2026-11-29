/**
 * Provider Diagnostics — на странице «Подключение» (sec-connect).
 *
 * Пользователь вводит base_url + api_key (из полей выше или из override)
 * → нажимает «Диагностировать» → показывает:
 *   - статус подключения (SVG-иконка + детальный текст)
 *   - провайдера (SVG + имя + id)
 *   - endpoints (method badge + URL)
 *   - модели (monospace + capability dots)
 *   - recommended values
 *
 * Кнопка «Заполнить автоматически» автозаполняет ВСЕ медиа-поля
 * (image/video/audio Key/BaseUrl/Model/Voice) + base_url + chat model.
 * Coding-поля НЕ заполняются.
 *
 * Provider-neutral: без хардкода. Данные с бэкенд-эндпоинта
 * /api/providers/diagnose (матчит providers.json + ходит в /v1/models).
 */
(function () {
    'use strict';

    const btn = document.getElementById('diagnoseProviderBtn');
    const autoBtn = document.getElementById('diagnoseAutoFillBtn');
    const result = document.getElementById('diagnoseResult');
    const overrideUrl = document.getElementById('pxdOverrideUrl');
    const overrideKey = document.getElementById('pxdOverrideKey');
    const overrideCheckBtn = document.getElementById('pxdOverrideCheck');
    if (!btn || !result) return;

    let lastDiagnosis = null;

    // === SVG icon helpers ===
    function iconSearch() {
        return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" width="15" height="15"><circle cx="11" cy="11" r="7"/><path d="M21 21l-4.35-4.35"/></svg>';
    }
    function iconCheck() {
        return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 6L9 17l-5-5"/></svg>';
    }
    function iconX() {
        return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M18 6L6 18M6 6l12 12"/></svg>';
    }
    function iconBolt() {
        return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" width="14" height="14"><path d="M13 2L3 14h9l-1 8 10-12h-9l1-8z"/></svg>';
    }
    function iconServer() {
        return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" width="15" height="15"><rect x="2" y="2" width="20" height="8" rx="2"/><rect x="2" y="14" width="20" height="8" rx="2"/><path d="M6 6h.01M6 18h.01"/></svg>';
    }

    // === Get effective values (override > form fields) ===
    function getEffectiveInputs() {
        const formUrl = (document.getElementById('baseUrl')?.value || '').trim();
        const formKey = (document.getElementById('apiKey')?.value || '').trim();
        const ovUrl = (overrideUrl?.value || '').trim();
        const ovKey = (overrideKey?.value || '').trim();
        return {
            base_url: ovUrl || formUrl,
            api_key: ovKey || formKey,
        };
    }

    // === Diagnose ===
    async function diagnose() {
        if (!btn) return;
        btn.disabled = true;
        autoBtn.style.display = 'none';
        lastDiagnosis = null;

        const { base_url: baseUrl, api_key: apiKey } = getEffectiveInputs();

        if (!baseUrl || !apiKey) {
            result.innerHTML = `
                <div class="pxd-conn failed">
                    <div class="pxd-conn-icon">${iconX()}</div>
                    <div>
                        <div class="pxd-conn-label">Заполните Base URL и API Key</div>
                        <div class="pxd-conn-detail">Используйте поля выше или override-поля ниже</div>
                    </div>
                </div>`;
            btn.disabled = false;
            return;
        }

        result.innerHTML = `
            <div class="pxd-loading">
                <div class="pxd-spinner"></div>
                Загружаю…
            </div>`;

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

    // === Render result with new premium classes ===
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
                const methodClass = ep.method === 'GET' ? 'get' : 'post';
                html += `
                    <div class="pxd-endpoint-row">
                        <span class="pxd-ep-label">${escapeHtml(ep.label)}</span>
                        <span class="pxd-method-badge ${methodClass}">${ep.method}</span>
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
            html += `<div class="pxd-model-row" style="color:var(--text-dim, #64748b);font-size:12px;padding:6px 8px">Модели не обнаружены — использованы дефолты из шаблонов</div>`;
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

        if (autoBtn && data.ok) {
            autoBtn.style.display = '';
        }
    }

    // === Auto-fill ===
    function autoFill() {
        if (!lastDiagnosis || !lastDiagnosis.recommended) return;
        const r = lastDiagnosis.recommended;
        const conn = lastDiagnosis.connection || {};
        const { api_key: formKey } = getEffectiveInputs();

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

        // Fill form fields
        const fills = [
            ['baseUrl', r.base_url],
            ['model', r.chat_model],
            ['imageKey', formKey],
            ['imageBaseUrl', r.image_base_url || ''],
            ['imageModel', r.image_model || ''],
            ['videoKey', formKey],
            ['videoBaseUrl', r.video_base_url || ''],
            ['videoModel', r.video_model || ''],
            ['audioKey', formKey],
            ['audioBaseUrl', r.audio_base_url || ''],
            ['audioModel', r.audio_model || ''],
            ['audioVoiceId', r.audio_voice || ''],
        ];

        fills.forEach(([id, val]) => {
            const el = document.getElementById(id);
            if (el && val !== undefined && val !== null) {
                el.value = val;
            }
        });

        if (typeof saveSettings === 'function') {
            saveSettings();
        }

        result.innerHTML = `
            <div class="pxd-flash">
                ${iconCheck()}
                Настройки заполнены и сохранены
            </div>`;
    }

    // === Override "Check" button ===
    function handleOverrideCheck() {
        if (!overrideUrl || !overrideKey) return;
        const ovUrl = (overrideUrl.value || '').trim();
        const ovKey = (overrideKey.value || '').trim();
        if (!ovUrl || !ovKey) {
            // No override values — clear them and use form fields
            overrideUrl.value = '';
            overrideKey.value = '';
            diagnose();
            return;
        }
        // Put override values into the main form fields so everything is consistent
        document.getElementById('baseUrl').value = ovUrl;
        document.getElementById('apiKey').value = ovKey;
        // Clear override fields
        overrideUrl.value = '';
        overrideKey.value = '';
        diagnose();
    }

    function escapeHtml(s) {
        return String(s || '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
    }

    // === Event listeners ===
    btn.addEventListener('click', diagnose);
    if (autoBtn) autoBtn.addEventListener('click', autoFill);
    if (overrideCheckBtn) overrideCheckBtn.addEventListener('click', handleOverrideCheck);

    // Expose for testing
    window._providerDiagnose = { diagnose, autoFill, escapeHtml, getEffectiveInputs };
})();
