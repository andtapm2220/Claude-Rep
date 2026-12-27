"""Cómo llega la mercadería de China a la tienda, y en qué punto de esa cadena la ven los datos.

    python cadena.py bajar     precio por kilo de lo que China vende a Bolivia y a Perú, y de lo que Perú, Brasil y Argentina registran (Comtrade; lento)
    python cadena.py           las cuentas
    python cadena.py prueba

Describe el mercado, no a nadie en particular. Que Bolivia declare menos valor que Perú por el mismo código es una señal, no una prueba de subvaluación:
el INE pesa con empaque y Perú sin empaque, y un mismo código junta mercadería cara y barata. Por eso se mira contra productos de control.
Leído a mano: cadena_etapas.csv, cadena_casos.csv y cadena_redes.csv.
"""
import re
import sys
import time
from itertools import product

import duckdb
import numpy as np
import pandas as pd

import contrabando as C
from contrabando import AQUI, INE, SALIDA

CHINA = "despai ilike '%china%' and despai not ilike '%taiw%'"
IVA = .13 / .87                      # 13% por dentro: 14,94% sobre el valor en frontera más el arancel
GRUPOS = {"Consumo de feria: juguetes, ropa, calzado, bolsos, adornos": "33 42 61 62 63 64 65 66 67 71 91 95 96", "Hogar, electrónica, telas y muebles": "39 52 54 55 60 69 70 76 82 83 85 90 94",
          "Control: químicos, acero, máquinas y vehículos": "28 29 30 31 38 40 72 73 84 87"}
ETIQUETA = {k: g for g, c in GRUPOS.items() for k in c.split()}

# Qué dicen los videos de las tiendas. Cada patrón se revisó leyendo los videos que atrapa
SENALES = [
    ("Se presenta como importador", "Pedido", r"\bimporta(?:dor[ae]?s?|cion|ciones|mos)\b"),
    ("Dice que lo trae de China o muestra una feria o fábrica china", "Pedido", r"\bchina\b|feria de canton|guangzhou|yiwu|shenzhen"),
    ("Ofrece traer cosas a pedido o asesorar una importación", "Pedido", r"importaciones? a pedido|gestionar tus importaciones|cotizacion incluye importacion|suelo americano pasando"),
    ("Anuncia que llegó mercadería o un contenedor", "Llegada", r"nos llego\b|\bllegaron\b|recien llegad\w+|nuevo ingreso|contenedor(?:es)? (?:a importadora|cargado)|llego (?:el nuevo )?contenedor|nueva importacion"),
    ("Vende por mayor, por docena o por caja", "Venta", r"\bpor mayor\b|\bal mayor\b|mayorista\w*|\bdocena\w*|caja cerrada"),
    ("Ofrece precio de importador o directo de fábrica", "Venta", r"directo de fabrica|desde fabrica|direct\w+ de fabrica|precios? de (?:importador\w*|fabrica|mayorista)"),
    ("Envía a otras ciudades", "Venta", r"\benvios?\b"),
    ("Manda a WhatsApp o a escribir", "Venta", r"whatsapp|\bwsp\b|escribenos|escribinos|inbox|mensaje"),
    ("Toma reservas o pedidos", "Venta", r"\breservas?\b|\bpreventa\b|bajo pedido|a pedido"),
    ("Vende en vivo", "Venta", r"\blives?\b|\ben vivo\b(?! desde)"),
    ("Ropa usada o en fardo", "Venta", r"ropa ?americana|\bpacas?\b|\bfardos?\b"),
    ("Ofrece garantía", "Después", r"\bgarantia\b"),
    ("Dice que da factura", "Después", r"con factura|emit\w+ factura|incluye [\w ]{0,40}factura\b|\bfacturamos\b|factura (?:legal|fiscal)|damos factura"),
]


