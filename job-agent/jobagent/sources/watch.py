"""Vigía de páginas: revisa a diario páginas de "convocatorias" que no tienen API
(boletín Redesma/CEBEM, UNITAS, ONG, ministerios, BCB, ASFI, embajadas...) y
avisa los enlaces NUEVOS que parecen una convocatoria. Abre cada uno (HTML o PDF de
términos de referencia) para que Claude lo evalúe.

La primera vez que ve una página, sólo toma los primeros `max_new` enlaces (los
más recientes suelen estar arriba) para no inundarte con el histórico.
"""
from __future__ import annotations

import hashlib
import logging
import re
from datetime import datetime
from html import unescape
from urllib.parse import unquote, urljoin

from ..http import Http
from ..models import Job, canon_url
from . import deadline_in_text, parse_iso, spanish_date
from .generic import page_to_job

log = logging.getLogger(__name__)

JOBISH = re.compile(
    r"convocatoria|consultor|vacan|t[eé]rminos de referencia|\btdr\b|requiere|busca|invita|contrataci[oó]n|"
    r"especialista|oficial|t[eé]cnic[oa]|coordinador|responsable|analista|asistente|cargo|puesto|job|vacancy|"
    r"position|hiring|recruit", re.I)
NOISE = re.compile(r"contrataciondelestado|/login|/accountcreation|forgotpassword|@|facebook\.com|twitter\.com|x\.com|instagram|youtube|whatsapp|mailto:|javascript:|#$|/tag/|/page/\d+/?$|/category/", re.I)


def parse_rss(xml: str) -> list[tuple[str, str, str]]:
    """Feed RSS genérico -> [(link, título, descripción)]."""
    out = []
    for item in re.findall(r"<item\b.*?</item>", xml, re.S):
        def tag(n):
            m = re.search(rf"<{n}[^>]*>(.*?)</{n}>", item, re.S)
            v = re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", m.group(1), flags=re.S) if m else ""
            return unescape(v).strip()
        if tag("link"):
            out.append((tag("link"), " ".join(unescape(re.sub(r"<[^>]+>", " ", tag("title"))).split()), tag("description")))
    return out


def _url_limpia(href: str, base: str) -> str:
    """href -> URL absoluta. Redesma publicó del 11 al 16-12-2026 enlaces con comillas y el dominio repetido
    (`"/cebem.org/boletin/..."`): abrían la portada del sitio y se evaluaron 180 veces con un texto ajeno."""
    href = href.replace("https:/Portals", "/Portals").strip(" \t\r\n\"'\u201c\u201d")
    host = re.sub(r"^https?://([^/]+).*$", r"\1", base)
    if href.startswith(f"/{host}/"):
        href = href[len(host) + 1:]
    return urljoin(base, href)


