// Content script (corre en cada marco de la página, incluidos iframes de Greenhouse y similares).
// Espera la orden "fill" del popup o del atajo de teclado, rellena y envía el informe.
(function () {
  const JF = globalThis.JobFill;

  async function run(opts) {
    let profile;
    try {
      ({ profile } = await chrome.storage.local.get("profile"));
    } catch (e) {
      return;
    }
    if (!profile) {
      chrome.runtime.sendMessage({ type: "report", frame: location.href, error: "Falta el perfil. Ábrelo desde el icono de la extensión y guárdalo." });
      return;
    }
    const report = JF.fill(document, profile, opts || {});
    if (report.length) chrome.runtime.sendMessage({ type: "report", frame: location.href, adapter: JF.activeAdapter || null, report });
  }

  chrome.runtime.onMessage.addListener((msg) => {
    if (msg && msg.type === "fill") run(msg.opts);
  });
})();
