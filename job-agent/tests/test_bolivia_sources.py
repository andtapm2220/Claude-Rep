import json
from types import SimpleNamespace

from jobagent import networking
from jobagent.filters import prefilter
from jobagent.models import Job
from jobagent.sources import undp, watch
from jobagent.sources.generic import pdf_to_job

FEED = """<?xml version="1.0" encoding="ISO-8859-1" ?><rdf:RDF><item rdf:about="x">
<title>Analista de Finanzas - La Paz, Bolivia</title>
<description><![CDATA[Application Deadline: 30 November 2026<br/>]]></description>
<link>https&#x3a;&#x2f;&#x2f;estm.fa.em2.oraclecloud.com&#x2f;job&#x2f;36583</link>
<dc:date>2026-11-16T15:07:19-05:00</dc:date>
<undpjobs:job_title>Analista de Finanzas</undpjobs:job_title>
<undpjobs:duty_station>La Paz, Bolivia</undpjobs:duty_station>
<undpjobs:post_level>NPSA-9</undpjobs:post_level>
<undpjobs:job_deadline_d>2026-11-30T23:59:00-05:00</undpjobs:job_deadline_d></item></rdf:RDF>"""


def test_undp_feed():
    [j] = undp.parse_feed(FEED)
    assert j.title == "Analista de Finanzas" and j.url == "https://estm.fa.em2.oraclecloud.com/job/36583"
    assert j.valid_through.day == 30 and "NPSA-9" in j.description and j.location == "La Paz, Bolivia"


def test_watch_extracts_only_job_links():
    html = """<a href="/boletin/2026/FAO_6/boletin.html">FAO: Invita a presentarse a convocatorias</a>
      <a href="/boletin/2019/X/boletin.html">Convocatoria vieja</a>
      <a href="https://facebook.com/cebem">Convocatoria en Facebook</a>
      <a href="/contacto">Contacto</a>
      <a href="https://pcontrataciones@gmail.com">Convocatoria</a>
      <a href="/?page_id=1#content">Convocatorias</a>"""
    links = watch.extract_links(html, "https://cebem.org/?page_id=1", must_contain="/boletin/2026/")
    assert links == [("https://cebem.org/boletin/2026/FAO_6/boletin.html", "FAO: Invita a presentarse a convocatorias")]


def test_pdf_tdr_is_read():
    from io import BytesIO

    from pypdf import PdfWriter
    # PDF mínimo sin texto => None (PDF escaneado)
    buf = BytesIO()
    w = PdfWriter(); w.add_blank_page(200, 200); w.write(buf)
    assert pdf_to_job("https://x.org/tdr.pdf", buf.getvalue(), "vigia:x") is None


def test_curated_sources_skip_location_filter():
    profile = {"keywords": ["presupuesto"], "ciudades": ["La Paz"], "acepta_remoto": False, "paises_region": [],
               "agente": {"max_antiguedad_dias": 21}}
    j = Job(source="vigia:Redesma", url="https://cebem.org/b/1", title="Helvetas: consultoría de evaluación",
            location="Bolivia", country="BO", description="x" * 300)
    other = Job(source="trabajito", url="https://t.bo/1", title="Helvetas: consultoría", location="Santa Cruz",
                country="BO", description="x" * 300)
    kept = prefilter([j, other], profile)
    assert kept == [j]


def test_networking_marks_unverified_sources(monkeypatch):
    payload = {"targets": [
        {"organization": "BID", "signal": "Préstamo aprobado para gestión fiscal", "source_url": "https://iadb.org/news/1",
         "fit": "Presupuesto en el MEFP", "who_to_contact": "Especialista fiscal", "linkedin_search": "BID Bolivia fiscal",
         "message": "Hola..."},
        {"organization": "X", "signal": "s", "source_url": "https://inventada.bo", "fit": "f", "who_to_contact": "w",
         "linkedin_search": "l", "message": "m"}]}
    resp = SimpleNamespace(stop_reason="end_turn", content=[
        SimpleNamespace(type="web_search_tool_result", content=[SimpleNamespace(url="https://www.iadb.org/news/1")]),
        SimpleNamespace(type="text", text=json.dumps(payload))])
    fake = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=lambda **k: resp)))
    monkeypatch.setattr(networking.anthropic, "Anthropic", lambda: fake)
    t = networking.weekly_targets({}, "cv", "claude-opus-5-5")
    assert [x["verified_source"] for x in t] == [True, False]
    msgs = networking.format_message(t)
    assert "linkedin.com/search/results/people" in msgs[1] and "no verificada" in msgs[2]


