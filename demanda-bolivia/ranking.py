"""Ranking de rubros importados: dónde hay mercado, interés y espacio, y qué riesgo tiene cada uno. Alimenta el libro 17.

  python ranking.py          imprime la tabla y la comprobación con 13 años
  python ranking.py prueba
  python ranking.py bajar    lo que China dice que cobró por unidad (Comtrade); lo demás no usa la red

Lee la aduana (INE), los precios de las tiendas, las búsquedas de Google, TikTok, los aranceles y lo que China dice que cobró por unidad (Comtrade 2024).
El puntaje ordena lo que ya se ve: no pronostica. `sirve_crecer` muestra que crecer un año no anuncia crecer el siguiente, y que lo que bailó mucho suele volver a moverse.
"""
import sys

import duckdb
import numpy as np
import pandas as pd

import cadena
from contrabando import AQUI, DATOS, INE, SALIDA
from cruce import TIPOS
from vehiculos import GRUPOS

CHINA = DATOS / "ranking_productos" / "china_unidades.parquet"
# Pieza: (columna, peso, más es mejor). Los pesos son un supuesto mío y se cambian en la hoja Pesos
PIEZAS = {"mercado": ("importado", 30, True), "google": ("busca", 15, True), "tiktok": ("vistas", 10, True), "espacio": ("por_tienda", 20, True), "impuestos": ("impuesto_despues", 15, False), "crece": ("cambio_kilos", 10, True)}
RIESGOS = {"vence": "Le vence el arancel cero", "un_pais": "Más de 80% de un solo país", "una_aduana": "Más de 70% por una sola aduana", "informal": "Mucho entra sin declarar", "baila_mucho": "Sube y baja mucho de un año a otro", "cae": "Cayó más de 20% en los últimos 3 meses"}
MINIMO = 1e6        # dólares al año: por debajo, un solo contenedor mueve el puesto
SIN_TIENDA = {"Llantas"}      # las tiendas leídas solo venden llantas de bicicleta, moto y juguete: no sirven para este rubro
HOMOLOGA = {"Celulares", "Redes e internet"}        # supuesto mío: la ATT homologa equipos; el arancel no lo anota
QUIEN = {"SENASAG": "Senasag", "AGEMED": "Agemed", "IBMETRO": "Ibmetro", "ATT": "ATT", "VCLI": "Viceministerio de Comercio"}
# Donde el libro 15 encontró que la aduana ve solo una parte del mercado
INFORMAL = {"Celulares", "Consolas de videojuegos", "Ropa", "Zapatos y zapatillas", "Cervezas", "Licores", "Aire acondicionado", "Chocolates", "Galletas y panadería", "Gaseosas y bebidas", "Aceites comestibles", "Fideos", "Detergentes y limpieza"}


def rubros():
    from buscador import RUBROS
    return [(n, c) for n, c, _ in RUBROS if n != "Motocicletas"] + [(n, c) for n, c, _ in GRUPOS]


def bajar(anio=2024):
    """Dólares y unidades que China dice que vendió a Bolivia, por código (Comtrade). Es lo único que usa la red."""
    import time

    import importaciones as imp
    donde = " or ".join(f"starts_with(nandina, '{x}')" for _, c in rubros() for x in c.split())
    h = duckdb.sql(f"select distinct left(nandina, 6) c from {INE} where gestion = {anio} and ({donde}) and {cadena.CHINA} order by 1").df()["c"].tolist()
    f = []
    for a in range(0, len(h), 50):
        f += imp.comtrade("/public/v1/preview/C/A/HS", motCode=0, partner2Code=0, customsCode="C00", reporterCode="156", partnerCode="68", flowCode="X", period=anio, cmdCode=",".join(h[a:a + 50]))["data"]
        time.sleep(2)
    CHINA.parent.mkdir(exist_ok=True)
    pd.DataFrame(f)[["refYear", "reporterCode", "partnerCode", "cmdCode", "primaryValue", "qty", "qtyUnitCode", "isQtyEstimated"]].to_parquet(CHINA, index=False)
    print(len(f), "filas de", len(h), "códigos")


