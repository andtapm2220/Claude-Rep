"""Directorio de empleadores (embajadas, organismos, mineras, transnacionales).

- Los que tienen `empleo_url` los revisa el vigía a diario.
- Los que tienen `cubierto_por` ya llegan por otra fuente diaria (p. ej. Impactpool) y no se buscan aparte.
- El resto entra en una rotación: alta cada 2 días (el domingo se busca todo), media cada 3 días, baja cada 7, mensual cada 30.
- `listado_vigente: si`: el sitio solo muestra convocatorias abiertas; no se descartan por fecha de publicación vieja.
- `solo_pc: si`: el sitio rechaza servidores extranjeros; la baja la PC de Fernando (tools/vigia_pc.py). Si ninguna PC
  la abrió en los últimos 3 días, vuelve a la rotación de búsqueda web.
- Excepción (08-12-2026, pedido de Fernando: "todas las ofertas de prestigio"): embajadas, organismos internacionales,
  ONG y sedes afuera se buscan TODOS los días, sea cual sea su prioridad (salvo las de prioridad mensual).
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

import yaml

CADA = {"alta": 2, "media": 3, "baja": 7, "mensual": 30}
PRESTIGIO = ("embajadas", "organismos_internacionales", "ong_think_tanks_academia", "internacional_sede_afuera")


def pc_activa(root: Path, dias: int = 3) -> bool:
    """¿Alguna PC de Fernando subió el vigía local (state/vigia_pc_*.json) en los últimos `dias` días?"""
    import json
    from datetime import timedelta

    corte = (date.today() - timedelta(days=dias)).isoformat()
    for p in (root / "state").glob("vigia_pc_*.json"):
        try:
            if json.loads(p.read_text(encoding="utf-8")).get("fecha", "") >= corte:
                return True
        except (OSError, ValueError):
            continue
    return False


def load(root: Path, profile: dict) -> list[dict]:
    paths = profile.get("directorio", "config/directorio.yaml")
    pc = pc_activa(root)
    out = []
    for p in [paths] if isinstance(paths, str) else paths:  # uno o varios archivos de directorio
        path = root / p
        if not path.exists():
            continue
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        for categoria, items in data.items():
            for it in items or []:
                out.append({**it, "categoria": categoria, "prioridad": it.get("prioridad", "media"), "_pc": pc})
    return out


def watch_pages(entries: list[dict], solo_pc: bool = False) -> list[dict]:
    """Páginas que vigila la nube (solo_pc=False) o la PC de Fernando (solo_pc=True)."""
    return [{"name": e["nombre"], "url": e["empleo_url"], "org": e.get("org", e["nombre"]), "max_new": e.get("max_new", 10),
             "tipo": e.get("tipo"), "link_pattern": e.get("link_pattern"),
             "listado_vigente": bool(e.get("listado_vigente"))}
            for e in entries if e.get("empleo_url") and bool(e.get("solo_pc")) == solo_pc]


def _pendiente(e: dict) -> bool:
    """Sin página vigilable hoy: sin empleo_url, o solo_pc y ninguna PC la bajó hace poco."""
    sin_pagina = not e.get("empleo_url") or (e.get("solo_pc") and not e.get("_pc"))
    return sin_pagina and not e.get("cubierto_por")


def rotation(entries: list[dict], today: date | None = None) -> list[dict]:
    """Empleadores sin página vigilable que toca buscar hoy (determinista por fecha)."""
    today = today or date.today()
    pending = [e for e in entries if _pendiente(e)]
    picked = []
    for prio, every in CADA.items():
        tier = sorted((e for e in pending if e["prioridad"] == prio), key=lambda e: e["nombre"])
        picked += [e for i, e in enumerate(tier)
                   if (e["categoria"] in PRESTIGIO and prio != "mensual") or i % every == today.toordinal() % every]
    return picked


def everyone(entries: list[dict]) -> list[dict]:
    """Todo el directorio sin página vigilable ni agregador (corrida profunda), alta primero."""
    order = {"alta": 0, "media": 1, "baja": 2, "mensual": 3}
    pending = [e for e in entries if _pendiente(e)]
    return sorted(pending, key=lambda e: (order.get(e["prioridad"], 9), e["nombre"]))


def rotation_markdown(picked: list[dict], today: date | None = None) -> str:
    today = today or date.today()
    lines = [f"# Rotación de empleadores para hoy ({today})",
             f"{len(picked)} empleadores sin página de empleo vigilable. Busca convocatorias ABIERTAS de cada uno "
             "(agrupa 4-5 por búsqueda; los bancos y SAFI se pueden juntar en una sola con OR, p. ej. \"<empresa> Bolivia convocatoria OR vacante OR empleo 2026\"). "
             "Si un empleador ya no opera en Bolivia, anótalo en el informe para sacarlo del directorio.\n"]
    for cat in sorted({e["categoria"] for e in picked}):
        lines.append(f"## {cat}")
        if cat.startswith("internacional"):
            lines.append("Sede FUERA de Bolivia: busca SIN la palabra Bolivia (p. ej. \"<organismo> vacancies OR convocatoria "
                         "OR vacantes 2026 finance OR economist OR budget\"), y si tiene `empleo_url` ábrela. Sirven "
                         "puestos internacionales, de jóvenes profesionales y pasantías pagadas.")
        for e in (x for x in picked if x["categoria"] == cat):
            extra = f" — {e['nota']}" if e.get("nota") else ""
            ver = "" if e.get("verificado") == "si" or cat.startswith("internacional") else " (verificar que opere en Bolivia)"
            lines.append(f"- {e['nombre']} [{e['prioridad']}]{ver}{extra}")
    return "\n".join(lines) + "\n"
