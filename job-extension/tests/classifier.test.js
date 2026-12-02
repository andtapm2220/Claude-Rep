// Pruebas del clasificador sin DOM: descriptores planos.
const test = require("node:test");
const assert = require("node:assert");
const path = require("node:path");

for (const f of ["normalize", "dictionary", "classifier"]) require(path.join(__dirname, "..", "src", f + ".js"));
const JF = globalThis.JobFill;

const d = (o) => ({ tag: "input", type: "text", name: "", id: "", autocomplete: "", labels: [], aria: "", placeholder: "", forced: null, ...o });
const typeOf = (o) => JF.classify(d(o)).type;

test("normaliza camelCase, tildes y corchetes", () => {
  assert.strictEqual(JF.norm("job_application[firstName]"), "job application first name");
  assert.strictEqual(JF.norm("Cédula de Identidad"), "cedula de identidad");
});

test("reconoce nombre, apellido y correo en español, inglés y francés", () => {
  assert.strictEqual(typeOf({ labels: ["Nombres"] }), "first_name");
  assert.strictEqual(typeOf({ labels: ["First Name *"] }), "first_name");
  assert.strictEqual(typeOf({ labels: ["Prénom"] }), "first_name");
  assert.strictEqual(typeOf({ labels: ["Apellido paterno"] }), "last_name");
  assert.strictEqual(typeOf({ labels: ["Nom de famille"] }), "last_name");
  assert.strictEqual(typeOf({ labels: ["Nombre completo"] }), "full_name");
  assert.strictEqual(typeOf({ labels: ["Nombres y apellidos"] }), "full_name");
  assert.strictEqual(typeOf({ labels: ["Correo electrónico"] }), "email");
  assert.strictEqual(typeOf({ labels: ["Courriel"] }), "email");
});

test("distingue correo de su confirmación", () => {
  assert.strictEqual(typeOf({ labels: ["Confirmar correo electrónico"] }), "email_confirm");
  assert.strictEqual(typeOf({ labels: ["Confirm email"] }), "email_confirm");
});

test("autocomplete y type pesan más que la etiqueta", () => {
  assert.strictEqual(typeOf({ autocomplete: "given-name", labels: ["Campo 1"] }), "first_name");
  assert.strictEqual(typeOf({ type: "email", labels: ["Contacto"] }), "email");
  assert.strictEqual(typeOf({ type: "tel" }), "phone");
});

test("los campos demográficos, legales y salariales nunca se rellenan", () => {
  for (const label of ["Gender", "Sexo", "Pretensión salarial", "Salary expectations", "Are you legally authorized to work? (work authorization)", "Veteran status", "Contraseña"]) {
    const c = JF.classify(d({ labels: [label] }));
    assert.strictEqual(c.type, null, label);
  }
});

test("los campos desconocidos o ambiguos se dejan vacíos", () => {
  assert.strictEqual(typeOf({ labels: ["Referencia personal"] }), null);
  assert.strictEqual(typeOf({ labels: ["Contacto"] }), null);
  assert.strictEqual(typeOf({ labels: ["Comentarios"] }), null);
});

test("el adaptador fuerza el tipo", () => {
  assert.strictEqual(typeOf({ labels: ["Campo raro"], forced: "email" }), "email");
});

test("un archivo solo puede ser CV, y la carta de presentación no", () => {
  assert.strictEqual(typeOf({ type: "file", labels: ["Resume/CV"] }), "resume");
  assert.strictEqual(typeOf({ type: "file", labels: ["Adjuntar CV"] }), "resume");
  assert.strictEqual(typeOf({ type: "file", labels: ["Cover Letter"] }), null);
  assert.strictEqual(typeOf({ type: "text", labels: ["CV"] }), null);
});

test("fecha de nacimiento, cédula y nacionalidad", () => {
  assert.strictEqual(typeOf({ labels: ["Fecha de nacimiento"] }), "birth_date");
  assert.strictEqual(typeOf({ labels: ["Cédula de identidad"] }), "id_number");
  assert.strictEqual(typeOf({ labels: ["Nacionalidad"] }), "nationality");
});
