"""Vigía DESDE LA PC: baja las páginas de empleo marcadas `solo_pc: si` en el directorio.

Por qué: algunos sitios bolivianos (CAF, AGETIC, cooperativas, IFD...) rechazan conexiones desde servidores
extranjeros, incluida la nube de las rutinas. Desde una conexión boliviana abren (probado el 08-12-2026).

Qué hace:
  1. Baja esas páginas con el mismo código del vigía (jobagent/sources/watch.py) y abre cada convocatoria nueva.
     Su memoria va en state/vigia_pc.db (local, no se sube).
  2. Deja el resultado en state/vigia_pc_<nombre-de-la-PC>.json ({"fecha", "abiertas", "ofertas"}). Un archivo por
     PC: la laptop y la del trabajo no se pisan. La corrida diaria de la nube lee todos.
  3. Con --push: commit y push a la rama del agente.

Lo corre tools/vigia_pc.ps1 (tarea programada que instala tools/instalar_vigia_pc.ps1).
"""
from __future__ import annotations

import argparse
import json
import re
import socket
import subprocess
import sys
import time
from datetime import date, timedelta
from html import unescape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
RAMA = "claude/vigilant-archimedes-nvd4mi"
PC = re.sub(r"[^a-z0-9]+", "-", socket.gethostname().lower()).strip("-") or "pc"
OUT = ROOT / f"state/vigia_pc_{PC}.json"
REL = f"job-agent/state/vigia_pc_{PC}.json"
DIAS_MAX = 30


def git(*args: str) -> str:
    r = subprocess.run(["git", "-C", str(ROOT.parent), *args], capture_output=True, text=True, encoding="utf-8")
    if r.returncode != 0:
        # El push puede llevar el token en la URL (x-access-token:TOKEN@): nunca debe llegar al registro
        msg = re.sub(r"(x-access-token:)[^@\s]+@", r"\1***@", f"git {' '.join(args)}: {r.stderr.strip()[:300]}")
        raise RuntimeError(msg)
    return r.stdout.strip()


def remoto() -> str:
    """En la PC del trabajo git usa otra cuenta sin permiso: si gh tiene la cuenta andtapm2220, se empuja con su token."""
    try:
        t = subprocess.run(["gh", "auth", "token", "--user", "andtapm2220"], capture_output=True, text=True).stdout.strip()
    except OSError:
        t = ""
    return f"https://x-access-token:{t}@github.com/andtapm2220/Claude-Rep.git" if t else "origin"


def subir(n: int) -> str:
    git("add", "-f", REL)
    if not git("status", "--porcelain", REL):
        return "sin cambios que subir"
    git("commit", "-m", f"job-agent: vigía desde la PC {PC} ({n} ofertas nuevas)")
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
    tema = "vigia_pc:" if j.source.startswith("vigia:") else "portal_pc:"  # un portal compite como portal
    return {"theme": tema + j.source.split(":", 1)[-1], "url": j.url, "title": unescape(j.title),
            "organization": j.company, "location": j.location, "remote": j.remote,
            "posted_date": j.posted_at.date().isoformat() if j.posted_at else "",
            "deadline": j.valid_through.date().isoformat() if j.valid_through else "",
            "description": j.description[:6000], "contact_email": ", ".join(j.apply_emails),
            "flags": [f for f in j.flags if f in ("listado_vigente", "empresa_verificada_portal")], "visto": date.today().isoformat()}


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--push", action="store_true", help="commitear y subir el resultado")
    a = ap.parse_args()
    if a.push:
        git("pull", "--rebase", "--autostash", "origin", RAMA)

    import yaml
    from jobagent import directorio
    from jobagent.http import Http
    from jobagent.sources import all_fetchers, watch
    from jobagent.store import Store

    profile = yaml.safe_load((ROOT / "config/profile.yaml").read_text(encoding="utf-8"))
    pages = directorio.watch_pages(directorio.load(ROOT, profile), solo_pc=True)
    print(f"{date.today()} PC {PC}: {len(pages)} páginas marcadas solo_pc")
    db = ROOT / "state/vigia_pc.db"
    jobs = watch.fetch({"pages": pages, "incluir_directorio": False, "db": str(db)}, profile, Http(),
                       Store(ROOT / "state/jobs.db").is_seen)
    estado = json.loads(Store(db).kv_get("vigia_estado", "{}") or "{}")
    abiertas = sorted(p["url"] for p in pages if estado.get(p["url"], {}).get("fallos", 1) == 0)
    for p in pages:
        ok = p["url"] in abiertas
        print(f"  {'OK' if ok else 'NO'}  {p['name']}" + ("" if ok else f" ({estado.get(p['url'], {}).get('error', '?')})"))

    previo = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    corte = (date.today() - timedelta(days=DIAS_MAX)).isoformat()
    por_url = {it["url"]: it for it in previo.get("ofertas", []) if it.get("visto", "") >= corte}
    # Portales que la nube no logra leer (fuentes.<nombre>.solo_pc en profile.yaml)
    visto = Store(ROOT / "state/jobs.db").is_seen
    for nombre, fetch in all_fetchers().items():
        src = (profile.get("fuentes") or {}).get(nombre, {})
        if not (src.get("enabled") and src.get("solo_pc")):
            continue
        try:  # lo ya subido no se vuelve a bajar cada 2 horas
            del_portal = fetch(src, profile, Http(), lambda u: u in por_url or visto(u))
            print(f"  {nombre}: {len(del_portal)} ofertas nuevas")
            jobs += del_portal
        except Exception as e:  # noqa: BLE001 — un portal caído no frena el vigía
            print(f"  NO  {nombre} ({type(e).__name__}: {e})")
    nuevos = [a_item(j) for j in jobs if j.url not in por_url]
    por_url.update({it["url"]: it for it in nuevos})
    if abiertas:  # si no abrió ninguna (sin internet), no se marca la PC como activa: la nube sigue buscando en la web
        OUT.write_text(json.dumps({"fecha": date.today().isoformat(), "abiertas": abiertas,
                                   "ofertas": list(por_url.values())}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(abiertas)}/{len(pages)} abiertas; {len(nuevos)} ofertas nuevas")
    if a.push and abiertas:
        print("git:", subir(len(nuevos)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
