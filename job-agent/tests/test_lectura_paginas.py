"""Fallas de lectura encontradas el 21-12-2026."""
from datetime import datetime, timezone

from jobagent.http import Blocked
from jobagent.models import Job
from jobagent.sources import deadline_in_text
from jobagent.sources.watch import _lines, changed_job, extract_links
from jobagent.validate import validate

NOW = datetime(2026, 12, 21, tzinfo=timezone.utc)


class Bloqueado:
    def get(self, url, **kw):
        raise Blocked(url)


def test_enlace_con_comillas_y_dominio_repetido():
    html = ('<a href="&quot;/cebem.org/boletin/2026/GIZ_58/boletin.html&quot;">Convocatoria GIZ</a>'
            '<a href="https://cebem.org/boletin/2027/OXFAM_1/boletin.html">Convocatoria Oxfam</a>')
    urls = [u for u, _ in extract_links(html, "https://cebem.org/?page_id=12999", link_pattern=r"/boletin/20(?:2[6-9]|[3-9]\d)/")]
    assert urls == ["https://cebem.org/boletin/2026/GIZ_58/boletin.html", "https://cebem.org/boletin/2027/OXFAM_1/boletin.html"]


def test_plazo_partido_en_renglones():
    d = deadline_in_text("Envía tu oferta \nhasta las 16:00 horas del lunes, 4  de enero de 2027\n, al correo")
    assert d.date().isoformat() == "2027-01-04"
    assert deadline_in_text("Contrato\nhasta el 31 de diciembre de 2027") is None


def test_cotizacion_del_dolar_no_es_vacante():
    pag = {"url": "https://x.bo/empleo", "name": "X"}
    est = {}
    base = "<p>Trabaja con nosotros en la cooperativa</p>"
    changed_job(pag, base + "<p>Oficial 11.74 Fubode IFD</p>", est)
    assert changed_job(pag, base + "<p>Oficial 11.75 Fubode IFD</p><p>Compra 11.75 Venta 11.85</p>", est) is None
    assert any("Oficial de Crédito" in x for x in _lines("<p>Oficial de Crédito, sueldo 4.500,50</p>").values())


def test_aviso_solo_en_imagen():
    pag = {"url": "https://u.bo/empleo/", "name": "U"}
    est = {}
    changed_job(pag, "<p>Trabaja con nosotros en U</p>", est)
    j = changed_job(pag, '<p>Trabaja con nosotros en U</p><img src="/up/040-ANALISTA-DE-RIESGOS-INTEGRALES-300x200.png"><img src="/up/logo.png">', est)
    assert "ANALISTA DE RIESGOS INTEGRALES" in j.title and "https://u.bo/up/040-" in j.description and "logo" not in j.description


def test_lo_que_leyo_la_pc_vale_si_la_nube_esta_bloqueada():
    def job(src, dia):
        return Job(source=src, url="https://trabajando.com.bo/1", title="Analista", description="Analista de riesgos",
                   valid_through=datetime(2026, 12, dia, tzinfo=timezone.utc))
    assert validate(job("web:vigia_pc:Trabajando", 30), Bloqueado(), now=NOW) == "abierta"
    assert validate(job("web:vigia_pc:Trabajando", 11), Bloqueado(), now=NOW) == "cerrada"
    assert validate(job("linkedin", 30), Bloqueado(), now=NOW) == "no_verificada"
