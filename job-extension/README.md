# job-extension: autocompletar postulaciones (sin IA)

Extensión de Chrome (Manifest V3) que rellena formularios de postulación con tu perfil usando
**reglas y un diccionario** (español, inglés y francés). No usa ningún modelo de IA ni servidor:
tus datos se quedan en `chrome.storage.local` de tu navegador.

**Nunca envía el formulario ni hace clic en botones.** Tú revisas y envías.

## Cómo funciona
1. `scan.js` encuentra los campos (también dentro de Shadow DOM abierto e iframes).
2. `classifier.js` puntúa cada campo según `autocomplete`, `type`, `name`, `id`, etiqueta, `aria-label` y
   `placeholder`. Si el mejor puntaje es bajo (<60) o hay empate con otro tipo (<10 de ventaja), **lo deja vacío**.
3. `adapters.js` fuerza el tipo en ATS conocidos (Greenhouse, Lever, Workday, Ashby).
4. `filler.js` escribe los valores (compatible con React), elige opciones de listas, da formato a fechas
   y adjunta tu CV.

**Protegidos (nunca se rellenan):** género, raza, discapacidad, veterano, salario o pretensión salarial,
autorización de trabajo/visa, contraseñas. Tampoco toca campos que ya tienen valor ni cartas de presentación.

## Instalar en Chrome
1. `chrome://extensions` → activa "Modo desarrollador" → "Cargar descomprimida" → elige esta carpeta.
2. Abre el icono de la extensión → "Mi perfil": pega tu JSON (parte de `profile.example.json`) y guarda.
   Sube tu CV en PDF con el selector. Tu perfil real **no va al repo** (`*.local.json` está ignorado).
3. En una página de postulación: botón "Rellenar esta página" o `Alt+Shift+F`.

## Pruebas
```bash
cd job-extension
npm test        # 9 pruebas del clasificador + e2e con formularios de ejemplo + extensión real cargada
```
Requiere Node 20+ y `playwright` con Chromium instalado.

## Lo que falta verificar (importante)
- **Los adaptadores y los formularios de ejemplo están escritos de memoria**, no copiados de sitios reales.
  El motor genérico sí pasa las mismas pruebas sin adaptadores, pero hay que probar con postulaciones reales
  (sin enviar) y ajustar `src/adapters.js` y `src/dictionary.js` con lo que falle.
- Guardar el HTML de cada formulario real que falle en `tests/fixtures/` y agregar su prueba.
- Un campo suelto "Nombre" se toma como nombre de pila; si el formulario lo usa como nombre completo, habrá que ajustarlo.
- Campos tipo combobox/autocompletado (ubicación en Greenhouse, listas personalizadas de Workday) pueden no rellenarse.
- No cubre preguntas abiertas, casillas ni botones de opción (a propósito, por ser respuestas con peso legal o personal).
