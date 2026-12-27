"""Marca y país de origen de cada producto, y cruce del catálogo de Digicorp con las demás tiendas.

  python marcas.py medir     cuánto acierta la marca buscada en el nombre, y la presencia en tiendas como señal de ventas
  python marcas.py prueba

El país es el de la marca, no el de fabricación, y está puesto a mano en marcas_origen.csv: es un supuesto.
"""
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from catalogo import normal

AQUI = Path(__file__).parent
ORIGEN = {normal(m): p for m, p in pd.read_csv(AQUI / "marcas_origen.csv", keep_default_na=False).itertuples(index=False)}
# Marcas que también son palabras corrientes: solo valen si la tienda las declara como marca
COMUN = {normal(x) for x in """ola;vital;victoria;fino;inti;costa;field;hero;coach;mango;total;opal;cielo;mac;cat;ultra;familia;kinder;roca;torre;planeta;simba;tropical;
tita;intel;oriental;cascada;corona;princesa;above;condor;creative;voss;pandora;gloria;bolivar;alpina;san luis;san pedro;santa rita;casa real;natura;seat;hermes;
hills;tata;vans;fila;tous;rosen;san fernando;san gabriel;la suprema;cork;aje;google;windows;amazon;ceibo;ipanema;positivo;dakota;jeep;ford;copacabana;
norton;parker;pilot;citizen;skip;tena;taurus;melissa;huari;mendocina;raid;came;windsor;nosotras;zara;head shoulders;mikado;aroma;umbrella;garen;ajax;h m;
general electric;sofia;monster;tigre;la francesa;evo;deli;mabel;mabels;venado;honor;vivo;puma;contigo;transformers;hid;checkpoint;control;goody;harman;
mimosa;tyson;bata;nadir;docile;conair""".replace("\n", "").split(";")}
SIN_MARCA = set("""generico generica promo sin marca otros otras varios varias nacional marca propia n a na s m importado robotic robotica ninguna no aplica
global all brands""".split()) | {"sin marca", "marca propia", "no aplica", "todas las marcas"}
ALIAS = {"western": "western digital", "wd": "western digital", "loreal": "l oreal", "victoria secret": "victoria s secret", "huawei ekit": "huawei", "reyee": "ruijie",
         "faber": "faber castell", "jinko": "jinko solar", "tplink": "tp link", "hot weels": "hot wheels", "harman": "harman kardon"}


def en_nombre(n):
    p = n.split()
    for i in range(len(p)):
        for k in (3, 2, 1):
            x = " ".join(p[i:i + k])
            if x in ORIGEN and x not in COMUN:
                return x


def asignar(d):
    """Agrega `mk` (marca) y `pais`. Vale la que declara la tienda; si no hay, la que figure en el nombre."""
    propia = d["marca"].fillna("").map(normal)
    tienda = d["empresa"].str.split(".").str[0]        # varias ponen su propio nombre como marca de todo
    propia = propia.where(~propia.isin(SIN_MARCA) & propia.str.contains("[a-z]") & propia.str.replace(" ", "").ne(tienda))
    empresas = d.assign(p=propia).groupby("p")["empresa"].agg(["nunique", "size"])
    seria = set(empresas[(empresas["nunique"] > 1) | (empresas["size"] >= 5)].index) | set(ORIGEN)
    hallada = pd.Series([en_nombre(normal(n)) for n in d["nombre"]], index=d.index, dtype=object)
    mk = propia.where(propia.isin(seria)).fillna(hallada).fillna(propia)
    mk = mk.map(lambda x: ALIAS.get(x, x), na_action="ignore")
    return d.assign(mk=mk, pais=mk.map(ORIGEN))


def codigo(x):
    return re.sub(r"[^A-Z0-9]", "", str(x or "").upper())


def cruzar(d, base="digicorp.com.bo"):
    """Qué tiendas venden cada producto de `base`: mismo código de fabricante, y misma marca si el código es corto o solo números."""
    propio = d[d["tienda"] == base]
    por = {}
    for i, sku, mk in zip(propio.index, propio["sku"], propio["mk"]):
        if len(codigo(sku)) >= 4 and re.search(r"\d", str(sku)):
            por.setdefault(codigo(sku), (i, mk))
    pares = []
    for i, sku, nombre, mk in d.loc[d["tienda"] != base, ["sku", "nombre", "mk"]].itertuples(name=None):
        vistos = {codigo(t) for t in [sku if isinstance(sku, str) else "", *re.findall(r"[\w./+-]+", nombre)]} & por.keys()
        for c in sorted(vistos, key=lambda x: (-len(x), x)):
            j, marca = por[c]
            largo = len(c) >= 6 and re.search("[A-Z]", c) and re.search(r"[A-Z].*\d.*[A-Z0-9]", c)
            if marca == mk or (largo and pd.isna(mk)):
                pares.append((j, i))
                break
    return pd.DataFrame(pares, columns=["base", "otro"])