def bajar(anios=(2024, 2019), cuantos=400):
    import importaciones as imp
    h = duckdb.sql(f"select left(nandina, 6) c from {INE} where gestion = {anios[0]} and {CHINA} and kilos > 0 group by 1 order by sum(fro) desc limit {cuantos}").df()["c"].tolist()
    f = []
    for anio, a, (quien, flujo, con) in product(anios, range(0, len(h), 50), (("604,76,32", "M", "156"), ("156", "X", "68,604"))):
        d = imp.comtrade("/public/v1/preview/C/A/HS", motCode=0, partner2Code=0, customsCode="C00", reporterCode=quien, partnerCode=con, flowCode=flujo, period=anio, cmdCode=",".join(h[a:a + 50]))["data"]
        f += [dict(anio=x["refYear"], quien=x["reporterCode"], con=x["partnerCode"], cod=x["cmdCode"], v=x["primaryValue"], kg=x["netWgt"], estimado=x["isNetWgtEstimated"]) for x in d]
        time.sleep(2)
    pd.DataFrame(f).to_parquet(SALIDA / "unitario.parquet", index=False)


def por_kilo(anio=2024):
    """Dólares por kilo del mismo código chino: lo que declara Bolivia, lo que registra Perú y lo que China dice que cobró a cada uno."""
    d = pd.read_parquet(SALIDA / "unitario.parquet")
    d = d[(d["anio"] == anio) & (d["kg"] > 0) & ~d["estimado"].astype(bool)]       # Comtrade rellena pesos que faltan: esos no cuentan
    p = d.assign(p=d["v"] / d["kg"], k=d["quien"].astype(str) + "_" + d["con"].astype(str)).pivot_table(index="cod", columns="k", values="p")
    p = p.rename(columns={"604_156": "peru", "76_156": "brasil", "32_156": "argentina", "156_68": "china_a_bolivia", "156_604": "china_a_peru"})
    b = duckdb.sql(f"""select left(nandina, 6) cod, arg_max(desnan, fro) nombre, sum(fro) usd, sum(fro) / sum(kilos) bolivia, sum(fob) / sum(kilos) bolivia_fob
        from {INE} where gestion = {anio} and {CHINA} and kilos > 0 group by 1""").df().set_index("cod")
    a = pd.read_csv(SALIDA / "aranceles.csv", dtype={"hs6": str}).set_index("hs6")["arancel"]
    r = b.join(p, how="inner").join(a)
    r["grupo"] = r.index.str[:2].map(ETIQUETA).fillna("Otros")
    return r.assign(contra_peru=r["bolivia"] / r["peru"], contra_china=r["bolivia_fob"] / r["china_a_bolivia"], china_cobra=r["china_a_bolivia"] / r["china_a_peru"], peru_china=r["peru"] / r["china_a_peru"])


def con_arancel(r):
    """¿La diferencia crece con el arancel? Parecido de Spearman, azar y casos. Las dos últimas son controles: ahí no debería haber relación."""
    from scipy.stats import spearmanr
    f = []
    for k, que in (("contra_peru", "Bolivia contra Perú"), ("contra_china", "Bolivia contra lo que China dice que cobró"), ("china_cobra", "Control: lo que China cobra a Bolivia contra lo que cobra a Perú"), ("peru_china", "Control: lo que registra Perú contra lo que China dice que cobró")):
        x = r[[k, "arancel"]].dropna()
        s = spearmanr(x[k], x["arancel"])
        f.append(dict(que=que, parecido=float(s.statistic), azar=float(s.pvalue), casos=len(x)))
    return pd.DataFrame(f)


