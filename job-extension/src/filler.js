// Escribe valores en los campos y ejecuta el flujo completo: escanear -> clasificar -> rellenar.
// Nunca envía el formulario ni hace clic en botones.
(function () {
  const JF = (globalThis.JobFill = globalThis.JobFill || {});

  const TEXT_TYPES = new Set(["text", "email", "tel", "url", "search", "date", "textarea"]);

  function setNative(el, value) {
    const proto = el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : el instanceof HTMLSelectElement ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
    const setter = Object.getOwnPropertyDescriptor(proto, "value").set;
    setter.call(el, value); // el setter nativo hace que React y similares vean el cambio
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
    el.dispatchEvent(new Event("blur", { bubbles: true }));
  }

  function pickOption(sel, want) {
    const w = JF.norm(want);
    let partial = null;
    for (const o of sel.options) {
      const t = JF.norm(o.textContent);
      const v = JF.norm(o.value);
      if (!t && !v) continue;
      if (t === w || v === w) return o;
      if (!partial && t.length >= 3 && (t.includes(w) || w.includes(t))) partial = o;
    }
    return partial;
  }

  function formatDate(iso, el) {
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso || "");
    if (!m) return iso;
    if (el.type === "date") return iso;
    const hint = JF.norm(el.getAttribute("placeholder") || "");
    if (/^mm /.test(hint) || /mm dd/.test(hint)) return `${m[2]}/${m[3]}/${m[1]}`;
    if (/^yyyy|^aaaa/.test(hint)) return `${m[1]}-${m[2]}-${m[3]}`;
    return `${m[3]}/${m[2]}/${m[1]}`; // por defecto dd/mm/aaaa
  }

  function base64ToFile(f) {
    const bin = atob(f.data);
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    return new File([bytes], f.name || "cv.pdf", { type: f.type || "application/pdf" });
  }

  function valueFor(type, profile) {
    const p = profile || {};
    const first = p.first_name || "";
    const last = p.last_name || "";
    const v = {
      ...p,
      full_name: p.full_name || (first && last ? first + " " + last : ""), // nunca un nombre a medias
      email_confirm: p.email,
    };
    if (type === "resume") return p.files && p.files.resume ? p.files.resume : "";
    return v[type] || "";
  }

  // Rellena un campo ya clasificado. Devuelve null si ok, o el motivo por el que se omitió.
  function fillOne(desc, type, value, opts) {
    const el = desc.el;
    if (desc.type === "file") {
      if (type !== "resume") return "tipo de campo no compatible";
      if (el.files && el.files.length && !opts.overwrite) return "ya tiene archivo";
      const dt = new DataTransfer();
      dt.items.add(base64ToFile(value));
      el.files = dt.files;
      el.dispatchEvent(new Event("input", { bubbles: true }));
      el.dispatchEvent(new Event("change", { bubbles: true }));
      return null;
    }
    if (el.value && !opts.overwrite && el.tagName !== "SELECT") return "ya tiene valor";
    if (el.tagName === "SELECT") {
      if (el.value && !opts.overwrite) return "ya tiene valor";
      const o = pickOption(el, value);
      if (!o) return "no hay opción que coincida";
      setNative(el, o.value);
      return null;
    }
    if (!TEXT_TYPES.has(desc.type)) return "tipo de campo no compatible";
    const out = type === "birth_date" ? formatDate(value, el) : value;
    setNative(el, out);
    return null;
  }

  // Punto de entrada. doc: document (o shadowRoot). Devuelve el informe campo por campo.
  JF.fill = function fill(doc, profile, opts) {
    opts = opts || {};
    const forcedMap = opts.noAdapters ? null : JF.adapterOverrides(doc, globalThis.location);
    const report = [];
    for (const desc of JF.scan(doc, forcedMap)) {
      const label = desc.labels[0] || desc.name || desc.id || desc.placeholder || desc.tag;
      const c = JF.classify(desc);
      if (!c.type) {
        report.push({ label, type: null, action: "omitido", why: c.why });
        continue;
      }
      const value = valueFor(c.type, profile);
      if (!value) {
        report.push({ label, type: c.type, action: "omitido", why: "falta en el perfil" });
        continue;
      }
      const why = fillOne(desc, c.type, value, opts);
      report.push({ label, type: c.type, score: c.score, action: why ? "omitido" : "rellenado", why: why || c.why });
    }
    return report;
  };
})();
