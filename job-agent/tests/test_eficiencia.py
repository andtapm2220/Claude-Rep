"""Cambios del 21-12-2026: menos evaluaciones inútiles y más cobertura de Facebook."""
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from jobagent.filters import descarte_previo
from jobagent.models import Job, canon_url

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import facebook_local  # noqa: E402

REPORTE = """💼 Reporte semanal 🔴 cierra en 3 días o menos · 🟠 hasta 7 · ⚪ sin plazo publicado BOLIVIA
Analistas: ⚪ CM 181 - ANALISTA DE RIESGO [NUEVA] (Evaluar · El Alto, La Paz, Bolivia · vía LinkedIn · publicado 8-dic ·
sin plazo publicado): https://bo.linkedin.com/jobs/view/cm-181-analista-de-riesgo-at-evaluar-4499864662
INTERNACIONAL Economistas: 🔴 Expert (Capital Flow Management) (MCMCF) (Fondo Monetario Internacional · USA, Washington DC ·
publicado 1-dic · cierra 23-dic (3 días)): https://imf.example/job/R10080
🟢 Director (FIN) (FMI · USA, Washington DC · publicado 7-dic · cierra 12-ene (23 días)): https://imf.example/job/R10106"""


def test_reporte_se_separa_en_ofertas():
    r = facebook_local.separar_reporte(REPORTE, datetime(2026, 12, 20, tzinfo=timezone.utc), "x")
    assert [x["organization"] for x in r] == ["Evaluar", "Fondo Monetario Internacional", "FMI"]
    assert r[0]["title"] == "CM 181 - ANALISTA DE RIESGO" and r[0]["url"] == "https://www.linkedin.com/jobs/view/4499864662"
    assert r[1]["title"] == "Expert (Capital Flow Management) (MCMCF)"
    assert [x["deadline"] for x in r] == ["", "2026-12-23", "2027-01-12"]
    assert canon_url(r[0]["url"]) == r[0]["url"]
    assert facebook_local.separar_reporte("Convocatoria analista https://a.b", datetime.now(timezone.utc), "x") == []


def _job(title, source="linkedin", pre=9.0, flags=()):
    return Job(source=source, url="https://a.b/1", title=title, prefilter_score=pre, flags=list(flags))


def test_descarte_previo():
    assert descarte_previo(_job("Senior Java Developer")) == "otro_oficio"
    assert descarte_previo(_job("Analista de riesgos de software")) == ""
    assert descarte_previo(_job("Sales Controller Specialist")) == ""
    assert descarte_previo(_job("Pasante de finanzas")) == "junior"
    assert descarte_previo(_job("Contador", flags=["otra_ciudad"])) == "otra_ciudad"
    assert descarte_previo(_job("Jefe de finanzas", "web:facebook", 5.9)) == "poco_afin"
    assert descarte_previo(_job("Jefe de finanzas", "linkedin", 5.9)) == ""
    rep = "republicada:1x desde 2026-12-01; puntaje anterior {}"
    assert descarte_previo(_job("Analista", flags=[rep.format(30)])) == "ya_evaluada"
    assert descarte_previo(_job("Analista", flags=[rep.format(72)])) == ""


def test_recolectar_no_carga_anthropic():
    cod = "import sys; from jobagent.sources import all_fetchers; import jobagent.plan_mode; all_fetchers(); assert 'anthropic' not in sys.modules"
    subprocess.run([sys.executable, "-c", cod], cwd=ROOT, check=True)


def test_reporte_lee_la_convocatoria_completa():
    from types import SimpleNamespace

    from jobagent.plan_mode import _descripcion_completa
    html = '<h2 class="top-card-layout__title">X</h2><div class="description__text">Requisitos: economista</div>'
    http = SimpleNamespace(text=lambda u: html)
    assert "Requisitos: economista" in _descripcion_completa("https://www.linkedin.com/jobs/view/4499864662", http, "corta")


def test_validacion_en_paralelo_cubre_todas(monkeypatch):
    from jobagent import plan_mode, validate
    monkeypatch.setattr(validate, "validate", lambda j, http, max_age_days: "abierta" if "a.b" in j.url else "cerrada")
    js = [Job(source="x", url=f"https://{h}/{i}", title="t") for h in ("a.b", "c.d") for i in range(3)]
    assert sorted(plan_mode._validar_en_paralelo(js, 21).values()) == ["abierta"] * 3 + ["cerrada"] * 3


def test_avisos_viejos_en_imagen_no_entran():
    from jobagent.sources.watch import _archivo_viejo
    hoy = datetime(2026, 12, 21)
    for viejo in ("/uploads/2020/03/CONVOCATORIA-COOP.png", "/ixy/2024/06/CONSULTORIA-AI-28.06.24.png",
                  "/convocatorias/convocatoria26022026.pdf"):
        assert _archivo_viejo(viejo, hoy), viejo
    for vigente in ("/uploads/2026/12/040-ANALISTA.jpg", "/files/TDR-ASISTENTE.pdf", "/uploads/2026/11/Convocatoria-70.png"):
        assert not _archivo_viejo(vigente, hoy), vigente


def test_llamada_colgada_no_traba_la_tarea():
    import time

    import pytest
    assert facebook_local.con_limite(lambda: 7, 5) == 7
    with pytest.raises(TimeoutError):
        facebook_local.con_limite(lambda: time.sleep(5), 0.1)
    with pytest.raises(KeyError):
        facebook_local.con_limite(lambda: {}["x"], 5)
