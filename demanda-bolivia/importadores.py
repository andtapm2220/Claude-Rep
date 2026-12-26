"""Quién importa qué, con fuentes públicas. Las bases de Bolivia no nombran al importador.

  python importadores.py                 todo (lo ya bajado no se repite)
  python importadores.py peru            exportaciones de Perú a Bolivia (SUNAT, semanal)
  python importadores.py paraguay        exportaciones de Paraguay a Bolivia (último mes)
  python importadores.py oea             importadores certificados por la Aduana de Bolivia
  python importadores.py cruzar          vincula esos embarques con empresas bolivianas
  python importadores.py estimar         reparto estimado de medicamentos (NANDINA 3004)
  python importadores.py prueba          prueba corta, sin internet

Salidas en datos/importadores/*.parquet. Pausa de 1 s y se detiene ante 401, 403 o 405.
Ni Perú ni Paraguay publican al comprador boliviano: el vínculo con la empresa boliviana
es un CRUCE por nombre de producto o de empresa, no un dato de aduana.

No conectadas (26-12-2026): manifiestos de Matarani e Ilo (captcha); manifiestos del Callao
(consignatario oculto por la ley peruana 29733); manifestación marítima de Chile (solo naves).
aduanet.gob.pe va por HTTP porque corta las conexiones HTTPS.
"""
import datetime as dt
import io
import re
import sys
import tempfile
import time
import unicodedata
import zipfile
from pathlib import Path

import duckdb
import pandas as pd
import requests

from registros import proveedor

RAIZ = Path(__file__).parent / "datos"
SALIDA = RAIZ / "importadores"
SUNAT = "http://www.aduanet.gob.pe/aduanas/informae/"
PY = "https://datosabiertos.aduana.gov.py"
OEA = "https://www.aduana.gob.bo/OEA"
MESES = "ENERO FEBRERO MARZO ABRIL MAYO JUNIO JULIO AGOSTO SEPTIEMBRE OCTUBRE NOVIEMBRE DICIEMBRE".split()

sesion = requests.Session()
sesion.headers["User-Agent"] = "Mozilla/5.0 (compatible; catalogo-precios/1.0)"
_ultima = {}


def pedir(url, **k):
    host = url.split("/")[2]
    time.sleep(max(0, _ultima.get(host, 0) + 1 - time.monotonic()))
    r = sesion.get(url, timeout=120, **k)
    _ultima[host] = time.monotonic()
    if r.status_code in (401, 403, 405):
        sys.exit(f"Bloqueado: {r.status_code} en {url}")
    r.raise_for_status()
    return r


def guardar(nombre, d):
    SALIDA.mkdir(parents=True, exist_ok=True)
    d.to_parquet(SALIDA / f"{nombre}.parquet", index=False)
    print(f"{nombre}: {len(d):,} filas")


# --- Perú ---

def filas_peru(registros):
    """Solo destino Bolivia. No guarda RUC, direcciones ni nombres de personas."""
    for r in registros:
        if r["CPAIDES"] != "BO":
            continue
        juridica = str(r["NDOC"]).startswith("20")          # RUC 20: persona jurídica
        yield dict(fecha=str(r["FEMB"] or r["FNUM"]), aduana=r["CADU"], via=r["CVIATRA"],
                   declaracion=r["NDCL"], serie=str(r["NSER"]).strip(),
                   exportador=(" ".join(r["DNOMBRE"].split()) or "(sin nombre)") if juridica else "PERSONA NATURAL",
                   nandina=str(r["PART_NANDI"] or "").zfill(10),
                   descripcion=" ".join(dict.fromkeys(x.strip() for x in (r["DCOM"], r["DMER2"], r["DMER3"]) if x.strip())),
                   fob=r["VFOBSERDOL"], kilos=r["VPESNET"])


def peru():
    """SUNAT publica un archivo por semana y solo deja las últimas ~10: conviene bajar cada semana."""
    from dbfread import DBF
    indice = pedir(SUNAT + "presentacion_bases_web.htm").text
    ruta = SALIDA / "peru_bolivia.parquet"
    viejo = pd.read_parquet(ruta) if ruta.exists() else pd.DataFrame(columns=["archivo"])
    nuevos = []
    for nombre in sorted(set(re.findall(r"informae\\(x\d{8}\.zip)", indice))):
        if nombre in set(viejo.archivo):
            continue
        with tempfile.TemporaryDirectory() as tmp:
            with zipfile.ZipFile(io.BytesIO(pedir(SUNAT + nombre).content)) as z:
                dbf = next(n for n in z.namelist() if n.upper().endswith(".DBF"))
                z.extract(dbf, tmp)
            filas = pd.DataFrame(filas_peru(DBF(f"{tmp}/{dbf}", encoding="latin-1"))).assign(archivo=nombre)
        nuevos.append(filas)
        print(f"  {nombre}: {len(filas)} líneas a Bolivia")
    if nuevos:
        d = pd.concat([viejo, *nuevos]).drop_duplicates(["declaracion", "aduana", "serie", "fecha"], keep="last")
        guardar("peru_bolivia", d)


