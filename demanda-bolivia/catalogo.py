"""Catálogo limpio: una fila por producto y tienda, con moneda corregida y el mismo producto unido entre tiendas.

  python catalogo.py          escribe datos/catalogo.parquet
  python catalogo.py medir    precisión y cobertura de la unión contra los códigos de barras
  python catalogo.py prueba

Unión: mismo código de barras, misma marca y modelo, o nombres casi iguales con los mismos números (tamaño, peso, versión).
"""
import re
import sys
import unicodedata
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer

from productos import MARCA, clave

DATOS = Path(__file__).parent / "datos"
PARECIDO = 0.80        # SUPUESTO: similitud mínima de nombres. `medir` no alcanza a comprobarla (casi todos sus pares son de Farmacorp y Amarket)
MAS_CARO = 3           # más de esta diferencia de precio es otro producto, un pack o un error, aunque coincida el modelo
# Revisadas a mano el 26-12-2026: páginas de muestra, cursos o eventos, no productos a la venta
NO_TIENDA = set("""acierta.cainco.org.bo bartenders.com.bo belyzz.com brandstudio.com.bo business.com.bo ciscobolivia.com.bo
comunidadfintech.org.bo contec.com.bo cycling.terra.com.bo facturas.primecinemas.com.bo fss.org.bo gerimexbolivia.com.bo italica-deco.com
kyohei.bo nabisa.com.bo pando.gob.bo registros.bcb.gob.bo unitepc.edu.bo electrocenter.com.bo bodegasmagnus.com.bo
dtsbolivia.com""".split())
# Declaran una moneda y muestran otra: ardunel escribe "Bs" en sus páginas; las otras, por comparación con las demás tiendas
MONEDA = {"negocioenlinea.com.bo": "BOB", "micronetbolivia.com": "USD", "camsa.com.bo": "BOB", "thiagosstore.com.bo": "BOB", "tecnopolis.com.bo": "USD"}
# Shopify que declaran dólares en su página; el lector no preguntaba la moneda hasta el 27-12-2026
MONEDA.update({t: "USD" for t in "imperio.com.bo carrascocollection.com agsa.com nanay.com.bo dafloresyregalos.com globalsat.com.bo".split()})
MONEDA.update({f"{c}.ardunel.com.bo": "BOB" for c in "ventas santacruz quillacollo rioseco lapaz tarija potosi villaadela".split()})
CENTAVOS = {"micoca-cola.bo"}            # Vital 2 L figura en 700 y en las demás tiendas cuesta 8
SIN_PRECIO = {"vulcano-sa.com.bo", "thrsystems.com.bo"}      # todos a 1 y a 123: es un relleno
UNIDADES = {"lt": "l", "lts": "l", "litro": "l", "litros": "l", "gr": "g", "grs": "g", "gramos": "g", "kgs": "kg", "kilo": "kg", "kilos": "kg",
            "mls": "ml", "cc": "ml", "unid": "u", "und": "u", "unidades": "u", "unidad": "u", "uds": "u", "pulgadas": "pulg", "cms": "cm",
            "comprimidos": "comp", "tabletas": "tab", "capsulas": "cap", "capsula": "cap", "tableta": "tab"}
PACK = re.compile(r"\b(?:\d*x?pack|combo|promo|docena|duo)\b")
INSUMO = re.compile(r"\b(?:cartuchos?|tintas?|toner|botellas? de|cintas? para|tanque de mantenimiento|bateria para|cabezal(?:es)?|placa base|repuestos?|cargador para|funda|soporte para|inye[ck]tor|injector)\b")      # para una impresora o equipo, no el equipo
COLORES = {"amarill": "y", "yellow": "y", "cyan": "c", "cian": "c", "magenta": "m", "negr": "k", "black": "k"}
TALLA = r"(?i)\s*(?:[-–,/]\s*)?\btalla:?\s*[\w./]+\s*$|\s+[-–]\s+\d{1,2}(?:[.,]5)?\s*$"
VACIAS = set("de del la el los las y e para por en a al un una x marca nuevo caja frasco bolsa".split())


