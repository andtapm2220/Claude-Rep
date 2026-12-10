# Tarea diaria del agente de empleo (modo plan de Claude, sin API key)


> **REGLA DE VIGENCIA (obligatoria).** `collect` abre la página real de cada candidata y marca su vigencia como
> ABIERTA, CERRADA o SIN VERIFICAR. Las cerradas se descartan solas, y las publicadas hace más de 60 días
> también, porque son ofertas fantasma.
> - En el informe, **solo se presentan como recomendadas las ofertas ABIERTAS**, siempre con su fecha de cierre.
> - Una oferta SIN VERIFICAR nunca se presenta como recomendada; si se menciona, lleva la advertencia "verificar plazo".
> - Nunca se afirma que una oferta está abierta basándose en un resumen de búsqueda.

Instrucciones que sigue Claude Code en la sesión programada cada mañana. Todo corre dentro del plan de
Claude del usuario: la IA es la propia sesión; el código Python solo hace lo mecánico.

## Datos fijos
- Repo: `/home/user/Claude-Rep`, carpeta `job-agent/`, rama `claude/vigilant-archimedes-nvd4mi`.
- CV (Google Doc, conector Google Drive): id `1iOGErM1n7C9gjhvAAH5i1xZbUj2RKTJB5_q-aB8RcL0`.
- Planilla (conector Google Sheets): id `18mk6iS-QoWXZFO-MEaf9bgmnVXPWoYItaswq4sl03XY`, hoja `Hoja 1`.
- Perfil y preferencias: `job-agent/config/profile.yaml`.

## Pasos
1. **Preparar:** `cd /home/user/Claude-Rep && git pull --ff-only origin claude/vigilant-archimedes-nvd4mi`.
   Luego `cd job-agent && pip install -q -r requirements.txt`.
