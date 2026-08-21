/*
 * Minimal image lightbox.
 *
 * No dependency and no inline script: the site's CSP is `default-src 'self'`,
 * so an inline <script> would be blocked outright.
 *
 * Progressive enhancement — without JS the photo is still a plain link to the
 * full-size file, which is a perfectly good fallback.
 */
(function () {
  "use strict";

  var overlay = null;
  var lastFocused = null;

  function close() {
    if (!overlay) return;
    overlay.remove();
    overlay = null;
    document.body.style.overflow = "";
    document.removeEventListener("keydown", onKeydown);
    if (lastFocused && lastFocused.focus) lastFocused.focus();
  }

  function onKeydown(e) {
    if (e.key === "Escape") close();
  }

  function open(href, alt) {
    close();
    lastFocused = document.activeElement;

    overlay = document.createElement("div");
    overlay.className = "lightbox";
    overlay.setAttribute("role", "dialog");
    overlay.setAttribute("aria-modal", "true");
    overlay.setAttribute("aria-label", alt || "Bild");

    var img = document.createElement("img");
    img.className = "lightbox__img";
    img.src = href;
    img.alt = alt || "";

    var btn = document.createElement("button");
    btn.type = "button";
    btn.className = "lightbox__close";
    btn.setAttribute("aria-label", "Stäng");
    btn.textContent = "×";

    overlay.appendChild(img);
    overlay.appendChild(btn);
    document.body.appendChild(overlay);
    // Stop the page behind from scrolling while the overlay is up.
    document.body.style.overflow = "hidden";

    btn.focus();
    btn.addEventListener("click", close);
    // Clicking the backdrop closes; clicking the photo itself does not.
    overlay.addEventListener("click", function (e) {
      if (e.target === overlay) close();
    });
    document.addEventListener("keydown", onKeydown);
  }

  // Delegated, so it keeps working after htmx swaps content into #main.
  document.addEventListener("click", function (e) {
    var trigger = e.target.closest ? e.target.closest("[data-lightbox]") : null;
    if (!trigger) return;
    // Let modified clicks (new tab, save as) behave normally.
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) return;
    e.preventDefault();
    var img = trigger.querySelector("img");
    open(trigger.getAttribute("data-lightbox"), img ? img.alt : "");
  });
})();
