/* AMT Chat landing — behavior: language toggle, FAQ accordion. No framework. */
(function () {
  // Language toggle: RU (/) <-> EN (/en/). Determine base from current path.
  var langBtn = document.getElementById("langToggle");
  if (langBtn) {
    var isEn = window.location.pathname.indexOf("/en/") !== -1;
    langBtn.textContent = isEn ? "Русский" : "English";
    langBtn.addEventListener("click", function () {
      // Build target: swap /en/ prefix with / or vice-versa, keep anchor.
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

  // FAQ accordion
  document.querySelectorAll(".faq-item").forEach(function (item) {
    var q = item.querySelector(".faq-q");
    if (!q) return;
    q.addEventListener("click", function () {
      var open = item.classList.toggle("open");
      q.setAttribute("aria-expanded", open ? "true" : "false");
    });
  });
})();