def test_spanish_dates_and_quotas():
    from jobagent.filters import select_candidates
    from jobagent.sources import spanish_date
    assert spanish_date("Boletín 20-141 EXTRA XI:  10 de Noviembre de 2026 REDESMA").month == 11
    assert spanish_date("Fecha de publicación 16 septiembre, 2026").day == 16
    web = [Job(source="web:x", url=f"https://w/{i}", title="t") for i in range(2)]
    vig = [Job(source="vigia:R", url=f"https://v/{i}", title="t") for i in range(30)]
    board = [Job(source="trabajito", url=f"https://b/{i}", title="t") for i in range(30)]
    out = select_candidates(vig + board + web, total=40, max_curated=15)
    assert len(out) == 40 and out[:2] == web
    assert sum(j.source.startswith("vigia") for j in out) == 15 and sum(j.source == "trabajito" for j in out) == 23


def test_deadline_in_text_takes_latest():
    from jobagent.sources import deadline_in_text
    t = ("Técnico - Samaipata vence el 26 de noviembre 2026 a horas 17:59. Técnico - Tarija vence el 27 de noviembre 2026. "
         "Presentar hasta el lunes 16 de noviembre de 2026.")
    d = deadline_in_text(t)
    assert (d.month, d.day) == (11, 27)
    assert deadline_in_text("sin fechas") is None


def test_directorio_rotation_covers_everyone_in_14_days():
    from datetime import date, timedelta

    from jobagent import directorio
    entries = ([{"nombre": f"A{i}", "prioridad": "alta", "categoria": "x"} for i in range(9)]
               + [{"nombre": f"M{i}", "prioridad": "media", "categoria": "y"} for i in range(14)]
               + [{"nombre": f"B{i}", "prioridad": "baja", "categoria": "z"} for i in range(14)]
               + [{"nombre": "W", "prioridad": "alta", "categoria": "x", "empleo_url": "https://w"}])
    d0 = date(2026, 11, 20)
    days = [directorio.rotation(entries, d0 + timedelta(d)) for d in range(14)]
    seen = {e["nombre"] for day in days for e in day}
    assert len(seen) == 37 and "W" not in seen  # la que tiene página vigilada no entra en la rotación
    assert all(sum(e["prioridad"] == "alta" for e in day) in (4, 5) for day in days)  # alta: día por medio
    assert directorio.watch_pages(entries)[0]["url"] == "https://w"


def test_watch_rss_and_link_pattern():
    rss = """<rss><channel><item><title><![CDATA[PEC Consultant (La Paz, BO)]]></title>
      <link>https://jobs.iadb.org/job/1</link><description><![CDATA[<p>Plazo: hasta el 30 de noviembre de 2026</p>]]></description></item></channel></rss>"""
    assert watch.parse_rss(rss) == [("https://jobs.iadb.org/job/1", "PEC Consultant (La Paz, BO)",
                                     "<p>Plazo: hasta el 30 de noviembre de 2026</p>")]
    html = '<a href="/jobs/1249113">New job: Consultant IDB</a><a href="/about">About</a>'
    assert watch.extract_links(html, "https://www.impactpool.org/countries/Bolivia", link_pattern=r"/jobs/\d+") == [
        ("https://www.impactpool.org/jobs/1249113", "New job: Consultant IDB")]


def test_publish_parcial_keeps_unscored(tmp_path):
    import json as _json

    from jobagent.models import job_to_dict
    from jobagent.plan_mode import publish
    (tmp_path / "state").mkdir()
    a = Job(source="t", url="https://x/a", title="A", description="d" * 300, flags=["vigencia:abierta"])
    b = Job(source="t", url="https://x/b", title="B", description="d" * 300)
    (tmp_path / "state/pending.json").write_text(_json.dumps(
        {"stats": {}, "found": [job_to_dict(a), job_to_dict(b)], "candidates": [a.key, b.key]}))
    (tmp_path / "state/scores.json").write_text(_json.dumps([{"id": a.key, "score": 80, "verdict": "postular_ya"}]))
    out = publish(tmp_path, {"agente": {"confianza_minima": 0}}, parcial=True)
    assert out["recomendadas"] == 1 and out["pendientes"] == 1
    left = _json.loads((tmp_path / "state/pending.json").read_text())
    assert left["candidates"] == [b.key] and len(left["found"]) == 1