def series():
    """{rubro: tabla por mes corrido (año × 12 + mes) con valor y kilos}, y el último mes."""
    i = duckdb.sql(f"select nandina, gestion * 12 + mes - 1 t, sum(fro) v, sum(kilos) k from {INE} group by all").df()
    return {n: i[i["nandina"].str.startswith(tuple(c.split()))].groupby("t")[["v", "k"]].sum() for n, c in rubros()}, int(i["t"].max())


def suma(s, fin, meses=12, c="v"):
    return s[c].reindex(range(fin - meses + 1, fin + 1), fill_value=0).sum()


def sirve_crecer(s, fin, anios=11):
    """Año por año, entre rubros y en kilos: ¿crecer anuncia crecer?, ¿haber bailado mucho anuncia moverse mucho? Parecido (Spearman)."""
    f = []
    for y in range(1, anios + 1):
        e = fin - 12 * y
        x = pd.DataFrame([[suma(q, e + 12 * j, c="k") for j in range(-5, 2)] for q in s.values()])
        l = np.log(x[(x > 20000).all(axis=1)]).diff(axis=1).iloc[:, 1:]
        f.append(dict(hasta=f"{e // 12}-{e % 12 + 1:02d}", rubros=len(l), crece=l[5].corr(l[6], method="spearman"), baila=l[[1, 2, 3, 4, 5]].abs().median(axis=1).corr(l[6].abs(), method="spearman")))
    return pd.DataFrame(f)


def aranceles():
    """Arancel oficial de 2026 por código (arancel_2026.csv), menos los 5 puntos del DS 5646: el de hoy y el que quedaría sin los decretos que vencen el 31-12-2026, y el documento que pide la aduana.

    `ga_marzo` ya trae el cero de los decretos 5516 y 5518. `ga_enero` es el libro publicado antes del 5518. Al 5516 ya le habían puesto cero en enero: para esos códigos uso el arancel de 2022.
    """
    a = pd.read_csv(AQUI / "arancel_2026.csv", dtype={"nandina": str}).set_index("nandina")
    viejo = pd.read_csv(SALIDA / "aranceles.csv", dtype={"hs6": str}).set_index("hs6")["arancel"].astype(float)
    lista = pd.read_csv(AQUI / "arancel_cero.csv", dtype=str)
    l16 = a.index.isin(lista.loc[lista["norma"] == "DS 5516", "nandina"]) & (a["ga_enero"] == 0)
    sin = a["ga_enero"].where(~l16, a.index.str[:6].map(viejo)).fillna(0)
    baja = lambda x: (x - 5).clip(lower=0) / 100
    return pd.DataFrame(dict(ga=baja(a["ga_marzo"]), despues=baja(sin.where(sin > a["ga_marzo"], a["ga_marzo"])), libre=(a["ga_marzo"] == 0) & (sin > 0), doc=a["doc"].fillna(""), entidad=a["entidad"].fillna("")))


def busquedas():
    """Cuánto se busca cada rubro en Google (llantas = 100, busquedas.py) y si la búsqueda mezcla otra cosa (recetas, noticias). Sin los que son tan chicos que Google redondea a cero."""
    import busquedas as B
    x = B.terminos().query("grupo == 'rubro'").merge(pd.read_csv(B.DONDE / "nivel_rubro.csv"), on="termino")
    return x[x["nivel"] >= B.PISO].set_index("nombre")[["nivel", "mezcla"]]


def permiso(x):
    """Qué pide la aduana en más de la mitad del valor del rubro, y quién lo da."""
    tot = x["v"].sum()
    pide = x[x["doc"].str.contains("C|AP")]
    if pide["v"].sum() <= .5 * tot:
        return "Declaración jurada" if x.loc[x["doc"].ne(""), "v"].sum() > .5 * tot else "En parte del rubro" if pide["v"].sum() > .1 * tot else None
    que = "autorización previa" if pide.loc[pide["doc"].str.contains("AP"), "v"].sum() > .5 * pide["v"].sum() else "certificado"
    quien = pide.groupby("entidad")["v"].sum().idxmax()
    return f"Pide {que}" + (f", {QUIEN.get(quien, quien)}" if quien else "")


