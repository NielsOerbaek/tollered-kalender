/*
 * Copy-to-clipboard for elements carrying data-copy.
 *
 * External file, not inline: the site's CSP is `default-src 'self'`, so an
 * inline <script> would be blocked.
 *
 * Progressive enhancement — the trigger is a real <a href> pointing at the
 * same URL, so without JS (or without clipboard permission) it still opens the
 * link and the address bar shows what you needed to copy.
 */
(function () {
  "use strict";

  function flash(el, message) {
    if (el.dataset.busy) return;
    var original = el.textContent;
    el.dataset.busy = "1";
    el.textContent = message;
    el.classList.add("is-copied");
    setTimeout(function () {
      el.textContent = original;
      el.classList.remove("is-copied");
      delete el.dataset.busy;
    }, 1600);
  }

  // Delegated, so it survives htmx swapping content into #main.
  document.addEventListener("click", function (e) {
    var trigger = e.target.closest ? e.target.closest("[data-copy]") : null;
    if (!trigger) return;
    // Let modified clicks (new tab, copy link address) behave normally.
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) return;

    var value = trigger.getAttribute("data-copy");
    if (!value) return;

    // navigator.clipboard needs a secure context; if it is missing, do nothing
    // and let the click fall through to the href rather than failing silently.
    if (!navigator.clipboard || !navigator.clipboard.writeText) return;

    e.preventDefault();
    navigator.clipboard.writeText(value).then(
      function () {
        flash(trigger, trigger.getAttribute("data-copied") || "Kopierad!");
      },
      function () {
        // Permission refused: fall back to opening the link.
        window.location.href = value;
      }
    );
  });
})();
