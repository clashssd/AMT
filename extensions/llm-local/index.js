/**
 * llm-local — index.js (frontend shell)
 *
 * Страница выбора локальной LLM-модели (OLLAMA / llama-server).
 * Ключевой момент: ядро НЕ изменено — этот плагин использует
 * те же 9 рук ctx, тот же manifest v2, тот же safety-пол.
 */
(function () {
  'use strict';

  const pages = [
    {
      id: 'llm-local',
      label: 'Local LLM',
      icon: 'cpu',
      mount: function (container, opts) {
        if (container) {
          container.innerHTML =
            '<div style="padding:2rem;text-align:center;opacity:.6">' +
            'Local LLM model selection (placeholder)' +
            '<br/><small>Choose model: OLLAMA / llama-server</small>' +
            '</div>';
        }
        return {
          unmount: function () {
            if (container) container.innerHTML = '';
          }
        };
      }
    }
  ];

  if (typeof window !== 'undefined' && window.__AMT_PLUGIN_UI__) {
    window.__AMT_PLUGIN_UI__.register('llm-local', pages);
  }
})();
