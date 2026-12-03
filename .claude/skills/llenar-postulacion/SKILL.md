---
name: llenar-postulacion
description: Rellena un formulario de postulación de empleo abierto en Chrome (o por URL) con los datos reales del CV de Fernando, contesta las preguntas abiertas con criterio y se detiene antes de enviar. Usar solo cuando el usuario escribe /llenar-postulacion.
disable-model-invocation: true
argument-hint: "[URL de la postulación] [cargo, opcional]"
---

# Llenar una postulación (sin enviar)

Objetivo: dejar el formulario completo y revisado, **sin enviarlo**. Fernando revisa y envía.
Respuestas cortas en español; no narres pasos rutinarios.

## 1. Datos permitidos (no inventar nada)
Fuentes, en este orden:
1. `perfil.local.md` en esta carpeta, si existe (datos que el CV no trae: cédula, fecha de nacimiento, dirección, etc.). Plantilla en `perfil.example.md`.
2. El CV: Google Doc id `1iOGErM1n7C9gjhvAAH5i1xZbUj2RKTJB5_q-aB8RcL0` (conector Google Drive) o, si no hay conector, `job-agent/config/cv.local.md`. Si el usuario indica otra versión (p. ej. un PDF adaptado a un cargo), esa manda.
3. Si falta un dato, **pregúntalo**; nunca lo supongas.

Reglas de honestidad:
- Solo experiencia, cifras, herramientas y estudios que estén en el CV o en `perfil.local.md`. Para el cargo, enfatiza lo que sí encaja, pero no agregues lo que no hay (por ejemplo SQL o años de experiencia que no figuren).
- Idioma de cada respuesta = idioma del formulario (español, inglés o francés).

## 2. Flujo
1. Si la extensión "Autocompletar postulaciones" está instalada, pide a Fernando que pulse `Alt+Shift+F` antes (rellena lo mecánico gratis). Si no, sigue igual.
2. Con las herramientas de Claude in Chrome (lee antes la skill `chrome-browser`; carga las herramientas con una sola búsqueda), abre la URL o trabaja en la pestaña indicada. Si esas herramientas no están disponibles, dilo y entrega las respuestas como texto listo para copiar.
3. Lee el formulario completo (todas las secciones y pasos) antes de escribir.
4. Rellena campo por campo con los datos de la sección 1. No pises lo que ya está bien puesto.
5. **Preguntas abiertas** ("¿por qué quieres trabajar aquí?", logros, motivación): redacta 3 a 6 líneas en primera persona, concretas, basadas en el CV y en lo que pide el aviso. Márcalas como "revisar".
6. Archivos: si el navegador no deja adjuntar solo, pide a Fernando que adjunte el PDF indicado.
7. Para antes de enviar. **No pulses** "Enviar", "Postular", "Submit", "Apply" ni confirmaciones finales.

## 3. Nunca responder solo (preguntar o dejar en blanco)
Género, sexo, raza o etnia, discapacidad, veterano, orientación, religión, pretensión o expectativa salarial, autorización de trabajo o visa, antecedentes penales, parentesco con empleados, declaraciones juradas y casillas de aceptación legal o de privacidad. Si el formulario las exige, dilo y pregunta.

## 4. Cierre (informe corto)
- Cuántos campos se llenaron y en qué pasos.
- Lista de lo que queda para Fernando: campos en blanco con el motivo, preguntas abiertas a revisar, archivos por adjuntar.
- Una línea final: "No envié nada."
