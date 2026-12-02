// Diccionario de campos: español, inglés y francés. Cada tipo tiene patrones con una
// "fuerza" (0-1) y patrones negativos que lo descartan. Los textos ya llegan normalizados
// (minúsculas, sin tildes, solo letras y números separados por espacios).
(function () {
  const JF = (globalThis.JobFill = globalThis.JobFill || {});

  const FIELD_TYPES = {
    first_name: {
      patterns: [
        [/\b(first|given|fore|christian) ?names?\b/, 1],
        [/\bprenoms?\b/, 1],
        [/\bprimer nombre\b/, 1],
        [/\bnombres?\b/, 0.75],
      ],
      neg: /\b(last|family|sur|apellidos?|company|empresa|full|completo|usuario|user|file|archivo|nom de famille|middle|segundo|referencia|contacto)\b/,
    },
    last_name: {
      patterns: [
        [/\b(last|family|sur) ?names?\b/, 1],
        [/\bapellido paterno\b/, 1],
        [/\bnom de famille\b/, 1],
        [/\bapellidos?\b/, 0.85],
        [/^nom$/, 0.7],
      ],
      neg: /\b(first|prenoms?|nombres?|full|materno)\b/,
    },
    full_name: {
      patterns: [
        [/\bfull ?names?\b/, 1],
        [/\bnombre completo\b|\bnombres? y apellidos?\b|\bapellidos? y nombres?\b|\bnombre y apellido\b/, 1],
        [/\bnom complet\b|\bnom et prenom\b/, 1],
        [/^(your )?names?$/, 0.85],
      ],
      neg: /\b(company|empresa|file|archivo|user|usuario)\b/,
    },
    email: {
      patterns: [[/\be ?mail\b|\bcorreo\b|\bcourriel\b|\bmail\b/, 1]],
      neg: /\b(confirm\w*|verif\w*|repeat\w*|repetir|again|retype|re ?enter)\b/,
    },
    email_confirm: {
      patterns: [
        [/\b(confirm\w*|verif\w*|repeat\w*|repetir|retype|re ?enter)\b.*\b(e ?mail|correo|courriel)\b/, 1],
        [/\b(e ?mail|correo|courriel)\b.*\b(confirm\w*|verif\w*|repeat\w*|repetir)\b/, 1],
      ],
      neg: null,
    },
    phone: {
      patterns: [[/\b(phone|telephone|mobile|cell\w*|celular|telefono|movil|whatsapp|portable|tel)\b/, 1]],
      neg: /\b(fax|extension|ext|country code|codigo de pais|prefijo)\b/,
    },
    linkedin: { patterns: [[/linked ?in/, 1]], neg: null },
    github: { patterns: [[/\bgit ?hub\b/, 1]], neg: null },
    website: {
      patterns: [[/\b(website|web site|portfolio|personal (site|page)|sitio web|pagina web|url)\b/, 0.8]],
      neg: /linked ?in|git ?hub|twitter|facebook|instagram/,
    },
    city: {
      patterns: [
        [/\b(city|ciudad|ville|town|localidad|municipio)\b/, 1],
        [/\b(current )?location\b|\bubicacion\b|\bresidence\b|\bresidencia\b/, 0.7],
      ],
      neg: /\b(country|pais|state|provincia|zip|postal|departamento)\b/,
    },
    state: {
      patterns: [[/\b(state|province|provincia|region|departamento)\b/, 0.9]],
      neg: /\b(united|civil)\b/,
    },
    country: {
      patterns: [[/\b(country|pais|pays)\b/, 1]],
      neg: /\b(code|codigo|prefijo|nacimiento|birth)\b/,
    },
    address: {
      patterns: [[/\b(address|direccion|domicilio|adresse|street|calle)\b/, 0.9]],
      neg: /\b(e ?mail|correo|web|ip|courriel)\b/,
    },
    postal_code: {
      patterns: [[/\b(zip|postal|post ?code|codigo postal|code postal)\b/, 1]],
      neg: null,
    },
    current_company: {
      patterns: [
        [/\b(current|present|actual|most recent)\b.*\b(company|employer|empresa|empleador|organization|organizacion)\b/, 1],
        [/^org$/, 0.95],
        [/\b(company|employer|empresa|empleador)\b/, 0.6],
      ],
      neg: null,
    },
    current_title: {
      patterns: [
        [/\b(current|present|actual)\b.*\b(title|position|job|role|cargo|puesto)\b/, 1],
        [/\b(job title|titre du poste|cargo actual|puesto actual)\b/, 1],
      ],
      neg: null,
    },
    school: {
      patterns: [[/\b(school|university|universidad|universite|college|institucion educativa)\b/, 0.9]],
      neg: null,
    },
    degree: {
      patterns: [[/\b(degree|diploma|titulo|licenciatura|grado academico)\b/, 0.8]],
      neg: null,
    },
    birth_date: {
      patterns: [[/\b(birth|birthday|date of birth|dob|fecha de nacimiento|nacimiento|naissance|born|bday)\b/, 1]],
      neg: null,
    },
    id_number: {
      patterns: [
        [/\b(cedula|dni|carnet de identidad|documento de identidad|numero de documento|identity number|national id|id number|numero d identite)\b/, 1],
        [/\bc i\b/, 0.8],
      ],
      neg: null,
    },
    nationality: {
      patterns: [[/\b(nationality|nacionalidad|nationalite)\b/, 1]],
      neg: null,
    },
    // Archivos
    resume: {
      patterns: [[/\b(resume|cv|curriculum|curriculo|curriculum vitae|hoja de vida|lebenslauf)\b/, 1]],
      neg: /\b(cover|carta|lettre|motivation)\b/,
    },
  };

  // Valores de autocomplete del HTML estándar -> tipo propio.
  const AUTOCOMPLETE = {
    "given-name": "first_name",
    "family-name": "last_name",
    name: "full_name",
    email: "email",
    tel: "phone",
    "tel-national": "phone",
    organization: "current_company",
    "organization-title": "current_title",
    "street-address": "address",
    "address-line1": "address",
    "address-level2": "city",
    "address-level1": "state",
    "postal-code": "postal_code",
    country: "country",
    "country-name": "country",
    bday: "birth_date",
    url: "website",
  };

  // Campos que NUNCA se rellenan solos: demográficos, legales y salariales.
  const PROTECTED =
    /\b(gender|genero|sexo|sex|race|ethnic\w*|raza|etnia|veteran|disabilit\w*|discapacidad|sexual|religion|pronouns?|salary|salario|remuneracion|pretension\w*|expectativa salarial|compensation|criminal|antecedentes|visa|sponsor\w*|work authori[sz]ation|autorizacion de trabajo|password|contrasena|ssn|social security)\b/;

  // Pesos por fuente de información.
  const WEIGHTS = { adapter: 100, autocomplete: 100, type: 95, name: 90, id: 85, label: 80, aria: 75, placeholder: 70 };

  JF.dictionary = { FIELD_TYPES, AUTOCOMPLETE, PROTECTED, WEIGHTS };
})();
