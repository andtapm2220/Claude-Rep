"""Busca convocatorias en Facebook DESDE LA PC de Fernando y las deja en state/facebook_jobs.json para la nube.

Por qué en la PC: Facebook bloquea las IP de servidores en la nube (probado el 08-12-2026: ProfileNotFound y
RateLimitExceeded), pero responde sin iniciar sesión desde una conexión de casa.

Qué hace:
  1. Lee config/facebook.yaml (búsquedas, páginas, palabras de oferta).
  2. Con facebook-gql-scraper, sin sesión, trae posts públicos recientes y se queda con los que parecen ofertas.
  3. Los mezcla con los que ya había en state/facebook_jobs.json (los de más de `dias_max` días se borran).
  4. Con --push: hace commit y push a la rama del agente, para que la corrida de la nube los puntúe.

Uso (desde job-agent/):
  .venv-fb\\Scripts\\python.exe tools\\facebook_local.py            # solo genera el archivo
  .venv-fb\\Scripts\\python.exe tools\\facebook_local.py --push     # genera, commitea y sube

Nunca usa la cuenta de Fernando ni guarda cookies.
"""
from __future__ import annotations

import argparse
import itertools
import json
import re
import subprocess
import sys
import threading
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]          # job-agent/
OUT = ROOT / "state" / "facebook_jobs.json"
RAMA = "claude/vigilant-archimedes-nvd4mi"


_CARGOS = ["Analista", "Especialista", "Consultor", "Consultora", "Oficial", "Asistente", "Jefe", "Jefa", "Gerente",
           "Coordinador", "Coordinadora", "Responsable", "Auditor", "Contador", "Director", "Directora", "Asociado",
           "Asociada", "Administrador", "Administradora", "Encargado", "Encargada", "Ejecutivo", "Ejecutiva", "Técnico",
           "Técnica", "Supervisor", "Financial", "Finance", "Budget", "Program", "Project"]
# Con mayúscula inicial o todo en mayúsculas: "oficial de la Embajada" o "profesional, organizado" no son cargos
CARGO = re.compile(r"\b(?:" + "|".join(f"{c}|{c.upper()}" for c in _CARGOS) + r")\b[^.!?\n#\U0001F300-\U0001FAFF\u2190-\u27BF]{3,90}")


def norm(s: str) -> str:
    return unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()


def a_item(post, fuente: str, palabras: list[str], desde: datetime) -> dict | None:
    """Convierte un post en el formato de web_jobs.json, o None si no es una oferta reciente."""
    texto = " ".join((getattr(post, "text", "") or "").split())
    url = getattr(post, "url", "") or ""
    ts = getattr(post, "creation_time", None)
    if not texto or not url.startswith("http") or not ts:
        return None  # sin texto (aviso solo en imagen) o sin fecha: no se puede evaluar
    fecha = datetime.fromtimestamp(int(ts), timezone.utc)
    if fecha < desde:
        return None
    t = norm(texto)
    if not any(p in t for p in palabras):
        return None
    try:
        autor = getattr(getattr(post, "owner", None), "display_name", "") or ""
    except Exception:
        autor = ""
    primera = re.split(r"(?<=[.!?])\s|\s[|•]\s", texto, maxsplit=1)[0]
    # Muchos posts empiezan con "📢 Oportunidad laboral" y el cargo va después: si nombra un cargo, ese es el título
    cargo = CARGO.search(texto)
    if cargo and (len(primera) < 25 or not CARGO.search(primera)):
        primera = cargo.group(0).strip(" :-–")
    lugar = "La Paz, Bolivia" if "la paz" in t or "el alto" in t else "Bolivia"
    return {
        "theme": "facebook", "url": url.replace("web.facebook.com", "www.facebook.com"),
        "title": primera[:160], "organization": autor, "location": lugar, "remote": "remoto" in t,
        "posted_date": fecha.date().isoformat(), "deadline": "", "description": texto[:4000],
        "contact_email": "", "encontrado_por": fuente,
    }


# Reporte con una línea por oferta (grupo Economistas Bolivia):
# "⚪ CARGO [NUEVA] (Organización · Lugar · vía X · publicado 8-dic · cierra 23-dic (3 días)): https://..."
LINEA = re.compile(r"[🔴🟠🟡🟢⚪]\s*([^🔴🟠🟡🟢⚪]{4,220}?)\s*\(([^()·]+(?:\([^()]*\)[^()·]*)?·[^🔴🟠🟡🟢⚪]*?)\):\s*(https?://\S+)")
MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]


def separar_reporte(texto: str, fecha: datetime, fuente: str) -> list[dict]:
    """Una oferta por cada línea del reporte, con su enlace directo. Lista vacía si el post no es un reporte."""
    out = []
    for cargo, datos, url in LINEA.findall(" ".join(texto.split())):
        partes = [p.strip() for p in datos.split(" · ")]
        lugar = partes[1] if len(partes) > 1 else ""
        m = re.search(r"cierra (\d{1,2})-([a-z]{3})", datos)
        cierre = ""
        if m and m.group(2) in MESES:
            mes = MESES.index(m.group(2)) + 1
            cierre = f"{fecha.year + (mes < fecha.month)}-{mes:02d}-{int(m.group(1)):02d}"
        li = re.search(r"linkedin\.com/jobs/view/\S*?(\d{8,})", url)  # mismo formato que la fuente LinkedIn: no se repite
        out.append({
            "theme": "facebook", "url": f"https://www.linkedin.com/jobs/view/{li.group(1)}" if li else url,
            "title": cargo.replace("[NUEVA]", "").strip()[:160], "organization": partes[0], "location": lugar,
            "remote": "remot" in norm(cargo + lugar), "posted_date": fecha.date().isoformat(), "deadline": cierre,
            "description": f"{cargo} ({datos})", "contact_email": "", "encontrado_por": fuente, "completar": True,
        })
    return out if len(out) >= 3 else []