def extract_links(html: str, base: str, must_contain: str | None = None,
                  link_pattern: str | None = None) -> list[tuple[str, str]]:
    out, seen = [], set()
    for href, inner in re.findall(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', html, re.S | re.I):
        text = " ".join(unescape(re.sub(r"<[^>]+>", " ", inner)).split())
        url = _url_limpia(unescape(href), base)
        if NOISE.search(url) or re.sub(r"#.*$", "", url).rstrip("/") == base.rstrip("/"):
            continue
        if must_contain and must_contain not in url:
            continue
        if link_pattern:
            if not re.search(link_pattern, url):
                continue
        elif not JOBISH.search(f"{text} {url}"):
            continue
        key = canon_url(url)  # conserva ?jnum=... : en ERA todas las vacantes comparten la misma ruta
        if key in seen:
            continue
        seen.add(key)
        out.append((url, text))
    return out


def era_search_html(page_url: str, http: Http) -> str:
    """Sistemas HMS/ERA del Depto. de Estado: la lista de vacantes solo sale por POST con el token `_ref` de la sesión
    (la misma URL por GET siempre muestra "0 records found")."""
    first = http.text(page_url)
    ref = re.search(r"name=['\"]_ref['\"]\s+value=['\"]([^'\"]+)", first)
    form = re.search(r'<form[^>]+id="searchVacanciesForm"[^>]+action="([^"]+)"', first)
    action = urljoin(page_url, unescape(form.group(1))) if form else page_url
    http._wait(action)
    r = http.s.post(action, data={"_ref": ref.group(1) if ref else "", "vacancySearchCriteria.keyword": ""},
                    timeout=http.timeout)
    r.raise_for_status()
    return r.text


def era_clean_url(url: str) -> str:
    """Quita el token de sesión (_ref) y returnToSearch: el enlace queda estable y compartible (jnum + orgId)."""
    return re.sub(r"[?&](?:_ref|returnToSearch)=[^&]*", "", url).replace("?&", "?").replace(".hms&", ".hms?")


def era_job(url: str, http: Http, source: str) -> Job | None:
    """Ficha de una vacante ERA: cargo, agencia, periodo abierto (MM/DD/AAAA) y salario."""
    from datetime import datetime, timedelta, timezone

    from ..http import html_to_text

    try:
        html = http.text(url)
    except Exception as e:
        log.info("ERA: no se pudo abrir %s (%s)", url, e)
        return None
    text = html_to_text(re.sub(r"(?is)<(script|style|noscript)\b.*?</\1>", " ", html))
    flat = re.sub(r"[ \t]+", " ", text)

    def field(name: str) -> str:
        m = re.search(rf"{name}\s*:\s*\n?\s*([^\n]+)", flat)
        return m.group(1).strip() if m else ""

    title = re.sub(r"\s*(?:-\s*)?\(open to\b.*?\)\s*$", "", field("Position Title"), flags=re.I).strip()
    if not title:
        return None
    agency = field("Hiring Agency")
    number = field("Announcement Number")
    period = re.search(r"Open Period\s*:?\s*(\d{1,2})/(\d{1,2})/(20\d\d)\s*-?\s*(\d{1,2})/(\d{1,2})/(20\d\d)", flat, re.I)
    bo = timezone(timedelta(hours=-4))
    posted = valid = None
    if period:  # formato de EE. UU.: MM/DD/AAAA
        m1, d1, y1, m2, d2, y2 = map(int, period.groups())
        try:
            posted = datetime(y1, m1, d1, tzinfo=bo)
            valid = datetime(y2, m2, d2, 23, 59, tzinfo=bo)
        except ValueError:
            pass
    sal = re.search(r"Salary\s*:\s*\n?\s*([^\n]+)", flat)
    head = f"{agency} ({number}). Abierta al público. " + (f"Salario: {sal.group(1).strip()}. " if sal else "")
    return Job(source=source, url=era_clean_url(url), title=title[:200], company=f"U.S. Embassy {agency.replace('Embassy', '').strip()}"
               if agency.lower().startswith("embassy") else agency, country="BO", location="La Paz, Bolivia",
               description=head + flat[:7500], apply_url=era_clean_url(url), posted_at=posted, valid_through=valid,
               flags=["fuente_oficial"])


# Cotización del dólar en la cabecera de bancos y cooperativas: cambia a diario y "Oficial: 11,74" parecía un cargo
COTIZACION = re.compile(r"\b(?:oficial|compra|venta|ufv|usd|tipo de cambio|cotizaci[oó]n)\b[^a-z]{0,12}(?:bs\.?\s*)?\d+[.,]\d|"
                        r"\btipo de cambio\b|\busd\s*/\s*bob\b", re.I)
# Avisos publicados solo como imagen o PDF (p. ej. ".../040-ANALISTA-DE-RIESGOS-INTEGRALES.png")
ARCHIVO = re.compile(r"""(?:src|href)=["']([^"']+\.(?:png|jpe?g|webp|pdf))["']""", re.I)
AVISO = re.compile(r"convocatoria|vacan|requerimiento|analista|especialista|jef[ea]\b|gerente|subgerente|responsable|"
                   r"encargad|coordinador|asistente|auxiliar|supervisor|oficial de|consultor", re.I)
NO_AVISO = re.compile(r"asamblea|junta general|licitaci|elecci|elector|adquisici|compra|consj|accionistas|ampliaci|contrataci|noconvocatoria|icono", re.I)


def _archivo_viejo(src: str, hoy: datetime | None = None) -> bool:
    """La ruta o el nombre dicen que se subió hace más de 2 meses (/2020/03/, 28.06.24, 26022026). Sin fecha: no."""
    hoy = hoy or datetime.now()
    fechas = [(int(a), int(m)) for a, m in re.findall(r"/(20\d\d)[/-](\d\d)/", src)]
    fechas += [(int(a) % 100 + 2000, int(m)) for m, a in re.findall(r"(?<!\d)\d\d[.\-_]?(0[1-9]|1[0-2])[.\-_]?(20\d\d|\d\d)(?!\d)", src)]
    return bool(fechas) and (hoy.year * 12 + hoy.month) - max(a * 12 + m for a, m in fechas) > 2


def _avisos_en_archivo(html: str, base: str) -> dict[str, str]:
    out = {}
    for src in ARCHIVO.findall(html):
        nombre = re.sub(r"[-_%\s]+", " ", re.sub(r"-\d+x\d+(?=\.\w+$)", "", unquote(src).split("/")[-1]).rsplit(".", 1)[0]).strip()
        if AVISO.search(nombre) and not NO_AVISO.search(nombre) and not _archivo_viejo(unquote(src)):
            out.setdefault(hashlib.sha1(nombre.lower().encode()).hexdigest()[:10],
                           f"{nombre} (aviso en imagen o PDF, ábrelo: {_url_limpia(src, base)})")
    return out


def _lines(html: str, base: str = "") -> dict[str, str]:
    """Renglones visibles de la página -> {huella: renglón}. Sin menús ni pie (líneas cortas o repetidas)."""
    from ..http import html_to_text

    archivos = _avisos_en_archivo(html, base)
    html = re.sub(r"(?is)<(script|style|nav|footer|header|noscript)\b.*?</\1>", " ", html)
    out = {}
    for ln in html_to_text(html).splitlines():
        ln = " ".join(ln.split())
        if len(ln) >= 12 and not re.fullmatch(r"[\d\s/:.,-]+", ln) and not COTIZACION.search(ln):
            out[hashlib.sha1(ln.lower().encode()).hexdigest()[:10]] = ln
    return {**archivos, **out}


def changed_job(page: dict, html: str, est: dict) -> Job | None:
    """Modo `tipo: cambio`: páginas de empleo sin enlaces por oferta (texto, tablas, avisos).
    Guarda la huella de cada renglón; si aparecen renglones nuevos que parecen una vacante, arma una oferta
    con SOLO esos renglones (Claude ve el cambio, no la página entera). La primera visita sólo toma la foto."""
    lines = _lines(html, page["url"])
    prev = est.get("lineas")
    est["lineas"] = sorted(lines)
    if prev is None:
        return None
    seen = set(prev)
    new = [ln for h, ln in lines.items() if h not in seen]
    if not any(JOBISH.search(ln) for ln in new):
        return None
    from datetime import date

    url, name = page["url"], page.get("name", page["url"])
    text = "\n".join(new)[:4000]
    title = next((ln for ln in new if JOBISH.search(ln)), new[0])[:200]
    return Job(source=f"vigia:{name}", url=f"{url}#cambio-{date.today().isoformat()}", title=title,
               company=page.get("org", ""), country="BO", location=page.get("location", "Bolivia"),
               description=f"Cambio nuevo en la página de empleo de {name} ({url}):\n{text}", apply_url=url,
               posted_at=spanish_date(text), valid_through=deadline_in_text(text), flags=["fuente_oficial", "cambio_pagina"])


def anotar(hist: list | None, n: int) -> list:
    """Historial corto de cuántas ofertas (o renglones) trajo una fuente en sus últimas 10 corridas."""
    return ((hist or []) + [n])[-10:]


def volumen_caido(hist: list, minimo: float = 3, proporcion: float = 0.0) -> float | None:
    """Idea de jobtrawl: una fuente rota no siempre da error; a veces abre bien pero deja de traer ofertas
    (rediseño, bloqueo con página de aviso). Si las 3 últimas corridas quedan muy por debajo de lo típico
    (mediana de las anteriores), devuelve lo típico; si no, None. Necesita al menos 6 corridas."""
    from statistics import median

    if len(hist) < 6:
        return None
    tipico = median(hist[:-3])
    if tipico >= minimo and all(x <= tipico * proporcion for x in hist[-3:]):
        return tipico
    return None


def health_report(estado: dict, today: str) -> str:
    """Páginas vigiladas que fallan 3 veces seguidas, que abren pero dejaron de traer ofertas (o se achicaron),
    o que no muestran convocatorias hace 60 días."""
    from datetime import date

    bad = []
    for url, e in sorted(estado.items()):
        hist = e.get("hist", [])
        cambio = e.get("tipo") == "cambio"
        tipico = volumen_caido(hist, 20, 0.3) if cambio else volumen_caido(hist)
        if e.get("fallos", 0) >= 3:
            bad.append(f"- {e.get('nombre', url)}: no abre hace {e['fallos']} corridas ({e.get('error', '')}). {url}")
        elif tipico is not None:
            que = f"{hist[-1]} renglones (lo típico: {tipico:g}); ¿bloqueo o rediseño?" if cambio else \
                f"0 enlaces de convocatoria en 3 corridas (lo típico: {tipico:g}); ¿cambió el diseño?"
            bad.append(f"- {e.get('nombre', url)}: abre, pero {que} {url}")
        elif e.get("ultimo_enlace") and (date.fromisoformat(today) - date.fromisoformat(e["ultimo_enlace"])).days > 60:
            bad.append(f"- {e.get('nombre', url)}: sin convocatorias desde {e['ultimo_enlace']} (¿cambió de sistema?). {url}")
    head = f"# Salud del vigía ({today}): {len(estado)} páginas, {len(bad)} con problemas\n"
    return head + ("\n".join(bad) + "\n" if bad else "Todo bien.\n")


def wp_jobs(text: str, page: dict, is_seen) -> tuple[list[Job], list[dict]]:
    """Portales WordPress con WP Job Manager (todos los *.evaluar.com): /wp-json/wp/v2/job-listings?per_page=100.
    Trae TODAS las vacantes con su texto completo (la página /job-listings/ muestra solo las 10 últimas).
    Devuelve (nuevas como Job, todas las vigentes). ValueError si la respuesta no es JSON."""
    import json

    from ..http import find_emails, html_to_text

    todas = [o for o in json.loads(text) if isinstance(o, dict) and not (o.get("meta") or {}).get("_filled")]
    out = []
    for o in [o for o in todas if o.get("link") and not is_seen(o["link"])][: page.get("max_new", 15)]:
        meta = o.get("meta") or {}
        desc = html_to_text((o.get("content") or {}).get("rendered", ""))
        lugar = (meta.get("_job_location") or "").strip().title()
        correo = meta.get("_application") or ""
        j = Job(source=f"vigia:{page.get('name', '')}", url=o["link"],
                title=unescape(re.sub(r"<[^>]+>", "", (o.get("title") or {}).get("rendered", "")))[:200],
                company=(meta.get("_company_name") or "").strip() or page.get("org", ""), country="BO",
                location=f"{lugar}, Bolivia" if lugar else page.get("location", "Bolivia"),
                remote=bool(meta.get("_remote_position")), description=desc[:8000], apply_url=o["link"],
                apply_emails=find_emails(f"{desc} {correo}"), flags=["fuente_oficial"])
        j.posted_at = parse_iso(o.get("date"))
        j.valid_through = deadline_in_text(desc)
        out.append(j)
    return out, todas


def workable_jobs(text: str, page: dict, is_seen) -> tuple[list[Job], list[dict]]:
    """API pública de un portal Workable (apply.workable.com/api/v1/widget/accounts/<cuenta>?details=true).
    Devuelve (ofertas nuevas como Job, todas las del JSON). ValueError si la respuesta no es JSON."""
    import json

    from ..http import find_emails, html_to_text

    todas = json.loads(text).get("jobs", [])
    out = []
    for o in [o for o in todas if o.get("url") and not is_seen(o["url"])][: page.get("max_new", 15)]:
        desc = html_to_text(o.get("description") or "")
        lugar = ", ".join(x for x in (o.get("city"), o.get("country")) if x)
        j = Job(source=f"vigia:{page.get('name', '')}", url=o["url"], title=(o.get("title") or "")[:200],
                company=page.get("org", ""), country="BO" if "bolivia" in lugar.lower() else "",
                location=lugar or page.get("location", ""), remote=bool(o.get("telecommuting")), description=desc[:8000],
                apply_url=o.get("application_url") or o["url"], apply_emails=find_emails(desc), flags=["fuente_oficial"])
        j.posted_at = parse_iso(o.get("published_on") or o.get("created_at"))
        out.append(j)
    return out, todas


def fetch(src: dict, profile: dict, http: Http, is_seen) -> list[Job]:
    import json
    from datetime import date
    from pathlib import Path

    jobs: list[Job] = []
    pages = list(src.get("pages", []))
    root = Path(__file__).resolve().parents[2]
    if src.get("incluir_directorio", True):
        from .. import directorio

        pages += directorio.watch_pages(directorio.load(root, profile))
    from ..store import Store

    store = Store(Path(src["db"]) if src.get("db") else root / "state/jobs.db")  # memoria del vigía (la PC usa su propia base)
    estado = json.loads(store.kv_get("vigia_estado", "{}") or "{}")
    today = date.today().isoformat()
    pages = list({p["url"]: p for p in reversed(pages)}.values())[::-1]  # misma página para 2 empresas: una vez
    # La salud solo habla de lo que se vigila hoy (antes listaba páginas ya pasadas a la PC o con URL nueva)
    estado = {u: e for u, e in estado.items() if u in {p["url"] for p in pages}}
    # Página que falla 5+ corridas seguidas: se reintenta una vez por semana (cada intento fallido cuesta minutos)
    def en_pausa(p):
        e = estado.get(p["url"], {})
        return e.get("fallos", 0) >= 5 and (date.fromisoformat(today) - date.fromisoformat(e.get("intento", today))).days < 7
    pausadas = [p for p in pages if en_pausa(p)]
    pages = [p for p in pages if not en_pausa(p)]
    if pausadas:
        log.info("vigía: %d páginas en pausa semanal por fallar seguido: %s", len(pausadas), ", ".join(p.get("name", "") for p in pausadas))

    def bajar(page):  # descargas en paralelo (sitios distintos); el resto sigue en orden
        try:
            h = Http(delay=http.delay, timeout=http.timeout)
            if page.get("tipo") == "era_post":
                return page, era_search_html(page["url"], h), None
            return page, h.text(page["url"]), None
        except Exception as e:
            return page, None, e

    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(src.get("paralelo", 8)) as ex:
        bajadas = list(ex.map(bajar, pages))
    for page, html, err in bajadas:
        url, name = page["url"], page.get("name", page["url"])
        est = estado.setdefault(url, {})
        est["nombre"] = name
        est["intento"] = today
        if err is not None:
            log.warning("vigía %s: no se pudo abrir (%s)", name, err)
            est["fallos"], est["error"] = est.get("fallos", 0) + 1, type(err).__name__
            continue
        est["fallos"] = 0
        est["tipo"] = page.get("tipo", "enlaces")
        est.setdefault("ultimo_enlace", today)
        if page.get("tipo") == "cambio":
            j = changed_job(page, html, est)
            est["hist"] = anotar(est.get("hist"), len(est["lineas"]))
            if j:
                est["ultimo_enlace"] = today
                jobs.append(j)
            continue
        if page.get("tipo") in ("workable", "wp_jobs"):
            try:
                ofertas = (workable_jobs if page["tipo"] == "workable" else wp_jobs)(html, page, is_seen)
            except ValueError:
                est["fallos"], est["error"] = est.get("fallos", 0) + 1, "no_es_json"
                continue
            est["hist"] = anotar(est.get("hist"), len(ofertas[1]))
            log.info("vigía %s (%s): %d ofertas, %d nuevas", name, page["tipo"], len(ofertas[1]), len(ofertas[0]))
            jobs += ofertas[0]
            continue
        if page.get("tipo") == "rss":
            from ..http import find_emails, html_to_text

            todos = parse_rss(html)
            est["hist"] = anotar(est.get("hist"), len(todos))
            items = [(u, t, d) for u, t, d in todos if not is_seen(u)][: page.get("max_new", 15)]
            log.info("vigía %s (RSS): %d nuevas", name, len(items))
            for u, t, d in items:
                desc = html_to_text(d)
                j = Job(source=f"vigia:{name}", url=u, title=t[:200], company=page.get("org", ""), country="BO",
                        location=page.get("location", "Bolivia"), description=desc[:8000], apply_url=u,
                        apply_emails=find_emails(desc), flags=["fuente_oficial"])
                j.posted_at = spanish_date(desc[:1500])
                j.valid_through = deadline_in_text(desc)
                jobs.append(j)
            continue
        links = extract_links(html, url, page.get("link_must_contain"), page.get("link_pattern"))
        if page.get("tipo") == "era_post":
            links = [(era_clean_url(u), t) for u, t in links]
        # Impactpool y similares marcan estado en el texto del enlace
        links = [(u, re.sub(r"^(new job|closing soon|closing tomorrow|closing today|job is closed)\s*:?\s*", "", t, flags=re.I))
                 for u, t in links if not re.match(r"job is closed|closed", t, re.I)]
        est["hist"] = anotar(est.get("hist"), len(links))
        if links:
            est["ultimo_enlace"] = today
        new = [(u, t) for u, t in links if not is_seen(u)][: page.get("max_new", 15)]
        log.info("vigía %s: %d enlaces de convocatoria, %d nuevos", name, len(links), len(new))
        for u, text in new:
            j = (era_job(u, http, f"vigia:{name}") if page.get("tipo") == "era_post"
                 else page_to_job(u, http, source=f"vigia:{name}"))
            if j is None:
                j = Job(source=f"vigia:{name}", url=u, title=text[:200], apply_url=u,
                        description=f"Convocatoria publicada en {name}: {text}")
            # El texto del enlace en el listado suele describir mejor la convocatoria que el <h1> del sitio
            generic_text = text.lower() in ("aquí", "aqui", "ver más", "descargar", "términos de referencia",
                                            "estos son los términos de referencia", "convocatoria completa") or text.startswith("http")
            if len(text) > 15 and not generic_text and page.get("tipo") != "era_post":
                j.title = text[:200]
            # quita emails del propio sitio (p. ej. el del boletín), no son de postulación
            host = re.sub(r"^https?://(www\.)?([^/]+).*$", r"\2", url)
            j.apply_emails = [e for e in j.apply_emails if host.split(".")[0] not in e.split("@")[-1]]
            # Organización: "HELVETAS Swiss Intercooperation: Requiere..." -> "HELVETAS Swiss Intercooperation"
            head = j.title.split(":")[0].strip()
            if not j.company and ":" in j.title and 3 < len(head) < 70 and not head.lower().startswith(("convocatoria", "tdr")):
                j.company = head
            if not j.valid_through:  # Impactpool y similares: "Application deadline: November 22, 2026"
                m = re.search(r"(?:application deadline|deadline)\s*:?\s*([A-Z][a-z]+ \d{1,2}, 20\d\d)", j.description)
                if m:
                    try:
                        from datetime import datetime, timedelta, timezone
                        j.valid_through = datetime.strptime(m.group(1), "%B %d, %Y").replace(
                            hour=23, minute=59, tzinfo=timezone(timedelta(hours=-4)))
                    except ValueError:
                        pass
            if not j.posted_at:  # la fecha suele estar en la cabecera: leerla antes de recortar
                j.posted_at = spanish_date(j.description[:1500])
            if not j.valid_through:
                j.valid_through = deadline_in_text(j.description)
            # Cabecera fija del boletín Redesma
            cut = j.description.find("Canal de Boletín REDESMA")
            if 0 < cut < 4000:
                j.description = j.description[cut + len("Canal de Boletín REDESMA"):].strip()
            # Quita la cabecera del sitio: el texto útil empieza donde aparece el título de la convocatoria
            probe = j.title[:40].lower()
            pos = j.description.lower().find(probe, 30) if probe else -1
            if pos > 0:
                j.description = j.description[pos:]
            j.company = j.company or page.get("org", "")
            j.country = j.country or "BO"
            j.location = j.location or page.get("location", "Bolivia")
            j.flags.append("fuente_oficial")
            if page.get("listado_vigente"):  # el sitio solo lista convocatorias abiertas: la fecha de publicación no la descarta
                j.flags.append("listado_vigente")
            jobs.append(j)
    store.kv_set("vigia_estado", json.dumps(estado, ensure_ascii=False))
    store.commit()
    (root / "output").mkdir(exist_ok=True)
    (root / "output/vigia_salud.md").write_text(health_report(estado, today), encoding="utf-8")
    return jobs
