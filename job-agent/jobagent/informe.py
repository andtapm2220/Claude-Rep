"""Informe semanal de una página, sin IA (lo corre la tarea del domingo: `python -m jobagent informe`).

Todo sale de state/jobs.db, config/convocatorias_anuales.yaml y la API pública de proyectos del Banco Mundial.
Cada cifra es conteo propio sobre lo que el agente vio; las "probabilidades" son reglas fijas (supuestos), no IA.
"""
from __future__ import annotations

import json
import logging
import sqlite3
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

from .filters import empresas_objetivo, es_objetivo
from .models import norm

log = logging.getLogger(__name__)
_WB = ("https://search.worldbank.org/api/v2/projects?format=json&countrycode_exact=BO&rows=15"
       "&fl=id,project_name,boardapprovaldate,totalamt,status,url")
# los recién aprobados y, aparte, los "en preparación" (no tienen fecha de aprobación y no salen al ordenar por ella)
WB = (_WB + "&sort=boardapprovaldate&order=desc", _WB + "&status_exact=Pipeline")
ANONIMAS = ("", "confidential", "empresa confidencial", "confidencial", "importante empresa", "empresa lider")


def _filas(db_path: Path) -> list[dict]:
    db = sqlite3.connect(str(db_path))
    out = []
    for first_seen, score, data in db.execute("SELECT first_seen, score, data FROM jobs"):
        try:
            d = json.loads(data or "{}")
        except ValueError:
            continue
        d["first_seen"], d["score"] = first_seen or "", score
        out.append(d)
    return out