def a_items(post, fuente: str, palabras: list[str], desde: datetime) -> list[dict]:
    ts = getattr(post, "creation_time", None)
    if ts and datetime.fromtimestamp(int(ts), timezone.utc) >= desde:
        varias = separar_reporte(getattr(post, "text", "") or "", datetime.fromtimestamp(int(ts), timezone.utc), fuente)
        if varias:
            return varias
    it = a_item(post, fuente, palabras, desde)
    return [it] if it else []


def con_limite(fn, seg: float):
    """Ejecuta fn() y corta la espera a los `seg` segundos: una llamada colgada no puede trabar la tarea diaria."""
    res: dict = {}

    def correr():
        try:
            res["ok"] = fn()
        except Exception as e:
            res["error"] = e

    h = threading.Thread(target=correr, daemon=True)
    h.start()
    h.join(seg)
    if h.is_alive():
        raise TimeoutError(f"sin respuesta en {seg:g} s")
    if "error" in res:
        raise res["error"]
    return res["ok"]


def buscar(cfg: dict) -> tuple[list[dict], list[str]]:
    import facebook_gql_scraper as fgs

    desde = datetime.now(timezone.utc) - timedelta(days=cfg.get("dias_max", 21))
    palabras = [norm(p) for p in cfg.get("palabras_oferta", [])]
    n, pausa, tope = cfg.get("por_consulta", 10), cfg.get("pausa_seg", 6), cfg.get("limite_seg", 60)
    ctx = fgs.FacebookContext(quiet=True)
    items, avisos = [], []
    eng = fgs.SearchEngine(ctx)
    for q in cfg.get("busquedas", []):
        try:
            items += con_limite(lambda: [
                it for post in itertools.islice(eng.general.search(q, filter_type="post"), n)
                for it in a_items(post, f"busqueda: {q}", palabras, desde)], tope)
        except Exception as e:
            avisos.append(f"búsqueda '{q}': {type(e).__name__}: {str(e)[:120]}")
            if "RateLimit" in type(e).__name__:
                break  # si Facebook frena, se corta para no empeorar el bloqueo
        time.sleep(pausa)
    for usuario in cfg.get("paginas", []):
        try:
            def leer_pagina() -> list[dict]:
                perfil = fgs.Profile.from_username(ctx, username=usuario)
                its = [it for post in itertools.islice(perfil.get_posts(), n)
                       for it in a_items(post, f"pagina: {usuario}", palabras, desde)]
                for it in its:
                    it["organization"] = it["organization"] or perfil.display_name
                return its

            items += con_limite(leer_pagina, tope)
        except Exception as e:
            avisos.append(f"página '{usuario}': {type(e).__name__}: {str(e)[:120]}")
        time.sleep(pausa)
    return items, avisos


def mezclar(nuevos: list[dict], dias_max: int) -> list[dict]:
    """Junta con lo que ya estaba (la nube marca como visto lo que ya puntuó) y borra lo viejo."""
    previos = []
    if OUT.exists():
        try:
            previos = json.loads(OUT.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            previos = []
    corte = (datetime.now(timezone.utc) - timedelta(days=dias_max)).date().isoformat()
    por_url = {}
    for it in previos + nuevos:  # el más nuevo pisa al anterior
        if it.get("posted_date", "") >= corte:
            por_url[it["url"]] = it
    return sorted(por_url.values(), key=lambda x: x["posted_date"], reverse=True)[:200]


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


def subir(n_nuevos: int) -> str:
    git("pull", "--rebase", "--autostash", "origin", RAMA)
    git("add", "-f", "job-agent/state/facebook_jobs.json")
    if not git("status", "--porcelain", "job-agent/state/facebook_jobs.json"):
        return "sin cambios que subir"
    git("commit", "-m", f"job-agent: facebook desde la PC ({n_nuevos} posts nuevos)")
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


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):  # la consola de Windows (cp1252) no imprime emojis de los posts
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--push", action="store_true", help="commitear y subir el resultado")
    a = ap.parse_args()
    cfg = yaml.safe_load((ROOT / "config" / "facebook.yaml").read_text(encoding="utf-8")) or {}
    if a.push:
        # Traer antes de mezclar: otra PC también sube este archivo y, si se trae después, el autostash choca
        git("pull", "--rebase", "--autostash", "origin", RAMA)
    antes = {it["url"] for it in mezclar([], cfg.get("dias_max", 21))}
    nuevos, avisos = buscar(cfg)
    total = mezclar(nuevos, cfg.get("dias_max", 21))
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(total, ensure_ascii=False, indent=1), encoding="utf-8")
    n_nuevos = len({it["url"] for it in nuevos} - antes)
    print(f"facebook: {len(nuevos)} posts de oferta leídos, {n_nuevos} nuevos, {len(total)} en el archivo")
    for it in [x for x in total if x["url"] not in antes][:15]:
        print(f"  [{it['posted_date']}] {it['organization'] or '?'} | {it['title'][:100]}")
    for av in avisos:
        print("  aviso:", av)
    if a.push:
        print("git:", subir(n_nuevos))
    # Código 2 si Facebook no dejó leer nada: así la tarea programada lo reporta.
    return 2 if not nuevos and len(avisos) >= len(cfg.get("busquedas", [])) else 0


if __name__ == "__main__":
    sys.exit(main())
