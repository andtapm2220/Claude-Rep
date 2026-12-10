"""LinkedIn en modo invitado (sin iniciar sesión).

No usa tu cuenta, así que no hay cuenta que puedan banear. Lo único que LinkedIn
puede hacer es frenar temporalmente la IP (HTTP 429), y para evitarlo:
  - sólo ofertas publicadas en las últimas 24 h (f_TPR=r86400): pocas por día,
  - hasta `paginas` páginas de 10 por búsqueda (antes solo la primera: se perdía lo que no entraba en 10),
  - pausas largas y aleatorias entre pedidos,
  - si responde 429 o con un muro de login, se detiene hasta mañana.
"""
from __future__ import annotations

import logging
import re
import time
import random
from urllib.parse import quote

from bs4 import BeautifulSoup

from ..http import Blocked, Http, find_emails
from ..models import Job
from . import relative_date

log = logging.getLogger(__name__)
SEARCH = "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search?keywords={q}&location={loc}&f_TPR={tpr}&start={start}"
DETAIL = "https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{id}"


def job_url(job_id: str) -> str:
    return f"https://www.linkedin.com/jobs/view/{job_id}"


def parse_search(html: str) -> list[tuple[str, str, str, str, str]]:
    """-> [(id, title, company, location, date)]"""
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for card in soup.select("div.base-card"):
        m = re.search(r"jobPosting:(\d+)", card.get("data-entity-urn", ""))
        if not m:
            continue
        g = lambda sel: (card.select_one(sel).get_text(" ", strip=True) if card.select_one(sel) else "")
        t = card.select_one("time")
        out.append((m.group(1), g(".base-search-card__title"), g(".base-search-card__subtitle"),
                    g(".job-search-card__location"), t.get("datetime", "") if t else ""))
    return out


def parse_detail(job_id: str, html: str) -> Job:
    soup = BeautifulSoup(html, "html.parser")
    g = lambda sel: (soup.select_one(sel).get_text(" ", strip=True) if soup.select_one(sel) else "")
    desc_el = soup.select_one(".description__text")
    desc = desc_el.get_text("\n", strip=True) if desc_el else ""
    criteria = g(".description__job-criteria-list")
    comp_a = soup.select_one(".topcard__org-name-link")
    loc = g(".topcard__flavor--bullet")
    return Job(
        source="linkedin",
        url=job_url(job_id),
        title=g("h2.top-card-layout__title") or g("h1"),
        company=g(".topcard__org-name-link") or g(".topcard__flavor"),
        company_url=re.sub(r"\?.*$", "", comp_a.get("href", "")) if comp_a else "",
        location=loc,
        country="BO" if "bolivia" in loc.lower() else "",
        remote="remote" in (loc + criteria).lower() or "remoto" in desc.lower()[:2000],
        posted_at=relative_date(g(".posted-time-ago__text")),
        description=(desc + ("\n\n" + criteria if criteria else ""))[:8000],
        apply_emails=find_emails(desc),
        apply_url=job_url(job_id),
    )


def fetch_ids(ids: list[str], http: Http, limit: int) -> list[Job]:
    jobs = []
    for jid in ids[:limit]:
        time.sleep(random.uniform(3, 7))
        try:
            jobs.append(parse_detail(jid, http.text(DETAIL.format(id=jid))))
        except Blocked as e:
            log.warning("LinkedIn frenó los pedidos (%s); se sigue mañana", e)
            break
        except Exception as e:
            if "429" in str(e):
                log.warning("LinkedIn 429: se detiene por hoy")
                break
            log.warning("linkedin detalle %s: %s", jid, e)
    return jobs


def _prioridad(row: tuple, profile: dict) -> tuple:
    """Orden para abrir el detalle (hay tope de `max_details`): primero cargo que calza con el perfil y La Paz/El Alto."""
    from ..models import norm

    _, title, _, loc, _ = row
    tn, ln = norm(title), norm(loc)
    kws = [norm(k) for k in profile.get("keywords", [])]
    calza = sum(k in tn for k in kws)
    en_lp = any(norm(c) in ln for c in profile.get("ciudades", ["La Paz"]))
    return (-calza, not en_lp)


def fetch(src: dict, profile: dict, http: Http, is_seen) -> list[Job]:
    from ..models import norm

    queries = src.get("queries") or profile.get("keywords", [])[:3]
    locations = src.get("locations", ["Bolivia"])
    tpr = src.get("time_range", "r86400")
    paginas = src.get("paginas", 5)
    excl = [norm(x) for x in profile.get("excluir_titulo", [])]
    rows_all: dict[str, tuple] = {}
    detenido, pausa_hecha = False, False
    for loc in locations:
        for q in queries:
            for pag in range(paginas):
                time.sleep(random.uniform(4, 9))
                try:
                    rows = parse_search(http.text(SEARCH.format(q=quote(q), loc=quote(loc), tpr=tpr, start=pag * 10)))
                except Exception as e:
                    if "429" in str(e) and not pausa_hecha:  # LinkedIn frena: una pausa larga y se sigue con la próxima
                        log.warning("linkedin 429 en '%s' p%d: pausa de 90 s", q, pag + 1)
                        pausa_hecha = True
                        time.sleep(90)
                        break
                    log.warning("linkedin búsqueda '%s' en %s (página %d) detenida: %s", q, loc, pag + 1, e)
                    detenido = True
                    break
                new = [r for r in rows if not is_seen(job_url(r[0])) and r[0] not in rows_all]
                rows_all.update({r[0]: r for r in new})
                log.info("linkedin '%s' @ %s p%d: %d resultados, %d nuevos", q, loc, pag + 1, len(rows), len(new))
                if len(rows) < 5:  # última página (una página llena puede traer 9: no sirve cortar en < 10)
                    break
            if detenido:
                break
        if detenido:
            break
    # Antes de abrir el detalle: fuera lo que el perfil excluye por título y, del resto, primero lo que más calza
    rows = [r for r in rows_all.values() if not any(e and e in norm(r[1]) for e in excl)]
    rows.sort(key=lambda r: _prioridad(r, profile))
    log.info("linkedin: %d ofertas nuevas en total; se abren %d", len(rows), min(len(rows), src.get("max_details", 30)))
    return fetch_ids([r[0] for r in rows], http, src.get("max_details", 30))