def incentivo():
    """Lo que paga en impuestos quien declara, por cada 100 dólares en frontera. El arancel es de 2022, menos los 5 puntos del DS 5646 y cero donde lo dice el DS 5518."""
    cero = {x[:6] for x in pd.read_csv(AQUI / "arancel_cero.csv", dtype=str)["nandina"]}
    a = pd.read_csv(SALIDA / "aranceles.csv", dtype={"hs6": str}).set_index("hs6")["arancel"]
    f = []
    for que, cod in (("Celulares", "851713"), ("Laptops y tabletas", "847130"), ("Televisores", "852872"), ("Consolas", "950450"), ("Audífonos", "851830"), ("Parlantes", "851822"), ("Juguetes", "950300"), ("Zapatillas de tela", "640411"),
                     ("Calzado de plástico", "640299"), ("Poleras", "610910"), ("Pantalones", "620342"), ("Mochilas y bolsos", "420292"), ("Maquillaje", "330499"), ("Licuadoras y batidoras", "850940"), ("Ollas y sartenes de acero", "732393"), ("Termos", "961700"), ("Motos", "871120")):
        ga = a.get(cod, a.get({"851713": "851712"}.get(cod)))
        f.append(dict(producto=que, cod=cod, antes=ga / 100, ahora=0. if cod in cero else max(0., ga - 5) / 100))
    return pd.DataFrame(f)


def impuesto(ga):
    return (1 + ga) * (1 + IVA) - 1


def por_aduana(desde=2025):
    """China por aduana: dólares por kilo contra lo que pagaría el mismo código en las demás aduanas (1 = igual)."""
    d = duckdb.sql(f"select desadu aduana, nandina, sum(fro) v, sum(kilos) kg from {INE} where gestion >= {desde} and {CHINA} and kilos > 0 group by all").df()
    t = d.groupby("nandina")[["v", "kg"]].transform("sum") - d[["v", "kg"]]
    d["razon"] = (d["v"] / d["kg"] / (t["v"] / t["kg"])).where((d["v"] > 20_000) & (t["v"] > 20_000) & (t["kg"] > 0))
    r = d.groupby("aduana").agg(usd=("v", "sum"), kilos=("kg", "sum"), codigos=("razon", "count"), razon=("razon", "median"))
    return r[(r["usd"] > 20e6) & (r["codigos"] >= 30)].sort_values("usd", ascending=False).reset_index()


def calendario():
    """Kilos que entran cada mes contra el mes promedio (1 = igual), 2016 a 2025 sin 2020: el año del medio."""
    f = {}
    for que, donde in (("Juguetes", "nandina like '9503%'"), ("Adornos de Navidad", "nandina like '9505%'"), ("Mochilas y bolsos", "nandina like '420292%'"), ("Cuadernos", "nandina like '4820%'"), ("Ropa", "left(nandina, 2) in ('61', '62')"), ("Calzado", "nandina like '64%'"), ("Televisores", "nandina like '852872%'")):
        d = duckdb.sql(f"select gestion, mes, sum(kilos) k from {INE} where {donde} and gestion between 2016 and 2025 and gestion <> 2020 group by all").df().pivot(index="gestion", columns="mes", values="k").fillna(0)
        f[que] = d.div(d.mean(axis=1), axis=0).median()
    return pd.DataFrame(f).T


def courier():
    return duckdb.sql(f"""select gestion anio, sum(fro) filter (where desmed = 'COURRIER') courier, sum(kilos) filter (where desmed = 'COURRIER') kilos, sum(fro) filter (where desmed = 'POSTAL') postal,
        sum(fro) filter (where desmed = 'COURRIER' and mes <= 10) courier_10 from {INE} where gestion >= 2018 group by 1 order by 1""").df()


def redes():
    """Cuántos videos y cuántas cuentas dan cada señal. Solo totales: no dice qué cuenta."""
    import tiktok as T
    d = T.tabla()
    t = (d["texto"] + " " + d["encima"]).map(T.normal)
    f = [dict(senal=s, etapa=e, videos=int((m := t.str.contains(p)).sum()), cuentas=d.loc[m, "cuenta"].nunique(), vistas=d.loc[m, "vistas"].median()) for s, e, p in SENALES]
    m = d["precios"].map(bool)
    f.append(dict(senal="Muestra el precio en bolivianos", etapa="Venta", videos=int(m.sum()), cuentas=d.loc[m, "cuenta"].nunique(), vistas=d.loc[m, "vistas"].median()))
    return pd.DataFrame(f), len(d), d["cuenta"].nunique(), d["vistas"].median()


