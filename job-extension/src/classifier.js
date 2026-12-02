// Clasificador determinístico: puntúa cada campo contra el diccionario.
// Entrada: un descriptor plano (sin DOM) para poder probarlo en Node.
//   { tag, type, name, id, autocomplete, labels: [], aria, placeholder, forced }
// Salida: { type, score, why, candidates }  (type = null si no hay decisión)
(function () {
  const JF = (globalThis.JobFill = globalThis.JobFill || {});
  const { FIELD_TYPES, AUTOCOMPLETE, PROTECTED, WEIGHTS } = JF.dictionary;

  const MIN_SCORE = 60; // por debajo no se rellena
  const MIN_GAP = 10; // ventaja mínima sobre el segundo tipo distinto

  function textScore(def, text) {
    if (!text) return 0;
    if (def.neg && def.neg.test(text)) return 0;
    let best = 0;
    for (const [re, strength] of def.patterns) if (re.test(text)) best = Math.max(best, strength);
    return best;
  }

  function classify(desc) {
    const norm = JF.norm;
    const sources = {
      name: norm(desc.name),
      id: norm(desc.id),
      label: norm((desc.labels || []).join(" ")),
      aria: norm(desc.aria),
      placeholder: norm(desc.placeholder),
    };

    // 1) Campos protegidos: no se tocan, sin importar lo demás.
    const everything = Object.values(sources).join(" ");
    if (PROTECTED.test(everything)) return { type: null, score: 0, why: "campo protegido (demográfico, legal o salarial)", candidates: [] };

    // 2) Tipo forzado por un adaptador (selector conocido de un ATS).
    if (desc.forced) return { type: desc.forced, score: 100, why: "adaptador", candidates: [[desc.forced, 100]] };

    // 3) Puntaje por tipo: el mejor de todas las fuentes + un pequeño bono por cada fuente que coincide.
    const found = {}; // tipo -> [puntajes por fuente]
    const add = (type, score) => (found[type] = found[type] || []).push(score);

    const ac = String(desc.autocomplete || "").toLowerCase().split(/\s+/).pop();
    if (AUTOCOMPLETE[ac]) add(AUTOCOMPLETE[ac], WEIGHTS.autocomplete);
    if (desc.type === "email") add("email", WEIGHTS.type);
    if (desc.type === "tel") add("phone", WEIGHTS.type);

    for (const [type, def] of Object.entries(FIELD_TYPES)) {
      for (const src of ["name", "id", "label", "aria", "placeholder"]) {
        const s = textScore(def, sources[src]);
        if (s > 0) add(type, WEIGHTS[src] * s);
      }
    }

    // Los archivos solo pueden ser archivos; el resto de campos nunca es "resume".
    const isFile = desc.type === "file";
    const ranked = Object.entries(found)
      .filter(([type]) => (type === "resume") === isFile)
      .map(([type, list]) => {
        const sorted = list.slice().sort((a, b) => b - a);
        return [type, Math.min(100, sorted[0] + 4 * (sorted.length - 1))];
      })
      .sort((a, b) => b[1] - a[1]);

    if (!ranked.length) return { type: null, score: 0, why: "sin coincidencias", candidates: [] };
    const [bestType, bestScore] = ranked[0];
    if (bestScore < MIN_SCORE) return { type: null, score: bestScore, why: `puntaje bajo (${Math.round(bestScore)})`, candidates: ranked };
    if (ranked.length > 1 && bestScore - ranked[1][1] < MIN_GAP) {
      return { type: null, score: bestScore, why: `ambiguo entre ${bestType} y ${ranked[1][0]}`, candidates: ranked };
    }
    return { type: bestType, score: Math.round(bestScore), why: "ok", candidates: ranked };
  }

  JF.classify = classify;
  JF.MIN_SCORE = MIN_SCORE;
})();
