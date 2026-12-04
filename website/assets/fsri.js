/* FSRI site script: progressive enhancement only. The site works without JavaScript.
   1. Historical language parameters (?lang=en|sv from the former single-page site) go to the right language page,
      keeping the #anchor. 2. Mobile menu toggle with aria-expanded. No tracking, no network requests. */
(function () {
  "use strict";
  var doc = document.documentElement;
  doc.className += " js";
  try {
    var params = new URLSearchParams(window.location.search);
    var want = params.get("lang");
    var lang = document.body ? document.body.getAttribute("data-lang") : null;
    if ((want === "sv" || want === "en") && lang && want !== lang) {
      var rel = document.body.getAttribute("data-alt-" + want);
      if (rel && /^[A-Za-z0-9_./-]+$/.test(rel)) {
        params.delete("lang");
        var rest = params.toString();
        window.location.replace(rel + (rest ? "?" + rest : "") + window.location.hash);
        return;
      }
    }
  } catch (e) { /* old browsers: the visible language link still works */ }

  document.addEventListener("DOMContentLoaded", function () {
    var btn = document.querySelector(".nav-toggle");
    var nav = document.getElementById("site-nav");
    if (!btn || !nav) { return; }
    btn.addEventListener("click", function () {
      var open = nav.classList.toggle("is-open");
      btn.setAttribute("aria-expanded", open ? "true" : "false");
    });
    document.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape" && nav.classList.contains("is-open")) {
        nav.classList.remove("is-open");
        btn.setAttribute("aria-expanded", "false");
        btn.focus();
      }
    });
  });
})();