def normal(nombre):
    """'Leche PIL Entera 1 Lt.' -> 'leche pil entera 1l'"""
    n = unicodedata.normalize("NFKD", str(nombre).lower()).encode("ascii", "ignore").decode()
    n = re.sub(r"(\d)[.,](\d)", r"\1p\2", n)
    n = re.sub(r"\b([a-z]+\d+)\+", r"\1plus", n)        # S20 y S20+ no son lo mismo
    n = re.sub(r"(\d)\s*([a-z]+)\b", lambda m: m[1] + UNIDADES.get(m[2], m[2]) if m[2] in UNIDADES or len(m[2]) <= 3 else m[0], n)
    return " ".join(t for t in re.findall(r"[a-z0-9]+", n) if t not in VACIAS)


def reparar(nombre):
    """'azÃºcar' -> 'azúcar': textos que la tienda guardó con la codificación equivocada."""
    if "Ã" not in nombre and "Â" not in nombre:
        return nombre
    try:
        return nombre.encode("latin-1").decode("utf-8")
    except UnicodeError:
        return nombre


def numeros(n):
    return " ".join(sorted({t for t in n.split() if re.search(r"\d", t)}))


def barras(x):
    """El código de barras, solo si su dígito verificador es correcto: varias tiendas ponen ahí un código interno."""
    if not isinstance(x, str) or not re.fullmatch(r"\d{8}|\d{12,14}", x):
        return None
    n = [int(c) for c in x.zfill(14)]
    return x.lstrip("0") if (10 - sum(v * (3 if i % 2 == 0 else 1) for i, v in enumerate(n[:13])) % 10) % 10 == n[13] else None


def hipermaxi():
    """No se lee con scraper.py: viene del archivo diario de Mauricio Foronda. Precio: mediana del último mes en tres ciudades."""
    h = pd.read_parquet(DATOS / "historial_precios.parquet")
    h = h[h["tienda"] == "hipermaxi"]
    h = h[h["mes"] == h["mes"].max()]
    h = h[h["ultimo"] >= h["ultimo"].max() - pd.Timedelta(days=7)].dropna(subset=["nombre"])
    return pd.DataFrame(dict(tienda="hipermaxi", id=h["id"], nombre=h["nombre"], categoria=h["categoria"], precio=h["precio"].astype(float),
                             moneda="BOB", disponible=True, momento=h["ultimo"], evento="alta"))


