"""Cambios del 08-12-2026: rotación diaria de empleadores de prestigio y Facebook desde la PC."""
from datetime import date, datetime, timedelta, timezone

from jobagent.directorio import rotation
from jobagent.models import Job
from jobagent.validate import validate


def test_prestigio_sale_todos_los_dias():
    entradas = [{"nombre": f"Embajada {i}", "categoria": "embajadas", "prioridad": "baja"} for i in range(10)]
    entradas += [{"nombre": f"Minera {i}", "categoria": "mineras", "prioridad": "baja"} for i in range(10)]
    entradas += [{"nombre": "Coops", "categoria": "embajadas", "prioridad": "mensual"}]
    for d in range(7):
        hoy = date(2026, 12, 1) + timedelta(days=d)
        nombres = {e["nombre"] for e in rotation(entradas, hoy)}
        assert all(f"Embajada {i}" in nombres for i in range(10))   # prestigio: todos, todos los días
        assert sum(n.startswith("Minera") for n in nombres) < 10     # el resto sigue rotando
        assert "Coops" not in nombres or hoy.toordinal() % 30 == 0   # mensual se respeta


class SinRed:
    def get(self, url, **kw):
        raise AssertionError(f"no debe abrir Facebook desde la nube: {url}")


def test_facebook_se_valida_con_el_texto_del_post():
    ahora = datetime(2026, 12, 8, 12, tzinfo=timezone.utc)
    j = Job(source="web:facebook", url="https://www.facebook.com/photo/?fbid=1", title="Convocatoria",
            description="Convocatoria analista financiero. Plazo de postulación hasta el 20/12/2026.",
            posted_at=ahora - timedelta(days=2))
    assert validate(j, SinRed(), now=ahora) == "abierta"
    assert j.valid_through and j.valid_through.date() == date(2026, 12, 20)


def test_fotos_de_facebook_no_colisionan():
    from jobagent.models import canon_url
    a = canon_url("https://www.facebook.com/photo/?fbid=111&set=a.1")
    b = canon_url("https://www.facebook.com/photo/?fbid=222&set=a.1")
    assert a != b
