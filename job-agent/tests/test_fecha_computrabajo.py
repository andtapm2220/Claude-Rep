"""Computrabajo escribe '14 de noviembre' (sin año) en las ofertas de más de una semana."""
from datetime import datetime, timezone

from jobagent.sources.computrabajo import fecha


def test_fecha_de_computrabajo_sin_anio():
    hoy = datetime(2027, 1, 5, tzinfo=timezone.utc)
    assert fecha("14 de diciembre", hoy).date().isoformat() == "2026-12-14"
    assert fecha("2 de enero", hoy).date().isoformat() == "2027-01-02"