def test_curated_never_takes_all_slots_but_fills_leftovers():
    from jobagent.filters import select_candidates
    vig = [Job(source="vigia:R", url=f"https://v/{i}", title="t") for i in range(20)]
    board = [Job(source="linkedin", url=f"https://b/{i}", title="t") for i in range(20)]
    out = select_candidates(vig + board, total=10, max_curated=20)
    assert sum(j.source == "linkedin" for j in out) == 5 and len(out) == 10
    out = select_candidates(vig + board[:2], total=10, max_curated=20)  # pocos portales: el vigía completa
    assert len(out) == 10 and sum(j.source == "linkedin" for j in out) == 2


def test_find_emails_skips_non_apply_addresses():
    from jobagent.http import find_emails
    assert find_emails("Escribe a rrhh@bid.org o accommodations@iadb.org, noreply@x.com") == ["rrhh@bid.org"]


def _fake_http(html, status=200):
    from types import SimpleNamespace
    resp = SimpleNamespace(status_code=status, headers={"content-type": "text/html"}, content=html.encode(), text=html)
    return SimpleNamespace(get=lambda url: resp)


def test_validate_detects_closed_and_expired():
    from datetime import datetime, timezone
    from jobagent.validate import validate
    now = datetime(2026, 11, 23, tzinfo=timezone.utc)
    j = Job(source="web:x", url="https://www.impactpool.org/jobs/1230232", title="UNICEF")
    page = "<p>Consultant level Speaks Spanish Application deadline: August 13, 2026 Closed Summary by Impactpool</p>"
    assert validate(j, _fake_http(page), now=now) == "cerrada"
    j2 = Job(source="web:x", url="https://x/2", title="T")
    assert validate(j2, _fake_http("<p>Plazo: hasta el 10 de octubre de 2026</p>"), now=now) == "cerrada"
    j3 = Job(source="web:x", url="https://x/3", title="T")
    assert validate(j3, _fake_http("<p>Application deadline: November 27, 2026 Closing soon Apply</p>"), now=now) == "abierta"
    assert j3.valid_through.day == 27
    j4 = Job(source="web:x", url="https://x/4", title="T")
    assert validate(j4, _fake_http("<p>Sin fechas</p>"), now=now) == "no_verificada"
    j5 = Job(source="web:x", url="https://x/5", title="T")
    assert validate(j5, _fake_http("", status=404), now=now) == "no_verificada"


def test_publish_only_recommends_verified_open(tmp_path):
    import json as _json

    from jobagent.models import job_to_dict
    from jobagent.plan_mode import publish
    (tmp_path / "state").mkdir()
    ok = Job(source="t", url="https://x/ok", title="OK", flags=["vigencia:abierta"])
    unk = Job(source="t", url="https://x/unk", title="UNK", flags=["vigencia:no_verificada"])
    shut = Job(source="t", url="https://x/shut", title="SHUT", flags=["vigencia:cerrada"])
    low = Job(source="t", url="https://x/low", title="LOW", flags=["vigencia:no_verificada"])
    (tmp_path / "state/pending.json").write_text(_json.dumps(
        {"stats": {}, "found": [job_to_dict(ok), job_to_dict(unk), job_to_dict(shut), job_to_dict(low)],
         "candidates": [ok.key, unk.key, shut.key, low.key]}))
    (tmp_path / "state/scores.json").write_text(_json.dumps(
        [{"id": ok.key, "score": 80, "verdict": "postular_ya"}, {"id": unk.key, "score": 90, "verdict": "postular_ya"},
         {"id": shut.key, "score": 85, "verdict": "postular_ya"}, {"id": low.key, "score": 55, "verdict": "parcial"}]))
    out = publish(tmp_path, {"agente": {"confianza_minima": 0}})
    assert [t["titulo"] for t in out["top"]] == ["OK"]
    rows = _json.loads((tmp_path / "output/sheet_rows.json").read_text())
    assert any(r[-1].startswith("SIN VERIFICAR") for r in rows)
    assert not any(r[4] in ("SHUT", "LOW") for r in rows)  # ni cerradas ni sin verificar de menos de 60


