"""Seguimiento de lo que entra a Bolivia, con datos oficiales y gratuitos.

  python importaciones.py bajar [2024 2025 ...]   baja INE y Chile (por defecto, los 3 últimos años)
  python importaciones.py ficha 851713            por código arancelario (4 a 10 dígitos)
  python importaciones.py ficha "leche en polvo"  por texto de la descripción
  python importaciones.py radar                   productos que más suben, últimos 3 meses contra un año antes
  python importaciones.py brecha 2024             lo que cada país declara enviar contra lo que Bolivia declara
  python importaciones.py verificar               contrasta el INE con Comtrade
  python importaciones.py prueba                  sin red

Fuentes: INE Bolivia (importaciones por mes, NANDINA, origen y aduana), Aduana de Chile
(salidas con destino Bolivia; no incluye la carga en tránsito) y UN Comtrade (lo que
declara cada país). La brecha no es contrabando: también influyen tránsito,
reexportación, fechas y clasificación.
"""
import datetime as dt
import html
import re
import sys
import tempfile
import time
import zipfile
from pathlib import Path

import duckdb
import pandas as pd
import python_calamine
import requests

DATOS = Path(__file__).parent / "datos" / "importaciones"
INE = "https://www.ine.gob.bo/index.php/estadisticas-economicas/comercio-exterior/importaciones-bases-de-datos/"
CHILE = "https://www.aduana.cl/base-de-datos-operaciones-de-salida/aduana/2024-11-12/153724.html"
COMTRADE = "https://comtradeapi.un.org"
BOLIVIA, BOLIVIA_CL = 68, "221"
RADAR_MINIMO = 300_000      # dólares CIF en el trimestre; evita porcentajes enormes sobre montos chicos
# Nombre en el INE -> código de Comtrade
PAISES = {"CHINA": 156, "BRASIL": 76, "ARGENTINA": 32, "CHILE": 152, "PERU": 604, "ESTADOS UNIDOS": 842}
# El INE trae algunos nombres con codificación antigua: "Villaz¢n"
TILDES = str.maketrans({"\xa0": "á", "\x82": "é", "¡": "í", "¢": "ó", "£": "ú", "¤": "ñ", "Ð": "Ñ"})

sesion = requests.Session()
sesion.headers["User-Agent"] = "Mozilla/5.0 (compatible; catalogo-precios/1.0)"


def bajar_archivo(url, destino):
    r = sesion.get(url, timeout=180)
    r.raise_for_status()
    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = destino.with_suffix(".tmp")
    tmp.write_bytes(r.content)
    tmp.replace(destino)


def enlaces(url):
    r = sesion.get(url, timeout=60)
    r.raise_for_status()
    r.encoding = "utf-8"
    for u, t in re.findall(r'<a[^>]*href="([^"#]+)"[^>]*>(.*?)</a>', r.text, re.S):
        yield html.unescape(re.sub(r"<[^>]+>|\s+", " ", t)).strip(), requests.compat.urljoin(url, u)


def convertir_ine(origen, destino):
    filas = python_calamine.CalamineWorkbook.from_path(str(origen)).get_sheet_by_index(0).to_python()
    n = next(i for i, f in enumerate(filas) if "NANDINA" in [str(v).strip().upper() for v in f])
    d = pd.DataFrame(filas[n + 1:], columns=[str(v).strip().upper() for v in filas[n]])
    d = d.rename(columns={"KILBRU": "KILOS"})
    d = d[["GESTION", "MES", "DESADU", "DESMED", "DESPAI", "NANDINA", "DESNAN", "KILOS", "FRO", "FOB"]]
    for c in ("GESTION", "MES", "KILOS", "FRO", "FOB"):
        d[c] = pd.to_numeric(d[c], errors="coerce")
    d = d.dropna(subset=["GESTION", "MES"]).astype({"GESTION": int, "MES": int})
    for c in ("DESADU", "DESMED", "DESPAI", "NANDINA", "DESNAN"):
        d[c] = d[c].astype(str).str.translate(TILDES).str.strip()
    vacios = int(d[["KILOS", "FRO", "FOB"]].isna().any(axis=1).sum())
    if vacios:
        print(f"  aviso: {vacios} filas sin valor o peso")
    d.rename(columns=str.lower).to_parquet(destino, index=False)
    return len(d)