def leer():
    archivos = [str(f) for f in DATOS.glob("*/2*T*.parquet") if f.parent.name != "ranking"]
    d = duckdb.execute("""select split_part(filename, '/', -2) tienda, id, sku, nombre, marca, categoria, ean, url, precio, precio_lista, moneda,
            disponible, stock, evento, momento
        from read_parquet($1, union_by_name=true, filename=true)
        qualify row_number() over (partition by split_part(filename, '/', -2), id order by momento desc) = 1""", [archivos]).df()
    d = pd.concat([d.assign(id=d["id"].astype(str)), hipermaxi()], ignore_index=True)
    d["disponible"] = d["disponible"].astype("boolean")
    d = d[(d["evento"] != "baja") & ~d["tienda"].isin(NO_TIENDA) & d["nombre"].fillna("").str.len().gt(2) & ~d["nombre"].isin(["#VALUE!", "#N/A", "#REF!", "#NAME?"])].drop(columns="evento")
    d["nombre"] = d["nombre"].map(reparar)
    d["moneda"] = d["tienda"].map(MONEDA).fillna(d["moneda"])
    d.loc[(d["precio"] <= 0) | d["tienda"].isin(SIN_PRECIO), ["precio", "precio_lista"]] = np.nan
    relleno = d["precio"].eq(1) & d["precio"].eq(1).where(d["precio"].notna()).astype(float).groupby(d["tienda"]).transform("mean").gt(.5)      # 'a consultar', escrito como 1
    d.loc[relleno, ["precio", "precio_lista"]] = np.nan
    centavos(d)
    d.loc[d["tienda"].eq("bgamer.pro") & d["disponible"].eq(False).fillna(False), ["precio", "precio_lista"]] = np.nan    # infla lo agotado
    d["bs"] = d["precio"].where(d["moneda"] != "USD", d["precio"] * 11)      # aproximado: solo para descartar uniones absurdas
    # Tiendas con una web por ciudad: misma empresa, queda la primera de cada producto
    d["empresa"] = d["tienda"].str.replace(r"^(?!importaciones)\w+\.(ardunel\.com\.bo)$", r"\1", regex=True)
    d["n"] = d["nombre"].map(normal)
    d = d[~(d["empresa"].ne(d["tienda"]) & d.duplicated(["empresa", "n"]))]
    # Cada talla de un zapato figura como producto aparte: queda una sola fila
    sin_talla = d["nombre"].str.replace(TALLA, "", regex=True)
    con_talla = sin_talla.ne(d["nombre"]) & sin_talla.str.len().gt(8)
    d = d[~(con_talla & pd.DataFrame(dict(e=d["empresa"], n=sin_talla.str.lower(), c=con_talla)).duplicated())]
    d["nombre"] = d["nombre"].where(~con_talla, sin_talla)
    d["n"] = d["nombre"].map(normal)
    d["ean"] = d["ean"].map(barras)
    return d.reset_index(drop=True)


def parejas(d, usar_ean=True, umbral=PARECIDO):
    """Pares de filas de tiendas distintas que son el mismo producto; `parecido` es 2 si coincide el código o el modelo."""
    pares = []

    def por_igual(columna):
        g = d.loc[columna.notna()].assign(k=columna).drop_duplicates(["empresa", "k"])
        for idx in g.groupby("k").indices.values():
            if len(idx) > 1:
                i = g.index[idx]
                pares.extend((i[0], j, 2.0) for j in i[1:])
    if usar_ean:
        por_igual(d["ean"])
    por_igual(d["nombre"].map(clave))
    # El código del fabricante o del mayorista, solo si la marca también coincide: cada tienda usa además códigos propios
    codigo = d["sku"].fillna("").str.upper().str.replace(r"[^A-Z0-9]", "", regex=True)
    sirve = codigo.str.contains("[A-Z]") & codigo.str.contains(r"\d") & (codigo.str.len() >= 4) & d["marca"].fillna("").ne("")
    por_igual((d["marca"].map(normal, na_action="ignore") + " " + codigo).where(sirve))
    # Nombres parecidos: solo se comparan los que comparten exactamente los mismos números
    num = d["n"].map(numeros)
    marca = d["nombre"].str.lower().str.extract(MARCA)[0]
    x = TfidfVectorizer(token_pattern=r"\S+", sublinear_tf=True, dtype=np.float32).fit_transform(d["n"])
    palabras = d["n"].str.split().str.len() - num.str.split().str.len()
    juego = [frozenset(n.split()) for n in d["n"]]
    empresa = pd.factorize(d["empresa"])[0]
    sirve = np.flatnonzero(((num != "") & (palabras >= 2)).to_numpy())
    for idx in pd.Series(sirve).groupby(num.to_numpy()[sirve]).indices.values():
        filas = sirve[idx]
        if len(filas) < 2 or len(np.unique(empresa[filas])) < 2:
            continue
        for a in range(0, len(filas), 2000):
            m = (x[filas[a:a + 2000]] @ x[filas].T).tocoo()
            ok = m.data >= umbral
            i, j, v = filas[a + m.row[ok]], filas[m.col[ok]], m.data[ok]
            ok = (i < j) & (empresa[i] != empresa[j])
            # si cada nombre tiene una palabra que el otro no, son variantes: durazno y mango, con sal y sin sal
            pares.extend((a_, b_, v_) for a_, b_, v_ in zip(i[ok], j[ok], v[ok])
                         if juego[a_] <= juego[b_] or juego[b_] <= juego[a_])
    p = pd.DataFrame(pares, columns=["a", "b", "parecido"]).sort_values("parecido", ascending=False).drop_duplicates(["a", "b"])
    ma, mb = marca.loc[p["a"]].to_numpy(), marca.loc[p["b"]].to_numpy()
    ea, eb = d["ean"].loc[p["a"]].to_numpy(), d["ean"].loc[p["b"]].to_numpy()
    choca = (pd.notna(ma) & pd.notna(mb) & (ma != mb))
    # Solo el código de barras une precios muy distintos. Por nombre tampoco se une un pack con la unidad suelta
    mismo_ean = pd.notna(ea) & (ea == eb)
    insumo = d["n"].str.contains(INSUMO)
    choca |= ~mismo_ean & (insumo.loc[p["a"]].to_numpy() != insumo.loc[p["b"]].to_numpy())
    # La misma tinta en dos colores lleva a veces el mismo código
    color = d["n"].map(lambda n: "".join(sorted({c for x, c in COLORES.items() if x in n}))).where(insumo, "")
    ca, cb = color.loc[p["a"]].to_numpy(), color.loc[p["b"]].to_numpy()
    choca |= ~mismo_ean & (ca != "") & (cb != "") & (ca != cb)
    por_nombre = (p["parecido"] < 2).to_numpy()
    pack = d["nombre"].str.lower().str.contains(PACK)
    choca |= por_nombre & (pack.loc[p["a"]].to_numpy() != pack.loc[p["b"]].to_numpy())
    razon = d["bs"].loc[p["a"]].to_numpy() / d["bs"].loc[p["b"]].to_numpy()
    choca |= ~mismo_ean & ((razon > MAS_CARO) | (razon < 1 / MAS_CARO))
    if usar_ean:
        choca |= pd.notna(ea) & pd.notna(eb) & (ea != eb)
    return p[~choca]