def test_validate_flags_ghost_jobs_with_auto_renewed_deadline():
    from datetime import datetime, timezone
    from jobagent.validate import validate
    now = datetime(2026, 11, 23, tzinfo=timezone.utc)
    page = ('<script type="application/ld+json">{"@type":"JobPosting","datePosted":"2026-03-31T14:03:33Z",'
            '"validThrough":"2026-12-23T23:59:59Z"}</script><p>Fecha de publicación 31 mar 2026 Vigente hasta 23 dic 2026</p>')
    j = Job(source="web:x", url="https://cazvid.com/empleo/x", title="T")
    assert validate(j, _fake_http(page), now=now) == "cerrada"
    assert "oferta_fantasma_publicada_hace_mas_de_60_dias" in j.flags


def test_validate_audit_fixes_never_false_open():
    """Hallazgos de la auditoría del 24-11-2026: ninguno de estos casos puede salir "abierta"."""
    from datetime import datetime, timezone
    from jobagent.filters import merge_duplicates
    from jobagent.validate import validate
    now = datetime(2026, 11, 23, tzinfo=timezone.utc)
    casos = [
        "<p>Plazo de postulación: 10 de noviembre de 2026. Contrato hasta el 31 de diciembre de 2027.</p>",
        "<p>Inicio de labores: 15 de diciembre de 2026</p>",
        "<p>This role has been filled. Posted 3 days ago</p>",
        "<p>Applications have closed. Posted 2 days ago</p>",
    ]
    for i, page in enumerate(casos):
        j = Job(source="web:x", url=f"https://x/a{i}", title="T")
        assert validate(j, _fake_http(page), now=now) != "abierta", page
    j = Job(source="web:x", url="https://x/naive", title="T", posted_at=datetime(2026, 11, 20))
    assert validate(j, _fake_http("<p>Analista</p>"), now=now) == "abierta"  # fecha sin zona ya no se cae
    a = Job(source="trabajito", url="https://x/1", title="Analista")
    b = Job(source="trabajito", url="https://x/2", title="Analista")
    assert len(merge_duplicates([a, b])) == 2  # sin empresa no se pisan


def test_workable_api():
    # Jalasoft publica en Workable (09-12-2026); su web y la página de Workable rechazan lectores automáticos, la API JSON no
    import json as _json
    data = _json.dumps({"jobs": [
        {"title": "Contador Junior", "url": "https://apply.workable.com/j/AAA", "city": "Cochabamba", "country": "Bolivia",
         "published_on": "2026-11-21", "description": "<p>Contabilidad IFRS, inglés avanzado</p>"},
        {"title": "Visto", "url": "https://apply.workable.com/j/BBB", "country": "Colombia"}]})
    nuevas, todas = watch.workable_jobs(data, {"name": "Jalasoft", "org": "Jalasoft"}, lambda u: u.endswith("BBB"))
    assert len(todas) == 2 and len(nuevas) == 1
    j = nuevas[0]
    assert (j.title, j.country, j.location, j.company) == ("Contador Junior", "BO", "Cochabamba, Bolivia", "Jalasoft")
    assert "IFRS" in j.description and j.posted_at.date().isoformat() == "2026-11-21"


def test_vigia_pc_no_copa_los_cupos_de_la_busqueda_web():
    from jobagent.filters import select_candidates
    pc = [Job(source="web:vigia_pc:CAF", url=f"https://caf/{i}", title="t") for i in range(10)]
    claude = [Job(source="web:finanzas", url="https://w/1", title="t")]
    vig = [Job(source="vigia:Etika", url=f"https://e/{i}", title="t") for i in range(5)]
    out = select_candidates(claude + vig + pc, total=10, max_curated=5)
    assert out[0].url == "https://w/1" and sum(j.source.startswith("web:vigia_pc") for j in out) <= 5