def rastro():
    """De las empresas que se llaman importadoras en alguna fuente, cuántas dejan un rastro público de lo que traen (proveedor, marca que representan o registro)."""
    import cruce
    x = [r for _, r in cruce.grupos() if any(re.search(r"(?i)import(?:ador|acion)", str(n)) for n in [*r["nombres"], r["cuenta"]])]
    con = [r for r in x if r["proveedores"] or isinstance(r["representa"], str) and r["representa"] or set(re.split(r", ", str(r["registros"] or ""))) - {"", "nan", "None", "Anuncios de empleo"}]
    return len(x), len(con)


def falta_valor(r):
    """SUPUESTO: valor que faltaría declarar si lo de feria y lo del hogar se declararan tan cerca de su referencia como los productos de control."""
    m = r.groupby("grupo")[["contra_peru", "contra_china"]].median()
    c, usd = m[m.index.str.startswith("Control")].iloc[0], r.groupby("grupo")["usd"].sum()
    return pd.DataFrame({g: {k: max(0., usd[g] * (c[k] / m.at[g, k] - 1)) for k in m} for g in m.index if not g.startswith("Control")}).T


def main():
    r = por_kilo()
    print("Valor por kilo de lo chino, 2024 (1 = igual):", r.groupby("grupo")[["contra_peru", "contra_china", "china_cobra", "peru_china"]].median().round(2).join(r.groupby("grupo").agg(codigos=("usd", "size"), usd=("usd", "sum"))).to_string(), con_arancel(r).round(4).to_string(index=False), sep="\n")
    print(falta_valor(r).round(-6).to_string(), "Se llaman importadoras y dejan rastro:", rastro(), sep="\n")
    i = incentivo()
    print(i.assign(paga_antes=impuesto(i["antes"]), paga_ahora=impuesto(i["ahora"])).round(3).to_string(index=False))
    print(por_aduana().round(2).to_string(), calendario().round(2).to_string(), courier().round().to_string(), redes(), sep="\n")


def prueba():
    assert abs(impuesto(0) - .1494) < 1e-4 and abs(impuesto(.1) - .2644) < 1e-4
    r = por_kilo()
    assert len(r) > 250 and not r.index.duplicated().any() and (r["bolivia"] >= r["bolivia_fob"]).all()
    assert r.at["721070", "contra_peru"] > .8 and r["china_cobra"].between(.01, 200).sum() > 200          # el acero, que es el control, va casi igual
    falso = pd.DataFrame(dict(arancel=range(20), contra_peru=range(20, 0, -1), contra_china=1., china_cobra=1., peru_china=1.))
    assert con_arancel(falso)["parecido"][0] == -1
    a = por_aduana()
    assert a["razon"].between(.2, 20).all() and a["usd"].is_monotonic_decreasing
    assert np.allclose(calendario().mean(axis=1), 1, atol=.35)
    s, n, c, _ = redes()
    assert (s["videos"] >= s["cuentas"]).all() and s["cuentas"].max() <= c and s["videos"].max() <= n
    malo = re.compile(SENALES[-1][2])
    assert malo.search("ventas con factura") and not malo.search("bajo su factura de luz")
    for f in ("etapas", "casos", "redes"):
        d = pd.read_csv(AQUI / f"cadena_{f}.csv", dtype=str, keep_default_na=False)
        assert len(d) and d["url"].str.startswith("http").all(), f
    print("prueba: bien")


if __name__ == "__main__":
    {"bajar": bajar, "prueba": prueba}.get((sys.argv[1:] or [""])[0], main)()