def grupos(d, p):
    """Junta los pares, del más al menos parecido. Un nombre genérico no puede unir dos variantes: todos deben calzar con todos."""
    juego = [frozenset(n.split()) for n in d["n"]]
    bs, ean = d["bs"].tolist(), d["ean"].tolist()
    grupo = {}
    for a, b, v in p[["a", "b", "parecido"]].itertuples(index=False, name=None):
        ga, gb = grupo.setdefault(a, [a]), grupo.setdefault(b, [b])
        if ga is gb:
            continue
        if v < 2 and not all(juego[x] <= juego[y] or juego[y] <= juego[x] for x in ga for y in gb):
            continue
        q = [bs[x] for x in ga + gb if bs[x] == bs[x]]
        if q and max(q) > MAS_CARO * min(q) and not (ean[a] and ean[a] == ean[b]):        # que tampoco se junten de a poco, pasando por un tercero
            continue
        ga.extend(gb)
        for x in gb:
            grupo[x] = ga
    return pd.Series([min(grupo[i]) if i in grupo else i for i in range(len(d))], index=d.index)


def medir():
    d = leer()
    e = d[d["ean"].notna()].drop_duplicates(["empresa", "ean"]).reset_index(drop=True)
    reales = {(a, b) for i in e.groupby("ean").indices.values() if len(i) > 1 for x, a in enumerate(i) for b in i[x + 1:]
              if e.at[a, "empresa"] != e.at[b, "empresa"]}
    print(f"{len(e)} productos con código de barras; {len(reales)} pares verdaderos entre tiendas")
    for u in (.7, .8, .9):
        p = {tuple(sorted(x)) for x in parejas(e, usar_ean=False, umbral=u)[["a", "b"]].itertuples(index=False, name=None)}
        bien = len(p & reales)
        if u == PARECIDO:
            mal = [(e.at[a, "nombre"][:60], e.at[b, "nombre"][:60]) for a, b in sorted(p - reales)]
        print(f"umbral {u}: {len(p)} pares, precisión {bien / max(len(p), 1):.0%}, encuentra {bien / len(reales):.0%}")
    print("Pares con códigos distintos:", *mal[:25], sep="\n  ")


