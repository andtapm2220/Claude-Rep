// Lectura del DOM: encuentra los campos (incluido Shadow DOM abierto) y arma sus descriptores.
(function () {
  const JF = (globalThis.JobFill = globalThis.JobFill || {});

  const SELECTOR = "input, select, textarea";
  const SKIP_TYPES = new Set(["hidden", "submit", "button", "image", "reset", "password", "checkbox", "radio", "range", "color", "number"]);

  function* walk(root) {
    for (const el of root.querySelectorAll(SELECTOR)) yield el;
    for (const host of root.querySelectorAll("*")) if (host.shadowRoot) yield* walk(host.shadowRoot);
  }

  function labelTexts(el) {
    const out = [];
    if (el.labels) for (const l of el.labels) out.push(l.textContent);
    const root = el.getRootNode();
    const by = el.getAttribute("aria-labelledby");
    if (by && root.getElementById) {
      for (const id of by.split(/\s+/)) {
        const n = root.getElementById(id);
        if (n) out.push(n.textContent);
      }
    }
    if (!out.length) {
      // Respaldo: texto corto justo antes del campo, o el del contenedor sin los controles.
      const prev = el.previousElementSibling;
      if (prev && !prev.matches(SELECTOR) && prev.textContent.trim().length < 80) out.push(prev.textContent);
      else {
        const box = el.closest("div, li, p, fieldset, td, tr");
        if (box) {
          const clone = box.cloneNode(true);
          clone.querySelectorAll("input, select, textarea, script, style, option, button").forEach((n) => n.remove());
          const t = clone.textContent.replace(/\s+/g, " ").trim();
          if (t && t.length < 100) out.push(t);
        }
      }
    }
    return out.map(JF.cleanLabel).filter(Boolean);
  }

  function visible(el) {
    if (el.type === "file") return true; // los inputs de archivo suelen ir ocultos a propósito
    return el.getClientRects().length > 0 && getComputedStyle(el).visibility !== "hidden";
  }

  function describe(el, forcedMap) {
    let forced = null;
    if (forcedMap) for (const [node, type] of forcedMap) if (node === el) forced = type;
    return {
      el,
      tag: el.tagName.toLowerCase(),
      type: (el.getAttribute("type") || (el.tagName === "SELECT" ? "select" : el.tagName === "TEXTAREA" ? "textarea" : "text")).toLowerCase(),
      name: el.getAttribute("name") || el.getAttribute("data-automation-id") || "",
      id: el.id || "",
      autocomplete: el.getAttribute("autocomplete") || "",
      labels: labelTexts(el),
      aria: el.getAttribute("aria-label") || "",
      placeholder: el.getAttribute("placeholder") || "",
      forced,
    };
  }

  // Devuelve los descriptores de todos los campos rellenables de la página.
  JF.scan = function scan(doc, forcedMap) {
    const out = [];
    for (const el of walk(doc)) {
      const t = (el.getAttribute("type") || "").toLowerCase();
      if (SKIP_TYPES.has(t)) continue;
      if (el.disabled || el.readOnly) continue;
      if (!visible(el)) continue;
      out.push(describe(el, forcedMap));
    }
    return out;
  };
})();
