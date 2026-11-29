/* AMT Chat landing — behavior. No framework.
   - Language toggle (RU / <-> EN /en/), preserves hash
   - FAQ accordion (single-open)
   - IntersectionObserver scroll reveals (fade-up + blur), GPU-safe (transform/opacity only)
   - Staggered reveal for grids (.feature-grid, .shots, .steps, .roadmap)
   - Magnetic hover physics on .btn (transform only) */
(function () {
  "use strict";

  /* ---------- Language toggle ---------- */
  var langBtn = document.getElementById("langToggle");
  if (langBtn) {
    var isEn = window.location.pathname.indexOf("/en/") !== -1;
    // The button has a .dot span + a text label; set only the label node.
    function setLabel(txt) {
      var label = langBtn.childNodes[langBtn.childNodes.length - 1];
      if (label && label.nodeType === 3) { label.nodeValue = txt; }
      else { langBtn.appendChild(document.createTextNode(txt)); }
    }
    setLabel(isEn ? "Русский" : "English");
    langBtn.addEventListener("click", function () {
      var p = window.location.pathname;
      var anchor = window.location.hash;
      if (isEn) {
        p = p.replace("/en", "") || "/";
      } else {
        p = p.replace(/\/$/, "") + "/en/";
        if (p.indexOf("/en/") === -1) p = p + "en/";
      }
      window.location.href = p + anchor;
    });
  }

  /* ---------- FAQ accordion (single open) ---------- */
  var faqItems = document.querySelectorAll(".faq-item");
  faqItems.forEach(function (item) {
    var q = item.querySelector(".faq-q");
    if (!q) return;
    q.addEventListener("click", function () {
      var opening = !item.classList.contains("open");
      faqItems.forEach(function (o) { o.classList.remove("open"); });
      if (opening) item.classList.add("open");
      q.setAttribute("aria-expanded", opening ? "true" : "false");
    });
  });

  /* ---------- Scroll reveal (IntersectionObserver; transform/opacity only) ---------- */
  var reveals = document.querySelectorAll(".rv");
  if ("IntersectionObserver" in window) {
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (e) {
        if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); }
      });
    }, { threshold: 0.12, rootMargin: "0px 0px -8% 0px" });
    reveals.forEach(function (el) { io.observe(el); });
  } else {
    reveals.forEach(function (el) { el.classList.add("in"); });
  }

  /* ---------- Staggered reveal for grid children ---------- */
  var grids = document.querySelectorAll(".feature-grid, .shots, .steps, .roadmap");
  grids.forEach(function (grid) {
    var kids = Array.prototype.slice.call(grid.children);
    kids.forEach(function (k, i) {
      if (k.classList.contains("rv")) { k.style.transitionDelay = (Math.min(i, 8) * 70) + "ms"; }
    });
  });

  /* ---------- Magnetic hover physics on .btn (transform only, respects reduced-motion) ---------- */
  var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (!reduce) {
    document.querySelectorAll(".btn").forEach(function (btn) {
      var ax = 0, ay = 0, raf = null;
      function frame() {
        raf = null;
        btn.style.transform = "translate(" + ax + "px," + ay + "px)";
      }
      btn.addEventListener("mousemove", function (ev) {
        var r = btn.getBoundingClientRect();
        ax = ((ev.clientX - r.left - r.width / 2) / r.width) * 10;
        ay = ((ev.clientY - r.top - r.height / 2) / r.height) * 8;
        if (!raf) raf = requestAnimationFrame(frame);
      });
      btn.addEventListener("mouseleave", function () {
        ax = 0; ay = 0;
        if (!raf) raf = requestAnimationFrame(frame);
      });
    });
  }
})();
