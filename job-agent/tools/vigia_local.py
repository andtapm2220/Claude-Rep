"""Vigía DESDE LA PC: baja las páginas de empleo que bloquean a los servidores de la nube.

Por qué: varios sitios bolivianos (bancos estatales, cooperativas, IFD, AGETIC, CAF...) rechazan conexiones desde
servidores extranjeros (ConnectionError, 403, SSL). Desde una conexión boliviana abren sin problema (probado el
08-12-2026: 12 de 13). Es el mismo esquema que tools/facebook_local.py.

Qué hace:
  1. Lee de state/jobs.db (lo sube la nube) las páginas del vigía que fallaron 2+ veces seguidas en la nube.
  2. Las baja con el mismo código del vigía (jobagent/sources/watch.py), con su propia memoria en
     state/vigia_local.db (no se sube), y abre cada convocatoria nueva.
  3. Deja las ofertas en state/vigia_local_jobs.json (formato de web_jobs.json) y la lista de páginas que abrió en
     state/vigia_local.json. La nube deja de intentar esas páginas mientras la PC las haya abierto en los últimos 3 días.
  4. Con --push: commit y push a la rama del agente.

Uso (desde job-agent/):  .venv-vigia\\Scripts\\python.exe tools\\vigia_local.py --push
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
RAMA = "claude/vigilant-archimedes-nvd4mi"
OUT = ROOT / "state/vigia_local_jobs.json"
PAGINAS = ROOT / "state/vigia_local.json"
DIAS_MAX = 30


def git(*args: str) -> str:
    r = subprocess.run(["git", "-C", str(ROOT.parent), *args], capture_output=True, text=True, encoding="utf-8")
    if r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {r.stderr.strip()[:300]}")
    return r.stdout.strip()


def remoto() -> str:
    """En la PC del trabajo git usa otra cuenta sin permiso: se empuja con el token de gh de andtapm2220 si existe."""
    try:
        t = subprocess.run(["gh", "auth", "token", "--user", "andtapm2220"], capture_output=True, text=True).stdout.strip()
    except OSError:
        t = ""
    return f"https://x-access-token:{t}@github.com/andtapm2220/Claude-Rep.git" if t else "origin"


def subir(n: int) -> str:
    git("add", "-f", "job-agent/state/vigia_local_jobs.json", "job-agent/state/vigia_local.json")
    if not git("status", "--porcelain", "job-agent/state/vigia_local_jobs.json", "job-agent/state/vigia_local.json"):
        return "sin cambios que subir"
    git("commit", "-m", f"job-agent: vigía desde la PC ({n} ofertas nuevas)")
    for intento in range(4):
        try:
            git("push", remoto(), RAMA)
            return "subido"
        except RuntimeError:
            if intento == 3:
                raise
            time.sleep(5 * (intento + 1))
            git("pull", "--rebase", "--autostash", "origin", RAMA)
    return "subido"


def a_item(j) -> dict:
    from html import unescape

    return {"theme": "vigia_pc:" + j.source.split(":", 1)[-1], "url": j.url, "title": unescape(j.title), "organization": j.company,
            "location": j.location, "remote": j.remote,
            "posted_date": j.posted_at.date().isoformat() if j.posted_at else "",
            "deadline": j.valid_through.date().isoformat() if j.valid_through else "",
            "description": j.description[:6000], "contact_email": ", ".join(j.apply_emails),
            "visto": date.today().isoformat()}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--push", action="store_true", help="commitear y subir el resultado")
    ap.add_argument("--todas", action="store_true", help="probar todas las páginas del vigía, no solo las que fallan")
    a = ap.parse_args()
    if a.push:
        git("pull", "--rebase", "--autostash", "origin", RAMA)

    import yaml
    from jobagent import directorio
    from jobagent.http import Http
    from jobagent.sources import watch
    from jobagent.store import Store

    profile = yaml.safe_load((ROOT / "config/profile.yaml").read_text(encoding="utf-8"))
    store = Store(ROOT / "state/jobs.db")
    nube = json.loads(store.kv_get("vigia_estado", "{}") or "{}")
    todas = list((profile.get("fuentes", {}).get("vigia", {}) or {}).get("pages", []))
    todas += directorio.watch_pages(directorio.load(ROOT, profile))
    previas = set()
    if PAGINAS.exists():
        previas = set(json.loads(PAGINAS.read_text(encoding="utf-8")).get("paginas", []))
    # las que la nube no logra abrir, más las que ya maneja la PC (la nube ya no las intenta)
    elegidas = [p for p in todas if a.todas or p["url"] in previas or (nube.get(p["url"], {}).get("fallos", 0) >= 2)]
    elegidas = list({p["url"]: p for p in elegidas}.values())
    print(f"{len(elegidas)} páginas a bajar desde la PC")

    db = ROOT / "state/vigia_local.db"
    jobs = watch.fetch({"pages": elegidas, "incluir_directorio": False, "db": str(db)}, profile, Http(), store.is_seen)
    estado = json.loads(Store(db).kv_get("vigia_estado", "{}") or "{}")
    abiertas = sorted(p["url"] for p in elegidas if estado.get(p["url"], {}).get("fallos", 1) == 0)
    for p in elegidas:
        e = estado.get(p["url"], {})
        print(f"  {'OK ' if p['url'] in abiertas else 'NO '} {p.get('name', p['url'])}" + ("" if p["url"] in abiertas else f" ({e.get('error', '?')})"))

    previos = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else []
    corte = (date.today() - timedelta(days=DIAS_MAX)).isoformat()
    por_url = {it["url"]: it for it in previos if it.get("visto", "") >= corte}
    nuevos = [a_item(j) for j in jobs if j.url not in por_url]
    por_url.update({it["url"]: it for it in nuevos})
    OUT.write_text(json.dumps(list(por_url.values()), ensure_ascii=False, indent=1), encoding="utf-8")
    PAGINAS.write_text(json.dumps({"fecha": date.today().isoformat(), "paginas": abiertas}, indent=1), encoding="utf-8")
    print(f"{len(abiertas)}/{len(elegidas)} abiertas; {len(nuevos)} ofertas nuevas")
    if a.push:
        print("git:", subir(len(nuevos)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