def test_buena_sin_cupo_no_se_marca_vista(tmp_path):
    import json as _json

    from jobagent.models import job_to_dict
    from jobagent.plan_mode import publish
    from jobagent.store import Store
    (tmp_path / "state").mkdir()
    a = Job(source="t", url="https://x/a", title="A", description="d" * 300, flags=["vigencia:abierta"])
    buena = Job(source="t", url="https://x/b", title="B", description="d" * 300, prefilter_score=20)
    floja = Job(source="t", url="https://x/c", title="C", description="d" * 300, prefilter_score=2)
    (tmp_path / "state/pending.json").write_text(_json.dumps(
        {"stats": {}, "found": [job_to_dict(j) for j in (a, buena, floja)], "candidates": [a.key]}))
    (tmp_path / "state/scores.json").write_text(_json.dumps([{"id": a.key, "score": 50, "verdict": "parcial"}]))
    publish(tmp_path, {"agente": {"confianza_minima": 0}})
    s = Store(tmp_path / "state/jobs.db")
    assert s.is_seen("https://x/a") and s.is_seen("https://x/c") and not s.is_seen("https://x/b")


def test_wp_jobs_evaluar():
    # *.evaluar.com: /job-listings/ muestra solo 10; la API de WordPress trae todas (Mercantil: 19 el 09-12-2026)
    import json as _json
    data = _json.dumps([
        {"link": "https://postulate.evaluar.com/trabajo/analista-1/", "date": "2026-11-26T15:46:00",
         "title": {"rendered": "ANALISTA DE PREVENCI&#211;N"}, "content": {"rendered": "<p>Plazo: hasta el 30 de diciembre de 2026</p>"},
         "meta": {"_job_location": "LA PAZ", "_application": "rrhh@bmsc.com.bo", "_company_name": "BANCO MERCANTIL SANTA CRUZ", "_filled": 0}},
        {"link": "https://postulate.evaluar.com/trabajo/cubierta/", "title": {"rendered": "X"}, "meta": {"_filled": 1}}])
    nuevas, todas = watch.wp_jobs(data, {"name": "Mercantil", "org": "Mercantil"}, lambda u: False)
    assert len(todas) == 1 and len(nuevas) == 1
    j = nuevas[0]
    assert (j.title, j.company, j.location) == ("ANALISTA DE PREVENCIÓN", "BANCO MERCANTIL SANTA CRUZ", "La Paz, Bolivia")
    assert j.apply_emails == ["rrhh@bmsc.com.bo"] and j.valid_through.date().isoformat() == "2026-12-30"


def test_linkedin_pagina_y_prioriza(monkeypatch):
    # 10-12-2026: antes solo se leía la primera página de 10 por búsqueda
    from types import SimpleNamespace

    from jobagent.sources import linkedin
    monkeypatch.setattr(linkedin.time, "sleep", lambda s: None)

    def card(i, title, loc):
        return (f'<div class="base-card" data-entity-urn="urn:li:jobPosting:{i}"><h3 class="base-search-card__title">{title}</h3>'
                f'<span class="job-search-card__location">{loc}</span></div>')
    pag1 = "".join(card(i, "Cajero", "Santa Cruz, Bolivia") for i in range(1, 10)) + card(10, "Vendedor", "La Paz")
    pag2 = card(11, "Analista financiero", "La Paz, Bolivia") + card(12, "Cajero", "Santa Cruz")  # < 5: última
    pedidos = []

    def text(url):
        pedidos.append(url)
        if "jobPosting/" in url:
            return f"<h1>{url.rsplit('/', 1)[1]}</h1>"
        return pag1 if "start=0" in url else pag2 if "start=10" in url else ""
    prof = {"keywords": ["analista"], "ciudades": ["La Paz"], "excluir_titulo": ["vendedor"]}
    jobs = linkedin.fetch({"queries": ["finanzas"], "paginas": 5, "max_details": 3}, prof, SimpleNamespace(text=text), lambda u: False)
    assert any("start=10" in u for u in pedidos) and not any("start=20" in u for u in pedidos)  # p2 trajo < 5: corta
    assert [j.url.rsplit("/", 1)[1] for j in jobs][0] == "11"  # el analista de La Paz se abre primero
    assert not any("jobPosting/10" in u for u in pedidos)  # "Vendedor" excluido antes de abrir


