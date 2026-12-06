"""Vigía del sistema ERA del Depto. de Estado (embajada de EE. UU.): POST de búsqueda, identidad por ?jnum y vigencia.
Las páginas de tests/fixtures son copias reales (dic-2026)."""
from datetime import datetime, timedelta, timezone
from pathlib import Path

from jobagent.models import Job, canon_url
from jobagent.sources import watch
from jobagent.validate import deadlines_in, validate

FX = Path(__file__).parent / "fixtures"
BO = timezone(timedelta(hours=-4))
PAGE = "https://erajobs.state.gov/dos-era/bol/vacancysearch/searchVacancies.hms"


def _html(name):
    return (FX / name).read_text(encoding="utf-8", errors="ignore")


def test_cada_vacante_tiene_su_propia_identidad():
    a = "https://erajobs.state.gov/dos-era/vacancy/viewVacancyDetail.hms?_ref=aaa&returnToSearch=true&jnum=79606&orgId=162"
    b = "https://erajobs.state.gov/dos-era/vacancy/viewVacancyDetail.hms?_ref=bbb&jnum=79606"
    c = "https://erajobs.state.gov/dos-era/vacancy/viewVacancyDetail.hms?_ref=aaa&jnum=79607"
    assert canon_url(a) == canon_url(b)  # el token de sesión no cuenta
    assert canon_url(a) != canon_url(c)  # el número de vacante sí
    assert Job(source="x", url=a, title="t").key != Job(source="x", url=c, title="t").key


def test_la_canonizacion_sigue_descartando_el_ruido():
    assert canon_url("https://www.linkedin.com/jobs/view/123?refId=abc&trackingId=x#frag") == "https://www.linkedin.com/jobs/view/123"
    assert canon_url("https://x.org/a?utm_source=m") == "https://x.org/a"
    assert canon_url("https://x.org/a#cambio-2026-12-01").endswith("#cambio-2026-12-01")


def test_lista_de_resultados_da_las_tres_vacantes():
    links = watch.extract_links(_html("era_resultados.html"), PAGE, None, "jnum=")
    urls = [watch.era_clean_url(u) for u, _ in links]
    assert len(urls) == 3
    assert all("_ref" not in u and "returnToSearch" not in u for u in urls)
    assert any("jnum=79606" in u for u in urls)


class _FakeHttp:
    delay, timeout = 0, 5

    def __init__(self):
        self.posted = None
        self.s = self

    def text(self, url):
        return _html("era_resultados.html").replace("3 records found", "0 records found")

    def _wait(self, url):
        pass

    def post(self, url, data=None, timeout=None):
        self.posted = (url, data)

        class R:
            text = _html("era_resultados.html")

            def raise_for_status(self):
                pass

        return R()


def test_la_busqueda_va_por_post_con_el_token_de_la_sesion():
    h = _FakeHttp()
    html = watch.era_search_html(PAGE, h)
    assert "3 records found" in html
    url, data = h.posted
    assert url.endswith("/dos-era/vacancysearch/searchVacancies.hms")
    assert data["_ref"] and "vacancySearchCriteria.keyword" in data


def test_ficha_de_la_vacante_y_vigencia_abierta():
    class H:
        def text(self, url):
            return _html("era_budget_analyst.html")

        def get(self, url):
            class R:
                status_code = 200
                headers = {"content-type": "text/html"}
                content = b""
                text = _html("era_budget_analyst.html")

            return R()

    j = watch.era_job("https://erajobs.state.gov/dos-era/vacancy/viewVacancyDetail.hms?_ref=x&jnum=79606&orgId=162", H(), "vigia:Estados Unidos")
    assert j.title == "Budget Analyst"
    assert j.company == "U.S. Embassy La Paz"
    assert j.valid_through == datetime(2026, 12, 18, 23, 59, tzinfo=BO)
    assert "_ref" not in j.url and "jnum=79606" in j.url
    assert validate(j, H(), now=datetime(2026, 12, 6, tzinfo=timezone.utc)) == "abierta"
    assert validate(j, H(), now=datetime(2026, 12, 19, 12, tzinfo=timezone.utc)) == "cerrada"


def test_el_periodo_abierto_se_lee_en_formato_estadounidense():
    d = deadlines_in("Open Period:\n12/04/2026\t\t-\n12/18/2026\nFormat MM/DD/YYYY")
    assert datetime(2026, 12, 18, 23, 59, tzinfo=BO) in d
