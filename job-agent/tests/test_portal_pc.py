"""Computrabajo lo baja la PC: en la nube compite como portal y se valida sin abrir la página."""
from datetime import datetime, timezone

from jobagent.filters import prefilter
from jobagent.models import Job
from jobagent.sources.computrabajo import fecha
from jobagent.validate import validate


def test_oferta_de_portal_bajada_por_la_pc():
    j = Job(source="web:portal_pc:computrabajo", url="https://bo.computrabajo.com/ofertas-de-trabajo/x",
            title="Analista financiero", location="Tarija", description="Analista financiero. " * 20,
            posted_at=datetime.now(timezone.utc))
    assert validate(j, http=None) == "abierta"  # sin tocar la red
    assert prefilter([j], {"ciudades": ["La Paz"]}) == []  # como portal, respeta el filtro de ciudad


def test_fecha_de_computrabajo_sin_anio():
    hoy = datetime(2027, 1, 5, tzinfo=timezone.utc)
    assert fecha("14 de diciembre", hoy).date().isoformat() == "2026-12-14"
    assert fecha("2 de enero", hoy).date().isoformat() == "2027-01-02"