def test_linkedin_busca_empresas_objetivo(monkeypatch):
    # 10-12-2026: "Especialista de Gestión Integral de Riesgos" del BNB no usa palabras clave; se busca por empresa
    from jobagent.sources import linkedin
    monkeypatch.setattr(linkedin.time, "sleep", lambda s: None)

    def card(i, title, comp):
        return (f'<div class="base-card" data-entity-urn="urn:li:jobPosting:{i}"><h3 class="base-search-card__title">{title}</h3>'
                f'<h4 class="base-search-card__subtitle">{comp}</h4><span class="job-search-card__location">La Paz</span></div>')
    pagina = (card(1, "Especialista de Gestión Integral de Riesgos", "Banco Nacional de Bolivia S.A.")
              + card(2, "Data Scientist", "BCP Banco de Crédito de Bolivia S.A.") + card(3, "Cajero", "Otra Empresa SRL"))

    def text(url):
        if "jobPosting/" in url:
            return f"<h1>{url.rsplit('/', 1)[1]}</h1>"
        return pagina if "keywords=Banco" in url and "start=0" in url else ""
    prof = {"keywords": ["analista"], "empresas_objetivo": ["Banco Nacional de Bolivia|BNB", "Banco de Crédito de Bolivia|BCP"]}
    src = {"queries": [], "empresas_por_dia": 2, "max_details": 10}
    jobs = linkedin.fetch(src, prof, SimpleNamespace(text=text), lambda u: False)
    assert sorted(j.url.rsplit("/", 1)[1] for j in jobs) == ["1", "2"]  # la de otra empresa no se abre


def test_tanda_empresas_rota_y_cubre_todas():
    from jobagent.sources.linkedin import tanda_empresas
    prof = {"empresas_objetivo": [f"Empresa {c}" for c in "ABCDEFG"]}
    vistas = {n for d in range(3) for n, _ in tanda_empresas(prof, 3, 700000 + d)}
    assert len(vistas) == 7


def test_empresa_objetivo_pasa_el_prefiltro_sin_palabras_clave():
    prof = {"keywords": ["finanzas"], "empresas_objetivo": ["Banco Nacional de Bolivia|BNB", "EY|Ernst & Young"]}
    a = Job(source="linkedin", url="a", title="Especialista de Gestión Integral de Riesgos", company="BNB", country="BO")
    b = Job(source="linkedin", url="b", title="Especialista de Gestión Integral de Riesgos", company="Keyence", country="BO")
    out = prefilter([a, b], prof)
    assert [j.url for j in out] == ["a"] and "empresa_objetivo" in out[0].flags  # "ey" de Keyence no cuenta


def test_informe_semanal(tmp_path):
    import sqlite3
    from datetime import datetime, timedelta, timezone

    from jobagent.informe import generar
    hoy = datetime(2026, 12, 13, 12, tzinfo=timezone.utc)
    (tmp_path / "state").mkdir(); (tmp_path / "config").mkdir()
    (tmp_path / "config/convocatorias_anuales.yaml").write_text(
        '- {programa: "BM YPP", ventana: "sept-2027", ajuste: alta}\n', encoding="utf-8")
    db = sqlite3.connect(str(tmp_path / "state/jobs.db"))
    db.execute("CREATE TABLE jobs(key,url,source,title,company,first_seen,score,trust,status,data)")
    filas = [("1", "Analista de Riesgos", "Banco Nacional de Bolivia S.A.", 1, 80, (hoy + timedelta(days=5)).isoformat()),
             ("2", "Oficial", "Banco Nacional de Bolivia S.A.", 2, None, ""),
             ("3", "Oficial 2", "Banco Nacional de Bolivia S.A.", 3, None, ""),
             ("4", "Viejo", "Otra", 20, 40, "")]
    for k, t, c, dias, s, vt in filas:
        d = {"title": t, "company": c, "url": f"u{k}", "valid_through": vt}
        db.execute("INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?,?)",
                   (k, f"u{k}", "linkedin", t, c, (hoy - timedelta(days=dias)).isoformat(), s, 60, "visto", json.dumps(d)))
    db.commit(); db.close()
    prof = {"empresas_objetivo": ["Banco Nacional de Bolivia|BNB", "KPMG"], "agente": {"puntaje_minimo": 65}}
    wb = lambda url: {"projects": {"P1": {"project_name": "Agua", "status": "Pipeline", "url": "x"}}} if "Pipeline" in url else {}
    md = generar(tmp_path, prof, hoy=hoy, http_get=wb)
    assert "Ofertas nuevas vistas: **3**" in md
    assert "empezaron a contratar" in md and "Banco Nacional de Bolivia S.A. (3)" in md
    assert "**Banco Nacional de Bolivia**" in md and "Sin ofertas vistas en 30 días: KPMG" in md
    assert "18-12 · **80** Analista de Riesgos" in md
    assert "[alta] Agua" in md and "BM YPP: sept-2027" in md