# --- Paraguay ---

def numero(serie):
    return pd.to_numeric(serie.str.replace(".", "", regex=False).str.replace(",", ".", regex=False), errors="coerce")


def filas_paraguay(d):
    d = d[(d["OPERACION"] == "EXPORTACION") & (d["PAIS PROCEDENCIA/DESTINO"] == "BO - BOLIVIA")]
    return pd.DataFrame(dict(
        anio=d["AÑO"], mes=d["MES"], regimen=d["REGIMEN"], aduana=d["ADUANA"], via=d["MEDIO TRANSPORTE"],
        origen=d["PAIS ORIGEN"], nandina=d["POSICION "].str.replace(".", "", regex=False).str[:10],
        descripcion=d["MERCADERIA"], marca=d["MARCA ITEM"], fob=numero(d["FOB DOLAR"]), kilos=numero(d["KILO NETO"])))


def paraguay(meses=1):
    lista = pedir(PY + "/ddaa/mainctrl/listaArchivos").json()
    archivos = [a for a in lista if a["fileName"].endswith("Nivel_Item") and a["ext"] == "csv"]
    for a in sorted(archivos, key=lambda a: -a["id"])[:int(meses)]:
        destino = SALIDA / f"paraguay_{a['fileName'][:-11]}.parquet"
        if destino.exists():
            print(f"{destino.stem}: ya está")
            continue
        url = f"{PY}/{a['directory']}{a['fileName']}.csv"
        with tempfile.NamedTemporaryFile() as tmp:
            total, limite = None, time.monotonic() + 900
            while total is None or tmp.tell() < total:         # pesa ~300 MB: retoma si se corta
                if time.monotonic() > limite:
                    sys.exit("paraguay: demasiado lento, probar más tarde")
                try:
                    desde = {"Range": f"bytes={tmp.tell()}-"} if tmp.tell() else {}
                    with pedir(url, headers=desde, stream=True) as r:
                        if desde and r.status_code != 206:
                            tmp.seek(0), tmp.truncate()
                        total = tmp.tell() + int(r.headers["content-length"])
                        for parte in r.iter_content(1 << 20):
                            tmp.write(parte)
                except requests.ConnectionError:
                    pass
            tmp.flush()
            partes = pd.read_csv(tmp.name, dtype=str, chunksize=50_000, encoding="utf-8", encoding_errors="replace")
            guardar(destino.stem, pd.concat([filas_paraguay(p) for p in partes]))


# --- Aduana de Bolivia: operadores económicos autorizados ---

def oea():
    import pdfplumber
    enlace = re.search(r'href="([^"]*EMPRESAS[^"]*CERTIFICADAS[^"]*\.pdf)"', pedir(OEA).text)[1]
    url = requests.compat.urljoin(OEA, enlace)
    filas = []
    with pdfplumber.open(io.BytesIO(pedir(url).content)) as pdf:
        for pagina in pdf.pages:
            for tabla in pagina.extract_tables():
                for f in tabla:
                    c = [" ".join((x or "").split()) for x in f]
                    if len(c) >= 5 and c[0].isdigit():       # c[1] es el NIT: no se guarda
                        filas.append(dict(empresa=proveedor(c[2]), tipo=c[3], estado=c[4], url=url))
    guardar("oea", pd.DataFrame(filas))


# --- Cruces ---

def plano(texto):
    t = unicodedata.normalize("NFKD", str(texto or "").replace("Ð", "Ñ")).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^A-Z0-9]+", " ", t.upper()).split())


SOBRA = set("SA SAC SAA SRL LTDA LTD SOCIEDAD ANONIMA CERRADA LIMITADA S A C R L E I DE DEL Y CIA COMPANIA EIRL "
            "PERU PERUANA BOLIVIA BOLIVIANA INDUSTRIA INDUSTRIAS INDUSTRIAL COMERCIAL CORPORACION GRUPO LABORATORIO "
            "LABORATORIOS DISTRIBUIDORA IMPORTADORA EXPORTADORA".split())


def nombre_clave(nombre):
    """Lo distintivo de una razón social: 'SOFTYS PERU S.A.C.' y 'Softys Bolivia S.A.' -> 'SOFTYS'."""
    return " ".join(p for p in plano(nombre).split() if p not in SOBRA)


