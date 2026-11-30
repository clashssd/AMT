/**
 * vm-workstation — index.js (frontend shell)
 *
 * noVNC-агностичный canvas-shell (mount/unmount, display flag).
 * Панель: пул VM, снапшоты (savevm/loadvm), live-лог.
 *
 * Этот файл — эталон UI-контракта, НЕ конкретная реализация noVNC.
 */
(function () {
  'use strict';

  // UI contract: register a page with the frontend shell
  // The core's 'ui' hand receives { pages: [...], widgets: [...] }
  const pages = [
    {
      id: 'vm-workstation',
      label: 'VM Workstation',
      icon: 'vm',
      // mount(canvasEl, opts) — noVNC-агностичный mount
      mount: function (canvasEl, opts) {
        // opts.display: whether the VM has a display
        // opts.vnc_host, opts.vnc_port: VNC connection params
        // For now: show placeholder canvas
        if (canvasEl) {
          canvasEl.innerHTML =
            '<div style="padding:2rem;text-align:center;opacity:.6">' +
            'VM display placeholder (noVNC integration point)' +
            '</div>';
        }
        return {
          unmount: function () {
            if (canvasEl) canvasEl.innerHTML = '';
          }
        };
      }
    }
  ];

  // Expose to the core's UI shell
  if (typeof window !== 'undefined' && window.__AMT_PLUGIN_UI__) {
    window.__AMT_PLUGIN_UI__.register('vm-workstation', pages);
  }
})();