def _fecha(s: str) -> datetime | None:
    try:
        dt = datetime.fromisoformat((s or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def proyectos_bm(http_get=None, hoy: datetime | None = None) -> list[dict]:
    """Proyectos del Banco Mundial en Bolivia en preparación o aprobados en los últimos 12 meses."""
    hoy = hoy or datetime.now(timezone.utc)
    try:
        if http_get is None:
            import requests

            http_get = lambda u: requests.get(u, timeout=30).json()
        proyectos = {}
        for url in WB:
            proyectos.update((http_get(url).get("projects") or {}))
    except Exception as e:  # sin red o API caída: el informe sale igual, con la sección marcada
        log.warning("Banco Mundial: %s", e)
        return [{"error": str(e)[:120]}]
    out = []
    for p in sorted(proyectos.values(), key=lambda p: p.get("status") != "Pipeline"):
        ap = _fecha(p.get("boardapprovaldate", ""))
        if p.get("status") == "Pipeline" or (ap and (hoy - ap).days <= 365):
            out.append(p)
    return out


def generar(root: Path, profile: dict, hoy: datetime | None = None, http_get=None) -> str:
    hoy = hoy or datetime.now(timezone.utc)
    minimo = int(profile.get("agente", {}).get("puntaje_minimo", 65))
    objs = empresas_objetivo(profile)
    filas = _filas(root / "state/jobs.db")
    for d in filas:
        d["_vista"] = _fecha(d["first_seen"])
    sem = [d for d in filas if d["_vista"] and (hoy - d["_vista"]).days < 7]
    previas = [d for d in filas if d["_vista"] and 7 <= (hoy - d["_vista"]).days < 28]  # 3 semanas anteriores

    L = [f"# Informe semanal — {hoy:%d-%m-%Y}", "",
         "_Conteos propios sobre lo que vio el agente (dato); las tendencias y probabilidades son reglas fijas (supuesto)._", ""]

    # 1. Mercado
    puntuadas = [d for d in sem if d["score"] is not None]
    L += ["## 1. Qué se movió", "",
          f"- Ofertas nuevas vistas: **{len(sem)}** (promedio de las 3 semanas previas: {len(previas) / 3:.0f}). "
          f"Evaluadas: {len(puntuadas)}; recomendables (≥{minimo}): {sum(d['score'] >= minimo for d in puntuadas)}."]
    c_sem = Counter(d.get("company", "").strip() for d in sem if norm(d.get("company", "")) not in ANONIMAS)
    c_prev = Counter(d.get("company", "").strip() for d in previas if norm(d.get("company", "")) not in ANONIMAS)
    nuevas = [(c, n) for c, n in c_sem.most_common() if n >= 3 and c_prev[c] == 0]
    suben = [(c, n) for c, n in c_sem.most_common() if n >= 3 and c_prev[c] and n >= 2 * c_prev[c] / 3 + 2]
    if nuevas:
        L.append("- Empresas que **empezaron a contratar** (≥3 esta semana, 0 en las 3 previas): "
                 + ", ".join(f"{c} ({n})" for c, n in nuevas[:6]))
    if suben:
        L.append("- Empresas que **aceleran**: " + ", ".join(f"{c} ({n} vs {c_prev[c] / 3:.1f}/sem)" for c, n in suben[:6]))
    L.append("- Más activas esta semana: " + ", ".join(f"{c} ({n})" for c, n in c_sem.most_common(6)))
    L.append("")

    # 2. Mejores ofertas
    top = sorted((d for d in puntuadas if d["score"] >= minimo - 5), key=lambda d: -d["score"])[:6]
    L += ["## 2. Mejores ofertas de la semana", ""]
    L += [f"- **{d['score']}** {d.get('title', '')[:70]} — {d.get('company', '')}"
          f"{' · cierra ' + d['valid_through'][:10] if d.get('valid_through') else ''} · {d.get('url', '')}" for d in top] \
        or ["- Ninguna sobre el mínimo."]
    L.append("")

    # 3. Empresa a apuntar
    L += ["## 3. Empresa objetivo para esta semana", ""]
    act: dict[str, list[dict]] = {}
    for d in filas:
        if d["_vista"] and (hoy - d["_vista"]).days < 30:
            n = es_objetivo(d.get("company", ""), objs)
            if n:
                act.setdefault(n, []).append(d)
    if act:
        def peso(item):
            n, ds = item
            recientes = sum((hoy - d["_vista"]).days < 7 for d in ds)
            return (recientes * 2 + len(ds), max((d["score"] or 0) for d in ds))
        ranking = sorted(act.items(), key=peso, reverse=True)
        n, ds = ranking[0]
        mejor = max(ds, key=lambda d: d["score"] or 0)
        L.append(f"- **{n}**: {len(ds)} ofertas en 30 días ({sum((hoy - d['_vista']).days < 7 for d in ds)} esta semana). "
                 f"Su mejor calce: {mejor.get('title', '')[:60]} ({mejor['score'] if mejor['score'] is not None else 'sin puntuar'}). "
                 "Está contratando ahora: es la semana para escribirle a su área de talento o a alguien del equipo de finanzas.")
        L.append("- Le siguen: " + ", ".join(f"{k} ({len(v)})" for k, v in ranking[1:6]))
        quietas = [k for k, _ in objs if k not in act]
        if quietas:
            L.append(f"- Sin ofertas vistas en 30 días: {', '.join(quietas[:12])}{'…' if len(quietas) > 12 else ''}")
    else:
        L.append("- Ninguna empresa objetivo publicó en los últimos 30 días.")
    L += ["- Con quién: la lista de contactos quedó para después; cuando exista se cruza aquí.", ""]

    # 4. Cierres próximos
    L += ["## 4. Cierran en los próximos 14 días (puntaje ≥ 50)", ""]
    cierres = []
    for d in filas:
        vt = _fecha(d.get("valid_through", ""))
        if vt and 0 <= (vt - hoy).days <= 14 and (d["score"] or 0) >= 50:
            cierres.append((vt, d))
    cierres.sort(key=lambda x: x[0])
    L += [f"- {vt:%d-%m} · **{d['score']}** {d.get('title', '')[:60]} — {d.get('company', '')} · {d.get('url', '')}"
          for vt, d in cierres[:10]] or ["- Ninguna."]
    L.append("")

    # 5. Señales tempranas
    L += ["## 5. Señales tempranas", ""]
    proys = proyectos_bm(http_get, hoy)
    if proys and "error" in proys[0]:
        L.append(f"- Banco Mundial: no se pudo consultar ({proys[0]['error']}).")
    elif proys:
        L.append("- Proyectos del Banco Mundial en Bolivia (preparación o aprobados hace < 12 meses). Regla: un proyecto "
                 "nuevo suele abrir consultorías para su unidad ejecutora (finanzas, adquisiciones, M&E) en 3-9 meses "
                 "después de aprobado; probabilidad **alta** si está en preparación o aprobado hace < 6 meses, **media** si no.")
        for p in proys[:6]:
            ap = _fecha(p.get("boardapprovaldate", ""))
            prob = "alta" if p.get("status") == "Pipeline" or (ap and (hoy - ap).days <= 180) else "media"
            L.append(f"  - [{prob}] {p.get('project_name', '')[:80]} ({p.get('status', '')}"
                     f"{', aprobado ' + ap.strftime('%m-%Y') if ap else ''}; USD {p.get('totalamt', '?')}) {p.get('url', '')}")
    else:
        L.append("- Banco Mundial: ningún proyecto nuevo ni en preparación para Bolivia.")
    L.append("")

    # 6. Convocatorias anuales
    L += ["## 6. Programas anuales (ventanas)", ""]
    try:
        progs = yaml.safe_load((root / "config/convocatorias_anuales.yaml").read_text(encoding="utf-8")) or []
    except OSError:
        progs = []
    L += [f"- {p.get('programa', '')}: {p.get('ventana', '')}" for p in progs if p.get("ajuste") == "alta"] or ["- Sin datos."]
    L.append("")
    return "\n".join(L)