def marcas_agemed():
    """Nombres comerciales que tiene un solo titular y no son el nombre genérico."""
    p = pd.read_parquet(RAIZ / "registros" / "agemed_precios.parquet")
    p = p[(p.empresa != "PERSONA NATURAL") & p.empresa.notna() & p.comercial.notna()].copy()
    genericos = {w for g in p.generico.dropna() for w in plano(g).split()}
    p["marca"] = p.comercial.map(lambda x: re.split(r" \d| X \d", plano(x))[0])
    p = p[p.marca.map(lambda m: len(m) >= 5 and not set(m.split()) <= genericos)]
    p["titular"] = p.empresa.map(nombre_clave)
    u = p.groupby("marca").agg(n=("titular", "nunique"), empresa=("empresa", "first"), pais=("pais", "first"))
    return u[u.n == 1].drop(columns="n")


def embarques():
    """Perú y Paraguay en una sola tabla."""
    partes = []
    ruta = SALIDA / "peru_bolivia.parquet"
    if ruta.exists():
        d = pd.read_parquet(ruta)
        partes.append(d.assign(pais="PERU", marca="", mes=d.fecha.str[:6]))
    for r in SALIDA.glob("paraguay_*.parquet"):
        d = pd.read_parquet(r)
        anio, mes = r.stem.split("_")[1:]
        partes.append(d.assign(pais="PARAGUAY", exportador="", mes=f"{anio}{MESES.index(mes) + 1:02d}"))
    if not partes:
        sys.exit("Primero: python importadores.py peru paraguay")
    return pd.concat(partes, ignore_index=True)[
        ["pais", "mes", "exportador", "marca", "nandina", "descripcion", "fob", "kilos"]]


def empresas_bolivia():
    nombres = []
    for ruta, col in ((SALIDA / "oea.parquet", "empresa"), (RAIZ / "registros" / "agemed_certificadas.parquet", "empresa"),
                      (RAIZ / "registros" / "agemed_precios.parquet", "empresa"),
                      (RAIZ / "registros" / "sicoes_resueltos.parquet", "proveedor")):
        if ruta.exists():
            nombres += list(pd.read_parquet(ruta)[col].dropna())
    r = {}
    for n in nombres:          # el primero gana: OEA y AGEMED antes que SICOES
        clave = nombre_clave(n)
        if len(clave) >= 5 and "PERSONA NATURAL" not in n:
            r.setdefault(clave, n)
    return r


def cruzar():
    e = embarques()
    e["texto"] = [f" {plano(a)} {plano(b)} " for a, b in zip(e.descripcion, e.marca)]
    vinculos = []
    med = e[e.nandina.str.startswith("30")]
    for marca, t in marcas_agemed().iterrows():
        m = med[med.texto.str.contains(f" {marca} ", regex=False) & (med.pais == plano(t.pais))]
        vinculos.append(m.assign(empresa_bolivia=t.empresa, evidencia="producto registrado en AGEMED: " + marca))
    bolivianas = empresas_bolivia()
    for exportador in e.exportador.unique():
        clave = nombre_clave(exportador)
        if clave in bolivianas:
            vinculos.append(e[e.exportador == exportador].assign(
                empresa_bolivia=bolivianas[clave], evidencia="mismo nombre que el exportador (supuesto)"))
    d = pd.concat(vinculos).drop(columns="texto")
    d = d[~d.index.duplicated()]                     # un embarque cuenta una sola vez
    guardar("vinculos", d)
    d = d.assign(tipo=d.evidencia.str.split(":").str[0])
    for tipo, g in d.groupby("tipo"):
        print(f"\n{tipo}: {g.fob.sum():,.0f} USD FOB")
        print(g.groupby(["empresa_bolivia", "pais"]).fob.sum().sort_values(ascending=False).head(10).round().to_string())
    print(f"\nCapítulo 30 vinculado por producto: {d[d.tipo.str.startswith('producto')].fob.sum():,.0f} "
          f"de {med.fob.sum():,.0f} USD FOB embarcados (cálculo)")


# --- Estimación de medicamentos ---

def pais_clave(p):
    p = plano(p)
    for inicio in ("REINO UNIDO", "RUSIA", "COREA", "CHECA", "REPUBLICA CHECA"):
        if p.startswith(inicio):
            return inicio.replace("REPUBLICA ", "")
    return p


def repartir(valor, pesos):
    """valor: USD por país. pesos: filas (pais, empresa, peso). Lo que no tiene empresa queda sin asignar."""
    t = pesos.groupby(["pais", "empresa"]).peso.sum()
    cuota = t / t.groupby("pais").transform("sum")
    r = cuota * cuota.index.get_level_values("pais").map(valor).fillna(0).values
    return r.groupby("empresa").sum()


