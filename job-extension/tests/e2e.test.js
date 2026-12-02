// Pruebas de extremo a extremo: carga cada formulario de ejemplo en Chromium, inyecta el motor
// y comprueba qué se rellenó y qué no. Requiere `playwright` (global o en node_modules).
const test = require("node:test");
const assert = require("node:assert");
const path = require("node:path");
const { chromium } = require("playwright");

const ROOT = path.join(__dirname, "..");
const SRC = ["normalize", "dictionary", "classifier", "scan", "filler", "adapters"].map((f) => path.join(ROOT, "src", f + ".js"));
const fixture = (n) => "file://" + path.join(__dirname, "fixtures", n);

const PROFILE = {
  first_name: "Ana",
  last_name: "Prueba Ejemplo",
  email: "ana.prueba@example.com",
  phone: "+591 70000000",
  linkedin: "https://www.linkedin.com/in/ana-prueba",
  github: "https://github.com/ana-prueba",
  website: "https://ana-prueba.example.com",
  city: "La Paz",
  state: "La Paz",
  country: "Bolivia",
  nationality: "Boliviana",
  birth_date: "1995-03-21",
  id_number: "1234567 LP",
  current_company: "Empresa Ejemplo",
  files: { resume: { name: "cv.pdf", type: "application/pdf", data: Buffer.from("%PDF-1.4 prueba").toString("base64") } },
};

let browser;
test.before(async () => { browser = await chromium.launch(); });
test.after(async () => { await browser.close(); });

async function open(name, opts = {}) {
  const page = await browser.newPage();
  await page.goto(fixture(name));
  for (const f of SRC) await page.addScriptTag({ path: f });
  const report = await page.evaluate(([p, o]) => JobFill.fill(document, p, o), [PROFILE, opts]);
  return { page, report };
}
const val = (page, sel) => page.inputValue(sel);

for (const noAdapters of [false, true]) {
  const mode = noAdapters ? "motor genérico" : "con adaptador";

  test(`Greenhouse (${mode})`, async () => {
    const { page } = await open("greenhouse.html", { noAdapters });
    assert.strictEqual(await val(page, "#first_name"), "Ana");
    assert.strictEqual(await val(page, "#last_name"), "Prueba Ejemplo");
    assert.strictEqual(await val(page, "#email"), "ana.prueba@example.com");
    assert.strictEqual(await val(page, "#phone"), "+591 70000000");
    assert.strictEqual(await val(page, "#linkedin"), PROFILE.linkedin);
    assert.strictEqual(await page.evaluate(() => document.querySelector("#resume").files.length), 1);
    // lo que no debe tocar
    assert.strictEqual(await page.evaluate(() => document.querySelector("#cover").files.length), 0, "carta de presentación");
    assert.strictEqual(await val(page, "#q2"), "", "pregunta abierta");
    assert.strictEqual(await val(page, "#gender"), "", "género");
    assert.strictEqual(await page.evaluate(() => !!window.__submitted), false, "no debe enviar");
    await page.close();
  });

  test(`Lever (${mode})`, async () => {
    const { page } = await open("lever.html", { noAdapters });
    assert.strictEqual(await val(page, '[name="name"]'), "Ana Prueba Ejemplo");
    assert.strictEqual(await val(page, '[name="email"]'), "ana.prueba@example.com");
    assert.strictEqual(await val(page, '[name="phone"]'), "+591 70000000");
    assert.strictEqual(await val(page, '[name="org"]'), "Empresa Ejemplo");
    assert.strictEqual(await val(page, '[name="urls[LinkedIn]"]'), PROFILE.linkedin);
    assert.strictEqual(await val(page, '[name="urls[GitHub]"]'), PROFILE.github);
    assert.strictEqual(await val(page, '[name="urls[Portfolio]"]'), PROFILE.website);
    assert.strictEqual(await page.evaluate(() => document.querySelector('[name="resume"]').files.length), 1);
    assert.strictEqual(await val(page, '[name="comments"]'), "");
    assert.strictEqual(await page.evaluate(() => !!window.__submitted), false);
    await page.close();
  });
}

test("formulario en español: rellena lo claro y deja lo dudoso o protegido", async () => {
  const { page, report } = await open("bolivia_es.html");
  assert.strictEqual(await val(page, "#a"), "Ana");
  assert.strictEqual(await val(page, "#b"), "Prueba Ejemplo");
  assert.strictEqual(await val(page, "#c"), "1234567 LP");
  assert.strictEqual(await val(page, "#d"), "21/03/1995", "fecha dd/mm/aaaa");
  assert.strictEqual(await val(page, "#e"), "ana.prueba@example.com");
  assert.strictEqual(await val(page, "#e2"), "ana.prueba@example.com", "confirmación de correo");
  assert.strictEqual(await val(page, "#g"), "+591 70000000");
  assert.strictEqual(await val(page, "#h"), "La Paz");
  assert.strictEqual(await val(page, "#i"), "LP", "lista de departamentos");
  assert.strictEqual(await val(page, "#n"), "Boliviana");
  assert.strictEqual(await page.evaluate(() => document.querySelector("#v").files.length), 1, "CV adjunto");
  // protegidos, desconocidos y ya completados
  assert.strictEqual(await val(page, "#s"), "", "sexo");
  assert.strictEqual(await val(page, "#p"), "", "pretensión salarial");
  assert.strictEqual(await val(page, "#r"), "", "referencia personal");
  assert.strictEqual(await val(page, "#x"), "", "contacto (ambiguo)");
  assert.strictEqual(await val(page, "#pre"), "NO TOCAR", "no sobrescribe");
  assert.strictEqual(await page.evaluate(() => !!window.__submitted), false);
  assert.ok(report.some((r) => r.action === "omitido" && /protegido/.test(r.why)));
  await page.close();
});

test("Shadow DOM abierto", async () => {
  const { page } = await open("shadow.html");
  const vals = await page.evaluate(() => {
    const r = document.querySelector("form-box").shadowRoot;
    return ["#fn", "#em", "#ph"].map((s) => r.querySelector(s).value);
  });
  assert.deepStrictEqual(vals, ["Ana Prueba Ejemplo", "ana.prueba@example.com", "+591 70000000"]);
  await page.close();
});

test("sin perfil no revienta: omite lo que falta", async () => {
  const page = await browser.newPage();
  await page.goto(fixture("lever.html"));
  for (const f of SRC) await page.addScriptTag({ path: f });
  const report = await page.evaluate(() => JobFill.fill(document, { first_name: "Ana" }, {}));
  assert.ok(report.every((r) => r.action === "omitido" || r.type === "first_name"));
  await page.close();
});