def bajar(anios):
    """Vuelve a bajar un año solo si cambió su enlace: el INE publica uno nuevo al actualizar."""
    hechos = 0
    for texto, url in enlaces(INE):
        m = re.match(r"IMPORTACIONES.*?((?:19|20)\d\d)", texto)
        if not m or int(m[1]) not in anios:
            continue
        crudo = DATOS / "crudos" / f"ine_{m[1]}_{url.split('/')[-2]}.xlsx"
        if crudo.exists() and (DATOS / f"ine_{m[1]}.parquet").exists():
            print(f"INE {m[1]}: sin cambios")
        else:
            bajar_archivo(url, crudo)
            print(f"INE {texto}: {convertir_ine(crudo, DATOS / f'ine_{m[1]}.parquet'):,} registros")
        hechos += 1
    if not hechos:
        sys.exit("El INE no muestra esos años; revisar si cambió la página")
    for texto, url in enlaces(CHILE):
        if texto.isdigit() and int(texto) in anios and url.endswith((".zip", ".csv", ".rar")):
            crudo = DATOS / "crudos" / f"chile_{texto}_{url.split('/')[-1]}"
            if crudo.exists() and (DATOS / f"chile_{texto}.parquet").exists():
                print(f"Chile {texto}: sin cambios")
                continue
            bajar_archivo(url, crudo)
            contenido = crudo.read_bytes()
            if url.endswith(".zip"):
                with zipfile.ZipFile(crudo) as z:
                    contenido = z.read(next(n for n in z.namelist() if n.lower().endswith(".csv")))
            elif url.endswith(".rar"):
                import libarchive   # usa la libarchive del sistema (Linux la trae)
                with libarchive.file_reader(str(crudo)) as a:
                    contenido = next(b"".join(e.get_blocks()) for e in a if e.pathname.lower().endswith(".csv"))
            csv = DATOS / "crudos" / "chile_utf8.csv"
            csv.write_text(contenido.decode("latin-1"), encoding="utf-8")
            t = duckdb.read_csv(str(csv), all_varchar=True, normalize_names=True)
            t.filter(f"cod_pais_destino = '{BOLIVIA_CL}'").project(
                "periodo::int gestion, mes::int mes, item_sa, cod_aduana_tramitacion aduana,"
                "cod_tipo_operacion operacion, replace(fob_us_dusleg, ',', '.')::double fob,"
                "replace(peso_bruto_kg, ',', '.')::double kilos").write_parquet(str(DATOS / f"chile_{texto}.parquet"))
            csv.unlink()
            print(f"Chile {texto}: listo")


def comtrade(ruta, **p):
    for espera in (0, 3, 6, 12):
        time.sleep(espera)
        r = sesion.get(COMTRADE + ruta, params=p, timeout=60)
        if r.status_code != 429:
            r.raise_for_status()
            return r.json()
    sys.exit("Comtrade sigue limitando las consultas; probar en unos minutos")


def exportado_a_bolivia(codigo, anio):
    """Lo que cada país declara haber exportado a Bolivia (FOB)."""
    d = comtrade("/public/v1/preview/C/A/HS", partnerCode=BOLIVIA, cmdCode=codigo, flowCode="X", period=anio)["data"]
    # Solo el total por país: sin desglose de vía, régimen ni segundo socio.
    d = [x for x in d if x["motCode"] == 0 and x["partner2Code"] == 0 and x["customsCode"] == "C00"]
    if len(d) >= 500:
        print("aviso: Comtrade cortó la respuesta en 500 registros")
    nombres = {x["id"]: x["text"] for x in comtrade("/files/v1/app/reference/Reporters.json")["results"]}
    return pd.DataFrame([dict(codigo=x["reporterCode"], pais=nombres.get(x["reporterCode"], x["reporterCode"]),
                              fob_socio=x["primaryValue"]) for x in d], columns=["codigo", "pais", "fob_socio"])