def estimar():
    anio = duckdb.sql(f"""select max(gestion) from (select gestion from '{RAIZ}/importaciones/ine_*.parquet'
        group by 1 having count(distinct mes) = 12)""").fetchall()[0][0]
    d = duckdb.sql(f"""select despai, sum(fro) v from '{RAIZ}/importaciones/ine_{anio}.parquet'
        where starts_with(nandina, '3004') group by 1""").df()
    valor = d.groupby(d.despai.map(pais_clave)).v.sum()

    p = pd.read_parquet(RAIZ / "registros" / "agemed_precios.parquet")
    p = p[p.empresa.notna() & p.pais.notna()].copy()
    p["pais"] = p.pais.map(pais_clave)
    p = p[p.pais != "BOLIVIA"].copy()
    nombres = p.empresa.groupby(p.empresa.map(nombre_clave)).agg(lambda x: x.mode()[0])   # una grafía por empresa
    p["empresa"] = p.empresa.map(nombre_clave).map(nombres)
    precio = pd.to_numeric(p.precio_max_importador_bs, errors="coerce")
    precio = precio.fillna(pd.to_numeric(p.precio_max_farmacia_bs, errors="coerce"))
    # Precio relativo al del mismo genérico: compara caro y barato sin mezclar ampollas con tabletas
    relativo = (precio / precio.groupby([p.generico, p.forma]).transform("median")).clip(0.25, 4).fillna(1)
    productos = p.drop_duplicates(["pais", "empresa", "registro", "comercial"])
    metodos = dict(
        por_producto=productos.assign(peso=1),                                  # cada producto registrado pesa igual
        por_precio=productos.assign(peso=relativo.loc[productos.index]),        # pesa su precio relativo
        por_empresa=p.drop_duplicates(["pais", "empresa"]).assign(peso=1))      # partes iguales dentro de cada país
    r = pd.DataFrame({k: repartir(valor, v) for k, v in metodos.items()}).fillna(0)
    total = valor.sum()
    r = r.rename(index={"PERSONA NATURAL": "SIN RAZÓN SOCIAL EN LA LISTA (varios)"})
    r = r.assign(central=r.por_producto, minimo=r[list(metodos)].min(axis=1), maximo=r[list(metodos)].max(axis=1),
                 anio=anio).sort_values("central", ascending=False)
    guardar("estimacion_medicamentos", r.rename_axis("empresa").reset_index())
    asignado = r.central.sum()
    anonimo = r.central.get("SIN RAZÓN SOCIAL EN LA LISTA (varios)", 0)
    print(f"\nNANDINA 3004, {anio}: {total / 1e6:.1f} M USD CIF (INE). Repartido {asignado / 1e6:.1f} M; "
          f"sin asignar {1 - asignado / total:.0%} (países sin registro en la lista); "
          f"{anonimo / total:.0%} a titulares sin razón social")
    print((r[["central", "minimo", "maximo"]].head(15) / 1e6).round(1).to_string())


def prueba():
    base = dict(CPAIDES="BO", NDOC="20123456789", FEMB=20261201, FNUM=1, CADU="262", CVIATRA="7", NDCL="1", NSER=" 1",
                DNOMBRE="ACME SAC", PART_NANDI=3004902900, DCOM="X", DMER2="X", DMER3="", VFOBSERDOL=1, VPESNET=1)
    a, b = filas_peru([base, dict(base, NDOC="10123456789", DNOMBRE="JUAN PEREZ"), dict(base, CPAIDES="CL")])
    assert a["exportador"] == "ACME SAC" and a["descripcion"] == "X" and b["exportador"] == "PERSONA NATURAL"
    assert nombre_clave("SOFTYS PERU S.A.C.") == nombre_clave("Softys Bolivia S.A.") == "SOFTYS"
    assert numero(pd.Series(["6215,89", ",0", "1.234,5"])).tolist() == [6215.89, 0, 1234.5]
    pesos = pd.DataFrame(dict(pais=["PERU", "PERU", "CHILE"], empresa=["A", "B", "A"], peso=[3, 1, 1]))
    r = repartir(pd.Series(dict(PERU=100, CHILE=10, INDIA=5)), pesos)
    assert r.to_dict() == dict(A=85, B=25)
    print("prueba: bien")


if __name__ == "__main__":
    ordenes = dict(peru=peru, paraguay=paraguay, oea=oea, cruzar=cruzar, estimar=estimar, prueba=prueba)
    args = sys.argv[1:] or ["peru", "paraguay", "oea", "cruzar", "estimar"]
    if set(args) - set(ordenes):
        sys.exit(__doc__)
    for nombre in args:
        ordenes[nombre]()
