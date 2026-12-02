// Adaptadores por ATS: selectores conocidos que fuerzan el tipo de un campo (puntaje 100).
// ATENCIÓN: están escritos de memoria sobre el HTML típico de cada plataforma y todavía NO se
// verificaron contra sitios reales. Si un selector falla, el motor genérico sigue funcionando;
// ajusta aquí lo que veas con una prueba real (ver README).
(function () {
  const JF = (globalThis.JobFill = globalThis.JobFill || {});

  const host = (loc) => (loc && loc.hostname) || "";

  const ADAPTERS = [
    {
      name: "greenhouse",
      test: (loc, doc) => /greenhouse\.io$/.test(host(loc)) || !!doc.querySelector("#application_form, #application-form, #grnhse_app"),
      overrides: [
        ["#first_name", "first_name"],
        ["#last_name", "last_name"],
        ["#email", "email"],
        ["#phone", "phone"],
        ["#job_application_location, #candidate-location", "city"],
        ["input[type=file]#resume, #resume_fieldset input[type=file]", "resume"],
      ],
    },
    {
      name: "lever",
      test: (loc, doc) => /lever\.co$/.test(host(loc)) || !!doc.querySelector(".application-form, .application-page"),
      overrides: [
        ['input[name="name"]', "full_name"],
        ['input[name="email"]', "email"],
        ['input[name="phone"]', "phone"],
        ['input[name="org"]', "current_company"],
        ['input[name="location"]', "city"],
        ['input[name="urls[LinkedIn]"]', "linkedin"],
        ['input[name="urls[GitHub]"]', "github"],
        ['input[name="urls[Portfolio]"], input[name="urls[Other]"]', "website"],
        ['.resume-upload input[type=file], input[name="resume"]', "resume"],
      ],
    },
    {
      name: "workday",
      test: (loc) => /myworkdayjobs\.com$/.test(host(loc)),
      overrides: [
        ['[data-automation-id="legalNameSection_firstName"]', "first_name"],
        ['[data-automation-id="legalNameSection_lastName"]', "last_name"],
        ['[data-automation-id="email"]', "email"],
        ['[data-automation-id="phone-number"]', "phone"],
        ['[data-automation-id="addressSection_addressLine1"]', "address"],
        ['[data-automation-id="addressSection_city"]', "city"],
        ['[data-automation-id="addressSection_postalCode"]', "postal_code"],
      ],
    },
    {
      name: "ashby",
      test: (loc) => /ashbyhq\.com$/.test(host(loc)),
      overrides: [
        ["#_systemfield_name", "full_name"],
        ["#_systemfield_email", "email"],
        ['input[type=file][id*="resume"], input[type=file][name*="resume"]', "resume"],
      ],
    },
  ];

  JF.adapters = ADAPTERS;

  // Devuelve un Map(elemento -> tipo) con los campos que el adaptador activo reconoce.
  JF.adapterOverrides = function adapterOverrides(doc, loc) {
    const map = new Map();
    for (const a of ADAPTERS) {
      if (!a.test(loc, doc)) continue;
      for (const [selector, type] of a.overrides) for (const el of doc.querySelectorAll(selector)) map.set(el, type);
      JF.activeAdapter = a.name;
    }
    return map;
  };
})();