def abrir():
    if not list(DATOS.glob("ine_*.parquet")):
        sys.exit("Primero: python importaciones.py bajar")
    c = duckdb.connect()
    c.execute(f"create view ine as select *, make_date(gestion, mes, 1) fecha from read_parquet('{DATOS}/ine_*.parquet')")
    if list(DATOS.glob("chile_*.parquet")):
        c.execute(f"create view chile as select * from read_parquet('{DATOS}/chile_*.parquet')")
    return c


def mostrar(titulo, d):
    print(f"\n== {titulo}\n{d.to_string(index=False) if len(d) else '(sin datos)'}")


def ultimo_anio_completo(c):
    return c.sql("select max(gestion) from (select gestion from ine group by 1 having count(distinct mes) = 12)").fetchall()[0][0]


def ficha(buscado):
    c = abrir()
    es_codigo = re.fullmatch(r"\d{4,10}", buscado)
    if es_codigo:
        c.execute("create table p as select * from ine where starts_with(nandina, $1)", [buscado])
    else:   # todas las palabras, en cualquier orden
        c.execute("""create table p as select * from ine where list_bool_and(list_transform(
            string_split(strip_accents(lower($1)), ' '), lambda x: contains(strip_accents(lower(desnan)), x)))""", [buscado])
    mostrar("Productos incluidos, miles de USD CIF (INE)", c.sql("""pivot (select nandina, left(desnan, 70) producto,
        gestion, fro / 1000 v from p) on gestion using round(sum(v)) order by nandina limit 20""").df())
    if not c.sql("select count(*) from p").fetchall()[0][0]:
        return
    mostrar("Por mes (INE). usd_kg es un cálculo", c.sql("""select strftime(fecha, '%Y-%m') mes, round(sum(fro) / 1000) miles_usd,
        round(sum(kilos)) kilos, round(sum(fro) / nullif(sum(kilos), 0), 1) usd_kg from p
        group by 1 order by 1 desc limit 18""").df())
    ultimo = "(select max(fecha) from ine)"
    for campo, titulo in (("despai", "País de origen"), ("desadu", "Aduana de ingreso")):
        mostrar(f"{titulo}, últimos 12 meses (INE)", c.sql(f"""select {campo}, round(sum(fro) / 1000) miles_usd,
            round(100 * sum(fro) / sum(sum(fro)) over ()) pct from p where fecha > {ultimo} - interval 12 month
            group by 1 order by 2 desc limit 8""").df())
    codigos = [r[0] for r in c.sql("select distinct left(nandina, 6) from p").fetchall()]
    if len(codigos) > 1 and not es_codigo or es_codigo and len(buscado) < 6:
        print("\nPara la brecha con otros países, consultar un código de 6 dígitos.")
        return
    if list(DATOS.glob("chile_*.parquet")):
        mostrar("Salidas de Chile a Bolivia, sin tránsito, miles de USD FOB (Aduana de Chile)", c.sql(f"""
            select format('{{}}-{{:02d}}', gestion, mes) mes, round(sum(fob) / 1000, 1) miles_usd, round(sum(kilos)) kilos
            from chile where starts_with(item_sa, '{codigos[0]}') group by 1 order by 1 desc limit 6""").df())
    anio = ultimo_anio_completo(c)
    socios = exportado_a_bolivia(codigos[0], anio)
    boliviano = c.sql(f"select sum(fob) from ine where gestion = {anio} and starts_with(nandina, '{codigos[0]}')").fetchall()[0][0] or 0
    mostrar(f"Lo que declaran los países haber enviado a Bolivia en {anio}, código {codigos[0]} (Comtrade)",
            socios.sort_values("fob_socio", ascending=False).drop(columns="codigo").head(10).round())
    if boliviano:
        print(f"Países: {socios.fob_socio.sum():,.0f} USD. Bolivia: {boliviano:,.0f} USD. "
              f"Diferencia: {socios.fob_socio.sum() / boliviano - 1:+.0%} (FOB, cálculo; no equivale a contrabando)")