def centavos(d):
    """Estas tiendas publican el precio en centavos."""
    d.loc[d["tienda"].isin(CENTAVOS), ["precio", "precio_lista"]] /= 100


def main():
    d = leer()
    d["grupo"] = grupos(d, parejas(d))
    d.drop(columns=["n", "bs"]).to_parquet(DATOS / "catalogo.parquet", index=False)
    t = d.groupby("grupo")["empresa"].nunique()
    print(f"{len(d)} productos de {d['empresa'].nunique()} tiendas, {d['precio'].notna().sum()} con precio")
    print(f"{(t > 1).sum()} productos en 2 o más tiendas, {(t > 3).sum()} en 4 o más")


def prueba():
    assert normal("Leche PIL Entera 1 Lt.") == normal("leche pil entera 1L") == "leche pil entera 1l"
    assert reparar("sin az\u00c3\u00bacar") == "sin azúcar" and reparar("SÃO") == "SÃO"
    c = pd.DataFrame(dict(tienda=[min(CENTAVOS), "otra"], precio=[1990.0, 1990], precio_lista=[2500.0, 2500]))
    centavos(c)
    assert c["precio"].tolist() == [19.9, 1990] and c["precio_lista"].tolist() == [25, 2500]
    assert barras("4002667011760") and not barras("4002667011761")
    d = pd.DataFrame(dict(empresa=["a", "b", "b", "c"], ean=[None] * 4, nombre=["Biogurt PIL con probióticos durazno 1 Lt", "BIOGURT CON PROBIOTICOS PIL DURAZNO 1L", "Biogurt PIL con probióticos durazno 2 L", "Biogurt PIL con probióticos mango 1L"], bs=[10.0, 11, 20, 10],
                          sku=None, marca=None))
    d["n"] = d["nombre"].map(normal)
    assert parejas(d)[["a", "b"]].values.tolist() == [[0, 1]] and normal("Galaxy S20+") != normal("Galaxy S20")
    assert grupos(d, parejas(d)).tolist() == [0, 0, 2, 3]
    d = pd.DataFrame(dict(empresa=["a", "b", "c"], ean=None, nombre=["Sirena", "Bocina exterior", "Taza"], bs=[1.0, 2, 1], sku=["W-042", "w042", "W042"], marca=["Dimax", "DIMAX", "Otra"]))
    d["n"] = d["nombre"].map(normal)
    assert parejas(d)[["a", "b"]].values.tolist() == [[0, 1]]       # el código solo vale con la misma marca
    assert not len(parejas(d.assign(nombre=["Tinta T544 cyan", "Tinta T544 amarillo", "x"], n=["tinta t544 cyan", "tinta t544 amarillo", "x"])))
    assert not len(parejas(d.assign(bs=[1.0, 9, 1])))        # ni con el mismo código si uno cuesta 9 veces más
    d = pd.DataFrame(dict(empresa=["a", "b", "c", "d"], ean=None, nombre=["Impresora Epson L4150", "Tinta para Epson L4150", "Epson L4150", "Epson L4150 wifi"], bs=[1000.0, 900, 2500, 5000], sku=None, marca=None))
    d["n"] = d["nombre"].map(normal)
    assert grupos(d, parejas(d)).tolist() in ([0, 1, 0, 3], [0, 1, 2, 2])       # la tinta no es la impresora, y 1000 no llega a 5000 pasando por 2500
    print("prueba: bien")


if __name__ == "__main__":
    {"medir": medir, "prueba": prueba}.get("".join(sys.argv[1:]), main)()
