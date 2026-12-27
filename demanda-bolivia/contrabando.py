"""Qué se puede medir del contrabando con datos públicos, y qué no.

    python contrabando.py bajar     lo que cada país declara haber vendido a Bolivia (Comtrade) y los aranceles (WITS); lento: Comtrade limita las consultas
    python contrabando.py vecinos   precios de supermercados y tiendas de Argentina, Perú y Brasil
    python contrabando.py           las cuentas
    python contrabando.py prueba

Ninguna brecha entre dos fuentes es por sí sola contrabando: aquí se llama "brecha".
Leído a mano: contrabando_comisos.csv, _estimaciones.csv, _productos.csv, _normas.csv y arancel_cero.csv (anexos de los DS 5516 y 5518).
"""
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

AQUI = Path(__file__).parent
DATOS = AQUI / "datos"
SALIDA = DATOS / "contrabando"
INE = f"read_parquet(['{DATOS}/mercado/ine_20*.parquet', '{DATOS}/importaciones/ine_*.parquet'], union_by_name=true)"
BOLIVIA = 68
VECINOS = {152: "Chile", 76: "Brasil", 32: "Argentina", 604: "Perú", 600: "Paraguay"}
# Códigos de 4 dígitos de lo que miramos en los otros libros y de lo que la prensa nombra
CODIGOS = """8703 8704 8711 4011 8708 8517 8528 8471 8518 8519 8516 8418 8450 8415 8509 9504 9503 6309 6403 6402 6404 6109 6110 6203 6204 2402 2203 2204
    2208 2202 1507 1512 1101 1006 1701 1902 1905 1806 1704 0402 0401 0403 0406 1602 0207 0201 0202 0701 0702 0703 0713 0805 0808 0806 0803 2309 3303 3304
    3305 3306 3307 3401 3402 9619 3004 3808 3102 3105 2710 2711 7108 4202 7210 7214 2106 2101 2103 8507 8525 9102 4818 8504 9401 9403 3926 8544 8467 2523 8443""".split()
TIENDAS = {"www.farmacity.com": ("AR", "ARS"), "www.cetrogar.com.ar": ("AR", "ARS"), "www.metro.pe": ("PE", "PEN"), "www.coolbox.pe": ("PE", "PEN"), "www.hiraoka.com.pe": ("PE", "PEN"),
           "www.savegnago.com.br": ("BR", "BRL"), "www.bistek.com.br": ("BR", "BRL")}
LIVIANOS = ["automovil", "vagoneta", "camioneta", "jeep", "minibus"]


def bajar(anios=(2022, 2023, 2024)):
    import importaciones as imp
    SALIDA.mkdir(parents=True, exist_ok=True)

    def pide(**p):
        time.sleep(1.2)
        d = imp.comtrade("/public/v1/preview/C/A/HS", motCode=0, partner2Code=0, customsCode="C00", **p)["data"]
        if len(d) >= 500:
            print("aviso: Comtrade cortó la respuesta", p)
        return [dict(anio=x["refYear"], pais=x["reporterCode"], cod=x["cmdCode"], v=x["primaryValue"], kg=x.get("netWgt")) for x in d]
    t = [dict(x, quien="socio") for a in range(2012, 2026) for x in pide(partnerCode=BOLIVIA, flowCode="X", period=a, cmdCode="TOTAL")]
    pd.DataFrame(t).to_parquet(SALIDA / "espejo_total.parquet", index=False)
    f = []
    for a in anios:
        for i in range(0, len(CODIGOS), 5):
            f += [dict(x, nivel="HS4") for x in pide(partnerCode=BOLIVIA, flowCode="X", period=a, cmdCode=",".join(CODIGOS[i:i + 5]))]
        pd.DataFrame(f).to_parquet(SALIDA / "espejo_detalle.parquet", index=False)
    r = imp.sesion.get("https://wits.worldbank.org/API/V1/SDMX/V21/datasource/TRN/reporter/068/partner/000/product/ALL/year/2022/datatype/reported", timeout=180)
    r.raise_for_status()
    pd.DataFrame(re.findall(r'PRODUCTCODE="(\d{6})".*?OBS_VALUE="([\d.]+)"', r.text), columns=["hs6", "arancel"]).astype({"arancel": float}).to_csv(SALIDA / "aranceles.csv", index=False)