def presencia(d):
    """Parte que tiene cada marca en el catálogo de una tienda típica, por rubro. Promedio entre tiendas con 5 o más productos del rubro."""
    x = d[d["rubro"].notna()]
    x = x.assign(tam=x.groupby(["empresa", "rubro"])["id"].transform("size"))
    x = x[x["tam"] >= 5]
    n = x.drop_duplicates(["empresa", "rubro"]).groupby("rubro").size()
    p = (1 / x["tam"]).groupby([x["rubro"], x["mk"]]).sum()
    return (p / p.index.get_level_values(0).map(n)).rename("parte").reset_index().assign(tiendas=lambda t: t["rubro"].map(n))


def medir():
    import buscador
    d = asignar(buscador.cargar()[0])
    q = d[d["marca"].fillna("").map(normal).isin(ORIGEN)]
    f = pd.Series([en_nombre(normal(n)) for n in q["nombre"]], index=q.index, dtype=object).map(lambda x: ALIAS.get(x, x), na_action="ignore")
    print(f"marca en el nombre: acierta {(f == q['mk'])[f.notna()].mean():.1%} de {f.notna().sum()} productos con marca declarada")
    print(f"con marca: {d['mk'].notna().mean():.0%} de {len(d)}; con país: {d['pais'].notna().mean():.0%}")
    r, d["valor"] = [], d["piso"] * d["bs"]
    for _, g in d[d["mk"].notna() & d["rubro"].notna()].groupby(["tienda", "rubro"]):
        if g["mk"].nunique() > 1 and (g["piso"] > 0).sum() >= 4:
            a = g["mk"].value_counts(normalize=True)
            for en in ("piso", "valor"):
                b = g.groupby("mk")[en].sum() / g[en].sum()
                r.append((g["tienda"].iat[0], en, 1 - (a - b).abs().sum() / 2, 1 - (b - 1 / len(b)).abs().sum() / 2))
    todo = pd.DataFrame(r, columns=["tienda", "en", "acierto", "azar"]).dropna()
    for en, r in todo.groupby("en"):
        print(f"presencia contra ventas mínimas, en {'unidades' if en == 'piso' else 'bolivianos'}: calza {r['acierto'].mean():.0%} del reparto (por igual entre marcas: {r['azar'].mean():.0%}), {len(r)} casos en {r['tienda'].nunique()} tiendas")


def prueba():
    d = pd.DataFrame([("a", "a", "1", None, "Parlante JBL Go 4", None), ("a", "a", "2", None, "Mango kent", "Genérico"),
                      ("digicorp.com.bo", "digicorp.com.bo", "3", "IPC-HFW1200", "Camara ip bala 2mp", "DAHUA"), ("digicorp.com.bo", "digicorp.com.bo", "4", "W042", "Sirena 30w", "DIMAX"),
                      ("b", "b", "5", None, "Dahua cámara IPC-HFW1200 2MP", None), ("b", "b", "6", None, "DIMAX - Sirena de 30W - W042", None), ("b", "b", "7", "W042", "Taza Tramontina", None)],
                     columns=["tienda", "empresa", "id", "sku", "nombre", "marca"])
    d = asignar(d)
    assert d["mk"].tolist()[0] == "jbl" and pd.isna(d["mk"][1]) and d["pais"][5] == "China", d
    assert cruzar(d).to_numpy().tolist() == [[2, 4], [3, 5]], cruzar(d)       # la taza lleva el mismo código, pero es de otra marca
    p = presencia(pd.DataFrame(dict(empresa=["a"] * 5 + ["b"] * 5, rubro=1.0, id=range(10), mk=["x"] * 5 + ["x"] + ["y"] * 4)))
    assert p.set_index("mk")["parte"].round(2).to_dict() == {"x": .6, "y": .4}, p
    print("prueba: bien")


if __name__ == "__main__":
    dict(medir=medir, prueba=prueba)[sys.argv[1] if len(sys.argv) > 1 else "medir"]()