def radar():
    c = abrir()
    mostrar("Lo que más sube: últimos 3 meses contra los mismos meses del año anterior, miles de USD CIF (INE)", c.sql(f"""
        with m as (select max(fecha) f from ine),
        t as (select nandina, any_value(left(desnan, 60)) producto,
                sum(fro) filter (where fecha > f - interval 3 month) ahora,
                sum(fro) filter (where fecha between f - interval 14 month and f - interval 12 month) antes,
                count(distinct fecha) filter (where fecha > f - interval 3 month) meses
              from ine, m group by nandina)
        select nandina, producto, round(antes / 1000) antes, round(ahora / 1000) ahora, round(ahora / antes, 1) veces
        from t where ahora >= {RADAR_MINIMO} and antes >= {RADAR_MINIMO} / 10 and meses = 3
        order by ahora / antes desc limit 25""").df())


def brecha(anio):
    c = abrir()
    s = exportado_a_bolivia("TOTAL", anio).set_index("codigo")["fob_socio"]
    b = c.sql(f"select despai, sum(fob) v from ine where gestion = {anio} group by 1").df().set_index("despai")["v"]
    mostrar(f"Millones de USD FOB en {anio}: el país declara enviar / Bolivia declara como origen", pd.DataFrame(
        [dict(pais=p, declara_enviar=round(s.get(k, float("nan")) / 1e6), bolivia_declara=round(b.get(p, 0) / 1e6),
              razon=round(s.get(k, float("nan")) / b[p], 2)) for p, k in PAISES.items()]))


def verificar():
    c = abrir()
    anio = ultimo_anio_completo(c)
    a = c.sql(f"select sum(fro) from ine where gestion = {anio} and starts_with(nandina, '851713')").fetchall()[0][0]
    d = comtrade("/public/v1/preview/C/A/HS", reporterCode=BOLIVIA, partnerCode=0, cmdCode="851713", flowCode="M", period=anio)["data"]
    b = max(x["cifvalue"] for x in d)
    assert abs(a / b - 1) < 0.02, f"INE {a:,.0f} y Comtrade {b:,.0f} difieren"
    print(f"OK: celulares {anio}, CIF. INE {a:,.0f} USD, Comtrade {b:,.0f} USD")


def prueba():
    """El libro del INE se lee igual aunque cambie la fila del encabezado o el nombre de la columna de kilos."""
    import openpyxl
    with tempfile.TemporaryDirectory() as t:
        w = openpyxl.Workbook()
        for f in ([["INSTITUTO NACIONAL DE ESTADÍSTICA"], [], ["GESTION", "MES", "DESADU", "DESMED", "DESPAI", "NANDINA", "DESNAN", "KILBRU", "FRO", "FOB"],
                   [2026, 10, "Tambo Quemado", "Carretera", "CHINA", "8517130000", "Celulares", 12.5, 1000, 900], ["Total", None, "", "", "", "", "", 12.5, 1000, 900]]):
            w.active.append(f)
        w.save(Path(t) / "a.xlsx")
        assert convertir_ine(Path(t) / "a.xlsx", Path(t) / "a.parquet") == 1
        d = pd.read_parquet(Path(t) / "a.parquet")
        assert d.loc[0, ["mes", "nandina", "kilos", "fro"]].tolist() == [10, "8517130000", 12.5, 1000], d
    print("prueba: bien")


if __name__ == "__main__":
    orden, *resto = sys.argv[1:] or [""]
    if orden == "bajar":
        hoy = dt.date.today().year
        bajar({int(a) for a in resto} or {hoy - 2, hoy - 1, hoy})
    elif orden == "ficha" and resto:
        ficha(" ".join(resto))
    elif orden == "brecha" and resto:
        brecha(int(resto[0]))
    elif orden in ("radar", "verificar", "prueba"):
        globals()[orden]()
    else:
        sys.exit(__doc__)