def vecinos():
    import scraper
    with ThreadPoolExecutor(len(TIENDAS)) as h:
        for f in as_completed([h.submit(scraper.correr, dict(tienda=scraper.nombre_de("https://" + u), pais=p, moneda=m, url="https://" + u), DATOS / "vecinos") for u, (p, m) in TIENDAS.items()]):
            r = f.result()
            print(r["tienda"], r["productos"], r["completo"], r["nota"][:100], flush=True)
    import requests
    r = requests.get("https://open.er-api.com/v6/latest/USD", timeout=30)
    r.raise_for_status()
    pd.DataFrame([(m, r.json()["rates"][m], r.json()["time_last_update_utc"]) for m in ("ARS", "PEN", "BRL", "BOB")], columns=["moneda", "por_dolar", "fecha"]).to_csv(SALIDA / "cambio.csv", index=False)


# ---------------------------------------------------------------- 1. el arancel cero de 2026

def arancel_cero(anio=2026, azar=5000):
    """Lo que creció la importación de cada producto, febrero a octubre contra los mismos meses del año anterior, según si le quitaron el arancel.

    Si el arancel cero empujó la importación legal, los que lo tienen crecen más que los demás; y el año anterior, cuando no existía, no.
    El azar se mide barajando a qué productos les tocó.
    """
    z = pd.read_csv(AQUI / "arancel_cero.csv", dtype=str).set_index("nandina")["grupo"]
    x = duckdb.sql(f"""select nandina, any_value(desnan) nombre, sum(fro) filter (where gestion = {anio}) ahora, sum(fro) filter (where gestion = {anio - 1}) antes,
        sum(kilos) filter (where gestion = {anio}) kg_ahora, sum(kilos) filter (where gestion = {anio - 1}) kg_antes
        from {INE} where mes between 2 and 10 and gestion in ({anio}, {anio - 1}) and nandina not like '27%' group by 1""").df()
    x["grupo"] = x["nandina"].map(z).fillna("los demás")
    r, azaroso = [], np.random.default_rng(1)
    for g in [*z.unique(), "los demás"]:
        y = x[x["grupo"] == g]
        c = y[(y["antes"] > 100_000) & (y["ahora"] > 0)]
        f = dict(grupo=g, codigos=len(c), antes=y["antes"].sum(), ahora=y["ahora"].sum(), cambio_usd=y["ahora"].sum() / y["antes"].sum() - 1,
                 cambio_kilos=y["kg_ahora"].sum() / y["kg_antes"].sum() - 1, mediana=(c["ahora"] / c["antes"]).median() - 1)
        if g != "los demás":
            resto = x[(x["grupo"] == "los demás") & (x["antes"] > 100_000) & (x["ahora"] > 0)]
            v, n = np.log(np.r_[(c["ahora"] / c["antes"]), (resto["ahora"] / resto["antes"])]), len(c)
            real = np.median(v[:n]) - np.median(v[n:])
            sorteos = (azaroso.permutation(v) for _ in range(azar))
            f["p"] = (1 + sum(abs(np.median(q[:n]) - np.median(q[n:])) >= abs(real) for q in sorteos)) / (azar + 1)
        r.append(f)
    return pd.DataFrame(r), x


def exceso(t):
    """Lo que entró por encima de lo que habría entrado creciendo como los demás."""
    t = t.set_index("grupo")
    return {g: t.at[g, "ahora"] - t.at[g, "antes"] * (1 + t.at["los demás", "cambio_usd"]) for g in t.index if g != "los demás"}


# ---------------------------------------------------------------- 2. lo que declaran los otros países

def espejo_total():
    s = pd.read_parquet(SALIDA / "espejo_total.parquet")
    s = s[s["quien"] == "socio"].groupby("anio")["v"].sum()
    b = duckdb.sql(f"select gestion anio, sum(fob) v from {INE} group by 1").df().set_index("anio")["v"]
    return pd.DataFrame(dict(socios=s, bolivia=b)).dropna().assign(razon=lambda d: d["socios"] / d["bolivia"])