2. **Leer** el CV desde Drive y `config/profile.yaml`.
3. **Buscar en la web, como en Google.** Primero corre `python -m jobagent rotacion` y busca los empleadores del
   directorio que tocan hoy (embajadas, organismos, mineras, transnacionales), agrupando 4-5 por búsqueda (bancos y SAFI juntos con OR). Después,
   unas 4-6 búsquedas más (en español, inglés y francés) sobre estos temas:
   - consultorías de finanzas públicas, presupuesto o gestión fiscal en Bolivia (BID, Banco Mundial, CAF, FONPLATA,
     ONU, UE/EUROsociAL, GIZ, AFD, Enabel);
   - vacantes de finanzas en organismos internacionales, banca y microfinanzas en La Paz;
   - FP&A o financial analyst remoto para LatAm pagado en USD/EUR;
   - **1 búsqueda internacional** (sede fuera de Bolivia, SIN la palabra Bolivia): puestos de finanzas públicas,
     presupuesto o economista en organismos internacionales y regionales (BM, BID, CAF, FMI, ONU, CEPAL, CAN, FLAR);
   - publicaciones públicas en LinkedIn con convocatorias de finanzas en La Paz.
   - **Inglés diario (pedido de Fernando, 08-12-2026):** 1 búsqueda en inglés de puestos en La Paz o remotos LatAm
     donde el inglés es idioma de trabajo ("finance specialist OR finance manager OR FP&A La Paz Bolivia fluent English"),
     y 1 de innovación / IA / transformación digital en bancos de Bolivia ("banco Bolivia innovación OR inteligencia
     artificial OR transformación digital convocatoria").
   - **Comercialización de minerales (10-12-2026):** 1 búsqueda de trading / cobertura de precios en mineras de Bolivia
     ("Sinchi Wayra OR San Cristóbal OR Santacruz Silver OR Manquiri comercialización OR commodity trader OR hedging
     convocatoria"). Puesto escaso y en inglés: si aparece, súbele el puntaje como finanzas aplicadas.
   - **Facebook NO se busca aquí.** El buscador web no respeta `site:facebook.com` (traía PDFs viejos) y Facebook
     bloquea la nube. Lo hace la PC de Fernando (`tools/facebook_local.py`, tarea local a las 05:50 y 19:50) y deja
     `state/facebook_jobs.json` en el repo; `collect` lo lee solo (fuente `facebook_local`).
   - **Embajadas, organismos, ONG y sedes afuera salen TODOS los días en la rotación**: búscalos todos, agrupando 4-5
     por búsqueda, aunque la lista sea larga.

   Solo cuentan convocatorias concretas y **abiertas** cuya URL apareció en los resultados. Nunca inventes URLs.
   Guárdalas en `state/web_jobs.json` como una lista de objetos con estos campos: `theme`, `url`, `title`,
   `organization`, `location`, `remote`, `posted_date` (AAAA-MM-DD o vacío), `deadline` (AAAA-MM-DD o vacío),
   `description`, `contact_email`.
4. **Recolectar:** `python -m jobagent collect 2>&1 | tail -2` (tarda 5-25 min; el `tail` evita llenar el contexto con el registro). Córrelo SOLO, en segundo plano (`run_in_background`), y espera su aviso de fin sin relanzarlo: puede pasar los 10 min del límite de una orden normal y, si se corta, se pierde todo lo recolectado (09-12-2026). No lo juntes en la misma orden con otra cosa (p. ej. escribir `state/web_jobs.json`). Genera `output/candidatas.md`.
5. **Puntuar:** lee `output/candidatas.md` y evalúa cada `id` contra el CV y el perfil, como reclutador honesto y exigente:
   - 80+ = cumple casi todo y es lo que busca; 60-79 vale la pena; 40-59 parcial; menos de 40 no encaja.
   - **Anclas de calibración** (puntajes reales ya dados; mantén la misma escala):
     - 80: Jefe Nacional de Planificación Financiera y Análisis (FP&A), ETIKA, La Paz. Es el rol buscado y cumple casi todo.
     - 74: Especialista nacional en gestión financiera, BID, La Paz. Finanzas públicas y organismo internacional; pide
       más años de experiencia fiduciaria.
     - 66: Analista de Riesgo de Crédito, IDEPRO, La Paz. Finanzas aplicadas en microfinanzas; es un escalón lateral.
     - 55: Analista de Operaciones, UNFPA. Es un organismo bueno, pero el rol es administrativo y no financiero.
     - 42: Asistente administrativo con presupuestos, fuera de La Paz. Está por debajo del nivel.
     - 25 / descartar: Responsable de Inteligencia de Datos, BCB. Pide licenciatura en Ingeniería de Sistemas
       (requisito eliminatorio) y Fernando es Ingeniero Financiero; la maestría no lo salva.
   - La sección "Descartadas por título" de `candidatas.md` ya la filtró el código: no la puntúes.
   - Las de bandera `cambio_pagina` son renglones nuevos de una página de empleo, no una oferta armada. Si no
     describen una vacante concreta (cargo y forma de postular), van como `descartar` en una línea, sin buscar más.
   - Bandera `republicada:Nx desde <fecha>`: el mismo cargo de la misma organización ya apareció antes con otro enlace.
     Si trae `puntaje anterior`, úsalo de referencia y no la analices de cero (salvo que el texto cambie). En `reasons`
     anota "republicada N veces desde <fecha>": cuesta llenarla (más margen para negociar) o es fantasma.
   - **Lo que Fernando decidió:** antes de puntuar, lee la columna P ("Decisión") de la planilla (rango `Hoja 1!E:P`)
     y ajusta el criterio. Lo marcado `postulé` o `entrevista` indica qué valora; lo marcado `no me interesa` indica qué
     bajar. Si coincide con una oferta nueva, súbela o bájala hasta 10 puntos y dilo en `reasons` o en `gaps`.
   - Banderas `ingles_trabajo`, `frances`, `pide_maestria`, `innovacion_ia` (las pone el código): son lo que Fernando
     prioriza. Si el puesto encaja, súbelo hasta 8 puntos y anota en `reasons` "inglés diario" / "pide maestría" /
     "innovación-IA". Si la bandera es relleno del aviso (p. ej. "se valora inglés"), no subas nada.
   - Licitaciones para empresas, eventos o puestos operativos van como `descartar`.
   - `red_flags` lista señales de estafa u oferta fantasma.

   Escribe `state/scores.json` como una lista de objetos con estos campos: `id`, `score`, `verdict`
   (postular_ya | vale_la_pena | parcial | descartar), `reasons` (lista), `gaps` (lista), `red_flags` (lista),
   `summary` (1-2 frases en español).
6. **Publicar:** `python -m jobagent publish`. Genera `output/ofertas_<fecha>.md` y `output/sheet_rows.json`.
7. **Planilla:** antes de agregar, lee la columna N (URL) de la planilla (`Hoja 1!N:N`) y quita de las filas las que ya estén (misma URL, o mismo código de convocatoria y organización, p. ej. "ON - 334 - 2026" de Banco Unión); luego agrega las filas de `output/sheet_rows.json` a la planilla con `append_values` (rango `Hoja 1!A1`).
8. **Informe en la sesión (corto, sin extras):** solo la mejor oferta recomendada, ABIERTA, con cargo, organización,
   puntaje, fecha de cierre y enlace, más el enlace a la planilla: https://docs.google.com/spreadsheets/d/18mk6iS-QoWXZFO-MEaf9bgmnVXPWoYItaswq4sl03XY
   No escribas borradores de email, cartas, checklists ni comentarios sobre las demás.
   Si no hay recomendadas: "Sin recomendadas hoy" + enlace a la planilla.
   **Pituto (si la mejor tiene 70 o más):** haz 1-2 búsquedas web de perfiles públicos (LinkedIn) de gente del área
   de finanzas o de RRHH de esa organización en La Paz, y agrega UNA línea "Pituto: <nombre> (<cargo>), <nombre>
   (<cargo>)" con 1-3 nombres que aparezcan en los resultados. Nunca inventes nombres; si no aparece nadie, omite la línea.
   Los referidos rinden ~8 veces más que postular por portal, por eso esta línea sí va.
9. **Avisar:** notificación al celular (PushNotification), una línea: la mejor oferta y su cierre. Solo si hay recomendada.
10. **Guardar memoria:** ejecuta `git add -f state/jobs.db`, luego
    `git commit -m "job-agent: estado <fecha>"` y `git push origin claude/vigilant-archimedes-nvd4mi`,
    reintentando si falla la red.
11. **Solo los lunes, pituto:** busca señales de contratación de las últimas semanas (proyectos nuevos del BID, BM, CAF,
    FONPLATA o cooperación con Bolivia). Agrega al informe una sola línea con las 3 organizaciones más prometedoras.
    Sin mensajes ni borradores.

Si una fuente falla, sigue con las demás (no hace falta mencionarlo). Si no hay recomendadas, dilo en una línea
y no envíes notificación.
