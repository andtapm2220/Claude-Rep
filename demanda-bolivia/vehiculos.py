"""Motos y autos eléctricos: aduana, unidades, vehículos registrados y hogares con moto.

  python vehiculos.py unidades    pide a la ONU cuántas unidades declaran los países que venden a Bolivia; retoma si se corta
  python vehiculos.py prueba
  python excel.py vehiculos       arma libros/13_Motos_y_autos_electricos.xlsx

La aduana de Bolivia publica kilos y dólares, no unidades. Se calculan con el peso por unidad que declaran los países que venden.
"""
import json
import re
import sys
import time
from pathlib import Path

import duckdb
import pandas as pd

from catalogo import normal

AQUI = Path(__file__).parent
DATOS = AQUI / "datos"
MERCADO = DATOS / "mercado"
# (grupo, códigos de aduana, códigos de seis cifras con que se pregunta a la ONU)
GRUPOS = [
    ("Motos a combustión", "871110 871120 871130 871140 871150 871190", ["871120", "871130"]),
    ("Motos eléctricas", "8711600030", []),
    ("Bicicletas y patinetes eléctricos", "8711600000 8711600010 8711600020 8711600090", []),
    ("Autos eléctricos", "870380", ["870380"]),
    ("Autos híbridos enchufables", "870360 870370", ["870360"]),
    ("Autos híbridos sin enchufe", "870340 870350", ["870340"]),
    ("Camionetas y camiones eléctricos", "870460", ["870460"]),
    ("Buses eléctricos", "870240", []),
    ("Autos a gasolina o diésel", "870321 870322 870323 870324 870331 870332 870333 870390", []),
]
PARQUE = {"Chuquisaca": "KODQRpHfU9ByH6o", "La Paz": "jqSbLe2vOyIG1ih", "Cochabamba": "CZrR0dVeY4b3H2C", "Oruro": "HVzmerBomagDPaw", "Potosí": "YPI0V9per2xZwOZ",
          "Tarija": "MMpMZwzv0RgyARA", "Santa Cruz": "vHMtPYaiiAxM0Zx", "Beni": "yaUyZNXjhD4Ihpl", "Pando": "2k6O3f4t6tpNXKe"}
CENSO, CILINDRADA = "KabNZTWsXQN4Nr4", "klGBNQVYvPYbMOK"


def unidades():
    import importaciones
    for anio in (2025, 2024, 2023):
        for c in [x for _, _, cs in GRUPOS for x in cs]:
            f = MERCADO / f"vehiculos_{c}_{anio}.json"
            if not f.exists():
                f.write_text(json.dumps(importaciones.comtrade("/public/v1/preview/C/A/HS", partnerCode=importaciones.BOLIVIA, cmdCode=c, flowCode="X", period=anio)["data"]))
                time.sleep(5)
    print(peso().to_string())


def peso():
    """Kilos y dólares por unidad, según países que contaron unidades (no las estimadas) y con peso creíble."""
    filas = []
    for grupo, _, cs in GRUPOS:
        for c in cs:
            for f in sorted(MERCADO.glob(f"vehiculos_{c}_*.json")):
                for r in json.loads(f.read_text()):
                    if r["motCode"] == 0 and r.get("partner2Code", 0) == 0 and r["customsCode"] == "C00" and r["qtyUnitCode"] == 5 and not r["isQtyEstimated"] and r["qty"] and r["netWgt"]:
                        filas.append(dict(grupo=grupo, codigo=c, anio=int(r["period"]), pais=r["reporterCode"], unidades=r["qty"], kilos=r["netWgt"], usd=r["primaryValue"]))
    d = pd.DataFrame(filas, columns=["grupo", "codigo", "anio", "pais", "unidades", "kilos", "usd"])
    kg = d["kilos"] / d["unidades"]
    minimo = d["grupo"].map(lambda g: 80 if g.startswith("Motos") else 500)
    d = d[kg >= minimo]
    a = d.groupby(["grupo", "anio"])[["unidades", "kilos", "usd"]].sum().reset_index()
    a["kg"], a["usd_u"] = a["kilos"] / a["unidades"], a["usd"] / a["unidades"]
    return a


def _donde(codigos):
    return " or ".join(f"starts_with(nandina, '{c}')" for c in codigos.split())