def tabla():
    import buscador
    s, fin = series()
    ar = aranceles()
    cod = duckdb.sql(f"select nandina, despai, desadu, sum(fro) v, sum(fob) f, sum(kilos) k from {INE} where gestion * 12 + mes - 1 > {fin - 12} group by all").df()
    cod = cod.merge(ar, left_on="nandina", right_index=True, how="left")
    cod["libre"], cod["doc"], cod["entidad"] = cod["libre"].eq(True), cod["doc"].fillna(""), cod["entidad"].fillna("")
    u = pd.read_parquet(CHINA)
    u = u[(u["refYear"] == 2024) & (u["reporterCode"] == 156) & (u["partnerCode"] == 68) & ~u["isQtyEstimated"] & u["qtyUnitCode"].isin([5, 6])]
    d, usdt, _ = buscador.cargar()
    nombre = {i: n for i, (n, *_) in enumerate(buscador.RUBROS)}
    d = d.assign(r=pd.to_numeric(d["rubro"]).map(nombre)).dropna(subset=["r", "bs"])
    v = pd.read_excel(AQUI / "libros" / "11_TikTok.xlsx", sheet_name="Videos")
    tipo = {r: t for _, t, rs, *_ in TIPOS for r in rs}
    tipo |= {"Motos a combustión": ["Motos y vehículos eléctricos"], "Motos eléctricas": ["Motos y vehículos eléctricos"], "Bicicletas y patinetes eléctricos": ["Motos y vehículos eléctricos"], "Autos a gasolina o diésel": ["Autos y camionetas"], "Alimento para mascotas": ["Campo y mascotas"],
             "Champú y cabello": ["Belleza y perfumes"], "Mochilas, bolsos y maletas": ["Ropa y accesorios"], **{x: ["Autos eléctricos e híbridos"] for x in ("Autos eléctricos", "Autos híbridos enchufables", "Autos híbridos sin enchufe")}}
    f = []
    for n, c in rubros():
        q, x, e = s[n], cod[cod["nandina"].str.startswith(tuple(c.split()))], d[(d["r"] == n) & (n not in SIN_TIENDA)]
        a, b, tot = suma(q, fin), suma(q, fin - 12), x["v"].sum()
        pais, adu = x.groupby("despai")["v"].sum(), x.groupby("desadu")["v"].sum()
        y = x.dropna(subset=["ga"])
        ga = lambda col: (y[col] * y["v"]).sum() / y["v"].sum() if len(y) else None
        w, t = u[u["cmdCode"].str.startswith(tuple(c.split()))], v[v["Tipo de producto"].isin(tipo.get(n, []))]
        anual = pd.Series([suma(q, fin - 12 * j, c="k") for j in range(6)])
        f.append(dict(rubro=n, codigos=c, importado=a, antes=b, cambio=a / b - 1, cambio_kilos=suma(q, fin, c="k") / suma(q, fin - 12, c="k") - 1, trimestre=suma(q, fin, 3) / suma(q, fin - 12, 3) - 1,
                      baila=np.log(anual / anual.shift(-1)).replace([np.inf, -np.inf], np.nan).abs().median(), pais=pais.idxmax().title(), parte_pais=pais.max() / tot, aduana=adu.idxmax().title(), parte_aduana=adu.max() / tot,
                      ga=ga("ga"), ga_despues=ga("despues"), libre=x.loc[x["libre"], "v"].sum() / tot, flete=x["v"].sum() / x["f"].sum() - 1,
                      china=w["primaryValue"].sum() / w["qty"].sum() if len(w) else None, unidades=w["qty"].sum() if len(w) else None, bs=e["bs"].median() if len(e) >= 20 else None, bajo=e["bs"].quantile(.25) if len(e) >= 20 else None, productos=len(e) or None, tiendas=e["empresa"].nunique() or None,
                      vistas=t["Vistas"].median() if len(t) >= 10 else None, videos=len(t) or None, permiso=permiso(x), informal=n in INFORMAL))
    r = pd.DataFrame(f)
    g = busquedas()
    r["busca"], r["mezcla"] = r["rubro"].map(g["nivel"]), r["rubro"].map(g["mezcla"].ne("")).eq(True)
    r["impuesto"], r["impuesto_despues"] = cadena.impuesto(r["ga"]), cadena.impuesto(r["ga_despues"])
    r["por_tienda"] = r["importado"] / r["tiendas"].where(r["productos"] >= 20)
    r["costo"] = r["china"] * (1 + r["flete"]) * (1 + r["impuesto_despues"]) * usdt
    r["veces"] = r["bs"] / r["costo"]
    r = r[(r["importado"] >= MINIMO) & r["ga"].notna()].reset_index(drop=True)
    for k, (c, _, mas) in PIEZAS.items():       # 100 es el mejor rubro, 0 el peor; sin dato, 50
        r["p_" + k] = (100 * (r[c].rank(ascending=mas) - 1) / (r[c].count() - 1)).round().fillna(50)
    r.loc[r["mezcla"], "p_google"] = r["p_google"].clip(upper=50)        # si la búsqueda mezcla otra cosa, lo real es menos: puede restar, no sumar
    r["con_dato"] = r[[c for c, *_ in PIEZAS.values()]].notna().sum(axis=1)
    r["vence"], r["un_pais"], r["una_aduana"] = (r["libre"] > .5) & (r["impuesto_despues"] - r["impuesto"] > .02), r["parte_pais"] > .8, r["parte_aduana"] > .7
    r["baila_mucho"], r["cae"] = r["baila"] >= r["baila"].quantile(.75), r["trimestre"] < -.2
    autos = {n for n, *_ in GRUPOS if not n.startswith("Bicicletas")}
    r["entrada"] = ["Mucho capital" if n in autos else x if isinstance(x, str) else "Pide homologación, ATT" if n in HOMOLOGA else "Sin documento extra" for n, x in zip(r["rubro"], r["permiso"])]
    P = r[["p_" + k for k in PIEZAS]].to_numpy()
    peso = np.array([w for _, w, _ in PIEZAS.values()])
    r["puntaje"] = P @ peso / peso.sum()
    azar = np.random.default_rng(1).dirichlet(np.ones(len(peso)), 5000) @ P.T        # 5.000 formas de repartir los pesos
    r["firme"] = ((-azar).argsort(axis=1).argsort(axis=1) < 15).mean(axis=0)
    return r.sort_values("puntaje", ascending=False).reset_index(drop=True), usdt, fin


