// Utilidades de texto compartidas. Todo cuelga de globalThis.JobFill para que los
// content scripts (y las pruebas en Node) se carguen en orden sin bundler.
(function () {
  const JF = (globalThis.JobFill = globalThis.JobFill || {});

  // "job_application[firstName]" -> "job application first name"; "Cédula" -> "cedula"
  JF.norm = function norm(s) {
    return String(s == null ? "" : s)
      .replace(/([a-z])([A-Z])/g, "$1 $2")
      .normalize("NFD")
      .replace(/[̀-ͯ]/g, "")
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, " ")
      .trim();
  };

  // Quita marcas de "obligatorio/opcional" que ensucian la etiqueta.
  JF.cleanLabel = function cleanLabel(s) {
    return String(s == null ? "" : s)
      .replace(/\s+/g, " ")
      .replace(/[*✱]/g, " ")
      .replace(/\((required|optional|obligatorio|opcional|facultatif|requis)\)/gi, " ")
      .trim();
  };
})();