def espejo(anio=2024):
    e = pd.read_parquet(SALIDA / "espejo_detalle.parquet")
    e = e[(e["nivel"] == "HS4") & (e["anio"] == anio)]
    s = e.groupby("cod")["v"].sum().to_frame("socios").join(e[e["pais"] == 152].groupby("cod")["v"].sum().rename("chile"))
    b = duckdb.sql(f"select left(nandina, 4) cod, sum(fob) bolivia, arg_max(desnan, fob) nombre from {INE} where gestion = {anio} group by 1").df().set_index("cod")
    a = pd.read_csv(SALIDA / "aranceles.csv", dtype={"hs6": str})
    a = a.groupby(a["hs6"].str[:4])["arancel"].mean()
    return s.join(b).join(a.rename("arancel")).assign(brecha=lambda d: d["socios"] - d["bolivia"], razon=lambda d: d["socios"] / d["bolivia"]).sort_values("brecha", ascending=False)


def arancel_contra_brecha(anio=2024):
    """Fisman y Wei: si se evade el arancel, la brecha crece con él. Devuelve parecido (Spearman), azar y casos."""
    from scipy.stats import spearmanr
    x = espejo(anio).dropna(subset=["arancel", "bolivia"])
    x = x[(x["bolivia"] > 0) & (x.index != "7108")]        # el oro es del Banco Central, no comercio
    r = spearmanr(x["razon"], x["arancel"])
    return float(r.statistic), float(r.pvalue), len(x)


# ---------------------------------------------------------------- 3. vehículos: placas contra censo

def placas():
    """Por departamento: hogares que dicen tener vehículo (censo) contra vehículos con placa. La falta es un mínimo: supone uno por hogar y ninguna placa dada de baja."""
    import vehiculos as V
    c, r = V._cuadro(V.CENSO), V.registrados()
    c = c[(c[1] == "Departamento") & ~c[5].isin(["Urbana", "Rural"])].set_index(2)
    f = []
    for que, clases, columnas in (("Motos", ["moto"], {2012: 18, 2024: 31}), ("Autos, vagonetas, camionetas, jeeps y minibuses", LIVIANOS, {2012: 14, 2024: 25})):
        for anio, col in columnas.items():
            p = r[r["clase"].isin(clases) & (r["anio"] == anio)].groupby("departamento")["n"].sum()
            f += [dict(que=que, anio=anio, departamento=d, hogares=float(h), placas=float(p[d]), falta=max(0., float(h) - p[d])) for d, h in c[col].items()]
    return pd.DataFrame(f)


# ---------------------------------------------------------------- 4. combustibles, que salen

def combustibles():
    return duckdb.sql(f"""select gestion anio, mes, sum(kilos) filter (where nandina like '27101921%') diesel, sum(kilos) filter (where nandina like '271012%') gasolina,
        sum(fob) filter (where nandina like '27101921%') diesel_usd from {INE} where gestion >= 2019 group by all order by 1, 2""").df().fillna(0)


# ---------------------------------------------------------------- 5. precios al otro lado

def frontera():
    """El mismo producto en una tienda boliviana y en una de Argentina, Perú o Brasil, en bolivianos al dólar paralelo."""
    import buscador
    import catalogo as K
    b, dolar, _ = buscador.cargar()
    b = b[b["bs"].notna() & b["disponible"].ne(False)][["empresa", "nombre", "marca", "sku", "ean", "bs", "url", "rubro"]].assign(pais="BO")
    cambio = pd.read_csv(SALIDA / "cambio.csv").set_index("moneda")["por_dolar"]
    f = []
    for tienda, (pais, moneda) in TIENDAS.items():
        for x in sorted((DATOS / "vecinos" / tienda.removeprefix("www.")).glob("2*T*.parquet"))[-1:]:
            v = pd.read_parquet(x)
            v = v[v["precio"].gt(0) & v["disponible"].ne(False)]
            f.append(v.reindex(columns=["nombre", "marca", "sku", "ean", "url", "precio"]).assign(empresa=x.parent.name, pais=pais, bs=v["precio"] / cambio[moneda] * dolar))
    v = pd.concat(f).drop(columns="precio")
    # El emparejador es el del catálogo: código de barras, modelo o nombre casi igual
    d = pd.concat([b, v], ignore_index=True)
    for c in ("nombre", "marca", "sku", "ean"):
        d[c] = d[c].astype(object).where(d[c].notna(), None)
    d["n"], d["ean"] = d["nombre"].map(K.normal), d["ean"].map(K.barras)
    d = d.drop_duplicates(["empresa", "n"]).reset_index(drop=True)
    p = K.parejas(d)
    p = p[(d["pais"].loc[p["a"]].to_numpy() == "BO") & (d["pais"].loc[p["b"]].to_numpy() != "BO")]
    x = p.merge(d.add_suffix("_bo"), left_on="a", right_index=True).merge(d.add_suffix("_v"), left_on="b", right_index=True)
    ean = x["ean_bo"].notna() & x["ean_bo"].eq(x["ean_v"])
    x = x.assign(por=np.where(ean, "Código de barras", "Nombre"), razon=x["bs_bo"] / x["bs_v"])
    return x[x["razon"].between(1 / 5, 5)].sort_values("razon", ascending=False)


