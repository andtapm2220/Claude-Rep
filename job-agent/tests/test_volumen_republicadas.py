"""Salud por volumen típico y ofertas republicadas (mecanismos tomados de jobtrawl)."""
from jobagent.models import Job
from jobagent.plan_mode import marcar_republicadas
from jobagent.sources.watch import health_report, volumen_caido
from jobagent.store import Store


def test_volumen_caido_solo_si_tres_corridas_bajo_lo_tipico():
    assert volumen_caido([5, 6, 5, 4, 0, 0, 0]) == 5
    assert volumen_caido([5, 6, 5, 4, 0, 3, 0]) is None  # una corrida normal en medio: no es rotura
    assert volumen_caido([1, 0, 1, 1, 0, 0, 0]) is None  # página chica que suele estar vacía
    assert volumen_caido([5, 0, 0, 0]) is None  # poca historia


def test_reporte_marca_pagina_que_abre_pero_no_trae_nada():
    estado = {"https://banco.bo/empleos": {"nombre": "Banco X", "tipo": "enlaces", "fallos": 0,
                                           "hist": [4, 5, 4, 6, 0, 0, 0]},
              "https://seguro.bo/rrhh": {"nombre": "Seguro Y", "tipo": "cambio", "fallos": 0,
                                         "hist": [80, 82, 81, 80, 9, 9, 9]}}
    rep = health_report(estado, "2026-12-08")
    assert "2 con problemas" in rep and "Banco X: abre, pero 0 enlaces" in rep and "Seguro Y: abre, pero 9 renglones" in rep


def test_republicada_lleva_fecha_y_puntaje_anterior(tmp_path):
    s = Store(tmp_path / "j.db")
    viejo = Job(source="linkedin", url="https://a.bo/1", title="Analista Financiero - La Paz", company="Banco Unión S.A.")
    viejo.score = 78
    s.save(viejo)
    nuevo = Job(source="vigia", url="https://b.bo/2", title="ANALISTA FINANCIERO", company="Banco Unión")
    otro = Job(source="vigia", url="https://b.bo/3", title="Analista Financiero", company="")
    marcar_republicadas([nuevo, otro], s.anteriores())
    assert any(f.startswith("republicada:1x desde") and "puntaje anterior 78" in f for f in nuevo.flags)
    assert not any(f.startswith("republicada") for f in otro.flags)


def test_solo_pc_va_a_la_pc_o_a_la_busqueda_web():
    from jobagent import directorio
    e = [{"nombre": "CAF", "empleo_url": "https://caf.com/empleo", "solo_pc": "si", "prioridad": "alta", "categoria": "x"},
         {"nombre": "BNB", "empleo_url": "https://bnb.evaluar.com/", "prioridad": "alta", "categoria": "x"}]
    assert [p["name"] for p in directorio.watch_pages(e)] == ["BNB"]                 # la nube no intenta CAF
    assert [p["name"] for p in directorio.watch_pages(e, solo_pc=True)] == ["CAF"]  # la PC sí
    assert [x["nombre"] for x in directorio.everyone(e)] == ["CAF"]                  # sin PC reciente: búsqueda web
    e[0]["_pc"] = True
    assert directorio.everyone(e) == []                                              # con PC activa: no se busca
