/* AutoMT shell — standalone managed window.
 * Renders its OWN interface (Ethereal Glass + Asymmetrical Bento), not a copy of AMT.
 * Window control goes through the core window-manager hand: window.api.windowManage(action, opts).
 * Section cards are placeholders — real sections ship as their own auto-plugins later.
 */
(function () {
  'use strict';

  var API = (window.api && window.api.windowManage) ? window.api.windowManage : null;

  // AutoMT sections (каркас). Real content = separate plugins, one per section.
  var SECTIONS = [
    {
      id: 'automt-section-sites',
      title: 'Автоматизация сайтов',
      desc: 'Сценарии, парсинг, формы и потоки на сайтах. Дашборды и хранилище сценариев.',
      icon: 'S',
      size: 'lg',
      empty: true
    },
    {
      id: 'automt-section-browser',
      title: 'Автоматизация браузера',
      desc: 'Управление вкладками, CDP, скриншоты, перехват сети. Логи и сессии.',
      icon: 'B',
      size: 'sm',
      empty: true
    }
  ];

  function el(tag, cls, txt) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (txt) n.textContent = txt;
    return n;
  }

  function renderTitlebar() {
    var actions = document.getElementById('automtActions');
    if (!actions) return;
    actions.innerHTML = '';
    var amt = el('button', 'automt-tb-btn', 'AMT');
    amt.innerHTML = '<span class="dot"></span>AMT';
    amt.addEventListener('click', function () {
      // Show/focus the main AMT window (independent — AutoMT stays open).
      if (API) API('show', { id: 'amtm' });
    });
    actions.appendChild(amt);

    var close = el('button', 'automt-tb-btn', 'Закрыть');
    close.innerHTML = '&times;';
    close.addEventListener('click', function () {
      if (API) API('close', { id: 'automt' });
    });
    actions.appendChild(close);
  }

  function renderHero() {
    var main = document.getElementById('automtMain');
    if (!main) return;
    var hero = el('section', 'automt-hero');
    var eb = el('span', 'automt-eyebrow', 'Автоматизация · AutoMT');
    var h1 = document.createElement('h1');
    h1.textContent = 'Автоматизация';
    var p = el('p', '', 'Разделы AutoMT: у каждого свои настройки, дашборды и хранилище. Выберите раздел, чтобы открыть его окно.');
    hero.appendChild(eb); hero.appendChild(h1); hero.appendChild(p);
    main.insertBefore(hero, main.firstChild);
  }

  function renderBento() {
    var main = document.getElementById('automtMain');
    if (!main) return;
    var grid = el('div', 'automt-bento');

    SECTIONS.forEach(function (s) {
      var card = el('div', 'automt-card ' + s.size + (s.empty ? ' empty' : ''));
      var core = el('div', 'automt-card-core');
      if (s.empty) {
        var ic = el('div', 'ic', s.icon);
        var h3 = document.createElement('h3'); h3.textContent = s.title;
        var d = el('div', 'desc', 'Раздел в разработке — скоро здесь появятся настройки и дашборды.');
        core.appendChild(ic); core.appendChild(h3); core.appendChild(d);
      } else {
        var ic2 = el('div', 'ic', s.icon);
        var h3b = document.createElement('h3'); h3b.textContent = s.title;
        var db = el('div', 'desc', s.desc);
        var foot = el('div', 'foot');
        foot.appendChild(el('span', '', 'Настроить'));
        var go = el('span', 'go', '\u2197');
        foot.appendChild(go);
        core.appendChild(ic2); core.appendChild(h3b); core.appendChild(db); core.appendChild(foot);
      }
      card.appendChild(core);
      card.addEventListener('click', function () {
        // Real section: open its own managed window. Placeholder = no-op.
        if (!s.empty && API) API('open', { id: s.id, url: '/' + s.id });
      });
      grid.appendChild(card);
    });

    main.appendChild(grid);
  }

  // Staggered reveal via IntersectionObserver (GPU-safe, transform+opacity).
  function reveal() {
    var cards = document.querySelectorAll('.automt-card');
    if (!('IntersectionObserver' in window)) {
      cards.forEach(function (c) { c.classList.add('revealed'); });
      return;
    }
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (e, i) {
        if (e.isIntersecting) {
          setTimeout(function () { e.target.classList.add('revealed'); }, i * 80);
          io.unobserve(e.target);
        }
      });
    }, { threshold: 0.15 });
    cards.forEach(function (c) { io.observe(c); });
  }

  function init() {
    renderTitlebar();
    renderHero();
    renderBento();
    reveal();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