def aduana():
    """grupo, gestion, mes, pais de origen, aduana, tipo de aduana: usd (CIF frontera) y kilos."""
    caso = " ".join(f"when {_donde(c)} then '{g}'" for g, c, _ in GRUPOS)
    fuentes = [str(x) for p in ("importaciones/ine_*.parquet", "mercado/ine_20*.parquet") for x in sorted(DATOS.glob(p))]
    return duckdb.execute(f"""select case {caso} end grupo, gestion, mes, despai pais, desadu aduana, nandina, sum(fro) usd, sum(kilos) kilos
        from read_parquet({fuentes}) where starts_with(nandina, '87') and case {caso} end is not null group by all""").df()


def _cuadro(codigo):
    d = pd.read_parquet(DATOS / "ine" / "celdas" / f"{codigo}.parquet")
    return d.pivot(index="fila", columns="columna", values="valor")


def limpio(t):
    return re.sub(r"\s+", " ", re.sub(r"[⁽(][^⁾)]*[⁾)]|[⁰-⁹]", "", str(t))).strip()


def registrados():
    """departamento, municipio, clase, año, vehículos (INE con datos del RUAT)."""
    clases = {"ambulancia", "automovil", "bus", "camion", "camioneta", "furgon", "furgoneta", "jeep", "maquinaria pesada", "microbus", "minibus", "moto", "quadratrack", "cuadratrack", "torpedo", "tracto camion", "trimovil camion", "vagoneta", "trimovil", "trimovil moto", "total"}
    filas = []
    for dep, c in PARQUE.items():
        x = _cuadro(c)
        cab = next(i for i in x.index if str(x.loc[i, 0]).upper().startswith("MUNICIPIO"))
        anios = {k: int(float(v)) for k, v in x.loc[cab].items() if k and pd.notna(v)}
        muni = None
        for i in x.index[x.index > cab]:
            n = limpio(x.loc[i, 0])
            if pd.isna(x.loc[i, max(anios)]) or not n or n == "nan":
                continue
            if normal(n) not in clases:
                muni = n
            clase = normal(n) if normal(n) in clases else "todos"
            if clase == "total":
                continue
            filas += [(dep, muni, clase, a, float(x.loc[i, k])) for k, a in anios.items() if pd.notna(x.loc[i, k]) and re.fullmatch(r"[\d.]+", str(x.loc[i, k]))]
    return pd.DataFrame(filas, columns=["departamento", "municipio", "clase", "anio", "n"])


def cilindrada():
    """Motos particulares por tamaño de motor y año."""
    x = _cuadro(CILINDRADA)
    cab = next(i for i in x.index if str(x.loc[i, 0]).startswith("TIPO DE SERVICIO"))
    ini = next(i for i in x.index if i > cab and limpio(x.loc[i, 0]) == "Moto")
    y = x.loc[ini + 1:ini + 4]
    return pd.DataFrame({int(float(x.loc[cab, k])): y[k].astype(float).values for k in x.columns if k}, index=y[0].astype(str).str.strip())


def hogares():
    """Hogares con moto por municipio, censo 2024."""
    x = _cuadro(CENSO)
    m = x[(x[1] == "Municipio/TIOC") & ~x[5].isin(["Urbana", "Rural"])]
    return pd.DataFrame(dict(departamento=m[2], municipio=m[5].map(limpio), hogares=m[24].astype(float), con_moto=m[31].astype(float), con_auto=m[25].astype(float))).reset_index(drop=True)


def prueba():
    a = aduana()
    ine = [str(x) for x in sorted((DATOS / "importaciones").glob("ine_*.parquet"))]
    t = duckdb.sql(f"select sum(fro) from read_parquet({ine}) where gestion=2025 and (starts_with(nandina,'8703') or starts_with(nandina,'8711') or starts_with(nandina,'870240') or starts_with(nandina,'870460')) and not starts_with(nandina,'870310')").fetchall()[0][0]
    s = a[a["gestion"] == 2025]["usd"].sum()
    assert abs(s / t - 1) < 1e-9, (s, t)                                       # nada queda fuera ni se cuenta dos veces
    r = registrados()
    p = _cuadro(CILINDRADA)
    motos = sum(float(p.loc[i, max(p.columns)]) for i in p.index if limpio(p.loc[i, 0]) == "Moto")
    assert abs(r[(r["clase"] == "moto") & (r["anio"] == 2025)]["n"].sum() / motos - 1) < .001, (r[(r["clase"] == "moto") & (r["anio"] == 2025)]["n"].sum(), motos)
    assert cilindrada()[2025].sum() == 913746
    h = hogares()
    assert h["departamento"].nunique() == 9 and abs(h["con_moto"].sum() / float(_cuadro(CENSO).loc[8, 31]) - 1) < .001
    print("prueba: bien")


if __name__ == "__main__":
    dict(unidades=unidades, prueba=prueba)[sys.argv[1]]()