def main():
    r, _, fin = tabla()
    print(r[["rubro", "puntaje", "firme", "entrada", "con_dato", *RIESGOS]].round(2).to_string())
    print(sirve_crecer(*series()).round(2).to_string())


def prueba():
    r, _, fin = tabla()
    p = r[["p_" + k for k in PIEZAS]]
    assert p.min().min() >= 0 and p.max().max() <= 100 and r["puntaje"].is_monotonic_decreasing and r["rubro"].is_unique
    a, b = divmod(fin, 12)
    directo = duckdb.sql(f"select sum(fro) from {INE} where nandina like '9503%' and gestion * 100 + mes between {(a - 1) * 100 + b + 2 if b < 11 else a * 100 + 1} and {a * 100 + b + 1}").fetchall()[0][0]
    assert abs(directo / r.set_index("rubro").at["Juguetes", "importado"] - 1) < 1e-9
    assert (r["impuesto_despues"] >= r["impuesto"] - 1e-9).all() and r.set_index("rubro").at["Celulares", "vence"]
    q = r.set_index("rubro")["entrada"]
    assert "Ibmetro" in q["Refrigeradores"] and "Agemed" in q["Perfumes"] and "autorización" in q["Ropa"], q[["Refrigeradores", "Perfumes", "Ropa"]].tolist()
    print("prueba: bien")


if __name__ == "__main__":
    {"prueba": prueba, "bajar": bajar}.get("".join(sys.argv[1:2]), main)()