def main():
    t, _ = arancel_cero()
    print("Arancel cero, 2026 contra 2025:", t.round(4).to_string(index=False), "", "La misma cuenta un año antes, sin arancel cero:", arancel_cero(2025)[0].round(4).to_string(index=False), sep="\n")
    print("\nPor encima de los demás, millones de USD:", {k: round(v / 1e6, 1) for k, v in exceso(t).items()})
    print("\nLo que declaran los socios contra lo que registra Bolivia:", espejo_total().round(2).to_string(), sep="\n")
    print("\nBrecha contra arancel (parecido, azar, casos):", *(f"{a}: {arancel_contra_brecha(a)}" for a in sorted(pd.read_parquet(SALIDA / "espejo_detalle.parquet")["anio"].unique())), sep="\n")
    print("\nFalta mínima de placas:", placas().groupby(["que", "anio"])[["hogares", "placas", "falta"]].sum().to_string(), sep="\n")
    c = combustibles()
    print("\nMillones de kilos, enero a octubre:", (c[c["mes"] <= 10].groupby("anio")[["diesel", "gasolina"]].sum() / 1e6).round().T.to_string(), sep="\n")


def prueba():
    z = pd.read_csv(AQUI / "arancel_cero.csv", dtype=str)
    assert z["nandina"].str.fullmatch(r"\d{10}").all() and not z["nandina"].duplicated().any()
    assert z.set_index("nandina")["grupo"].reindex(["8517130000", "4011101000"]).tolist() == ["electrónica", "repuestos y llantas"], z.head()
    t, x = arancel_cero(azar=500)
    ine = duckdb.sql(f"select sum(fro) from {INE} where gestion = 2026 and mes between 2 and 10 and nandina not like '27%'").fetchall()[0][0]
    assert abs(t["ahora"].sum() / ine - 1) < 1e-9
    falso = pd.DataFrame(dict(grupo=["a", "los demás"], antes=[100., 1000.], ahora=[180., 1100.], cambio_usd=[.8, .1]))
    assert abs(exceso(falso)["a"] - 70) < 1e-9
    p = placas()
    assert p.groupby(["que", "anio"]).size().eq(9).all() and (p["falta"] >= p["hogares"] - p["placas"]).all()
    assert abs(p[(p["que"] == "Motos") & (p["anio"] == 2024)]["hogares"].sum() - 783765) < 1
    e = espejo_total()
    assert e["razon"].between(.3, 1.5).all(), e
    for f in ("comisos", "estimaciones", "productos", "normas"):
        d = pd.read_csv(AQUI / f"contrabando_{f}.csv", dtype=str, keep_default_na=False)
        texto = d.drop(columns=["url"]).apply(" ".join, axis=1)
        assert not texto.str.contains(r"(?<![\d.,])[67]\d{7}(?![\d.,])").where(~texto.str.contains("Bs|unidades"), False).any(), f
    print("prueba: bien")


if __name__ == "__main__":
    {"bajar": bajar, "vecinos": vecinos, "prueba": prueba}.get((sys.argv[1:] or [""])[0], main)()
