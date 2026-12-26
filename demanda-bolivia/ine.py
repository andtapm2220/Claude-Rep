"""Todo lo que el INE de Bolivia publica para descargar: cuadros, boletines, encuestas y censos.

  python ine.py bajar [MB]          baja lo nuevo, de lo más chico a lo más grande (tope opcional por archivo)
  python ine.py buscar cemento      cuadros cuyo título o contenido tiene esas palabras
  python ine.py ver CODIGO [HOJA]   muestra un cuadro
  python ine.py prueba              prueba corta, sin internet

Los archivos están en nube.ine.gob.bo y nimbus.ine.gob.bo, cuyo robots.txt pide no usar programas.
El dueño del proyecto autorizó una excepción el 26-12-2026 solo para los archivos que el INE enlaza
en su web: se baja cada uno una vez, con pausa, y no se recorre nada más de esos servidores.
"""
import html
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import duckdb
import pandas as pd
import python_calamine
import requests

from scraper import AGENTE

DATOS = Path(__file__).parent / "datos" / "ine"
WEBS = ["https://www.ine.gob.bo/index.php/wp-json/wp/v2/pages", "https://cpv2024.ine.gob.bo/index.php/wp-json/wp/v2/pages"]
ENLACE = re.compile(r'<a\b[^>]*href="https?://((?:nube|nimbus)\.ine\.gob\.bo)/(?:index\.php/)?s/(\w+)[^"]*"[^>]*>(.*?)</a>', re.S)
PAUSA = 1.0
sesion = requests.Session()
sesion.headers["User-Agent"] = AGENTE


def limpio(t):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", t)).split())


def paginas_web(web, cuantas, numero):
    """Una tanda de páginas del INE. Su web falla a ratos, y siempre si se le pide orden."""
    for espera in (0, 5, 15):
        time.sleep(PAUSA + espera)
        r = sesion.get(web, params=dict(per_page=cuantas, page=numero, _fields="title,link,content"), timeout=90)
        if r.ok:
            return r
    return r


def enlaces():
    """Archivos enlazados en las páginas del INE: código, servidor, nombre y página."""
    filas = {}
    for web in WEBS:
        r = paginas_web(web, 20, 1)
        r.raise_for_status()
        total, leidas = int(r.headers["X-WP-Total"]), r.json()
        for n in range(2, -(-total // 20) + 1):
            r = paginas_web(web, 20, n)
            if r.ok:
                leidas += r.json()
                continue
            for k in range((n - 1) * 20 + 1, min(n * 20, total) + 1):      # una página rota tumba su tanda: de una en una
                r = paginas_web(web, 1, k)
                if r.ok:
                    leidas += r.json()
                else:
                    print(f"aviso: la página {k} de {web.split('/')[2]} da error {r.status_code}; se salta", flush=True)
        for p in leidas:
            for servidor, codigo, texto in ENLACE.findall(p["content"]["rendered"]):
                f = filas.setdefault(codigo, dict(codigo=codigo, servidor=servidor, nombre="", pagina=limpio(p["title"]["rendered"]), url_pagina=p["link"]))
                f["nombre"] = max(f["nombre"], limpio(texto), key=len)
    if not filas:
        sys.exit("El INE no muestra enlaces; revisar si cambió la web")
    return pd.DataFrame(filas.values())


def bajar_uno(f, tope_mb):
    """Devuelve (código, archivo, bytes, nota)."""
    try:
        with sesion.get(f"https://{f['servidor']}/index.php/s/{f['codigo']}/download", stream=True, timeout=120) as r:
            if not r.ok:
                return f["codigo"], "", 0, f"HTTP {r.status_code}"
            m = re.search(r"""filename\*?=(?:UTF-8'')?"?([^";]+)""", r.headers.get("Content-Disposition", ""))
            if not m:
                return f["codigo"], "", 0, "no es un archivo"
            nombre = requests.utils.unquote(m[1])
            if int(r.headers.get("Content-Length", 0)) > tope_mb * 1e6:
                return f["codigo"], "", 0, "grande"
            ext = (Path(nombre).suffix or ".bin").lower()
            destino = DATOS / "crudos" / (f["codigo"] + ext)
            tmp = destino.with_suffix(".tmp")
            with open(tmp, "wb") as s:
                for parte in r.iter_content(1 << 20):
                    s.write(parte)
            tmp.replace(destino)
            return f["codigo"], nombre, destino.stat().st_size, ""
    except (requests.RequestException, OSError) as e:
        return f["codigo"], "", 0, type(e).__name__


def convertir(codigo):
    """Cada celda con valor de un Excel pasa a una fila: hoja, fila, columna, valor."""
    origen = next((p for p in (DATOS / "crudos").glob(codigo + ".*") if p.suffix in (".xlsx", ".xls", ".xlsm", ".ods")), None)
    destino = DATOS / "celdas" / f"{codigo}.parquet"
    if not origen or destino.exists() or origen.stat().st_size > 30e6:     # los grandes son microdatos, no cuadros
        return
    try:
        libro = python_calamine.CalamineWorkbook.from_path(str(origen))
        filas = [(codigo, h, i, j, str(v)) for h in libro.sheet_names
                 for i, fila in enumerate(libro.get_sheet_by_name(h).to_python()) for j, v in enumerate(fila) if v != ""]
    except Exception as e:      # un Excel dañado no frena al resto
        print(f"aviso: {codigo} no se pudo leer ({type(e).__name__})", flush=True)
        return
    if filas:
        pd.DataFrame(filas, columns=["codigo", "hoja", "fila", "columna", "valor"]).to_parquet(destino, index=False)


def bajar(tope_mb=100_000):
    for c in ("crudos", "celdas"):
        (DATOS / c).mkdir(parents=True, exist_ok=True)
    catalogo = enlaces()
    catalogo.to_parquet(DATOS / "catalogo.parquet", index=False)
    registro = DATOS / "bajados.csv"
    hechos = pd.read_csv(registro) if registro.exists() else pd.DataFrame(columns=["codigo", "archivo", "bytes", "nota"])
    listos = set(hechos.loc[hechos["nota"].isna() | hechos["nota"].isin(["HTTP 404", "no es un archivo"]), "codigo"])
    print(f"{len(catalogo)} archivos enlazados, {len(catalogo) - catalogo['codigo'].isin(listos).sum()} por bajar", flush=True)

    def servidor(grupo):        # uno por vez en cada servidor; primero una vuelta con los chicos
        pendientes = [f for f in grupo.to_dict("records") if f["codigo"] not in listos]
        for tope in sorted({min(30, tope_mb), tope_mb}):
            grandes = []
            for f in pendientes:
                res = bajar_uno(f, tope)
                if res[3] == "grande" and tope < tope_mb:
                    grandes.append(f)
                else:
                    with open(registro, "a", encoding="utf-8") as s:
                        pd.DataFrame([res], columns=["codigo", "archivo", "bytes", "nota"]).to_csv(s, header=s.tell() == 0, index=False)
                    convertir(f["codigo"])
                time.sleep(PAUSA)
            pendientes = grandes
    with ThreadPoolExecutor(2) as h:
        list(h.map(servidor, [g for _, g in catalogo.groupby("servidor")]))
    d = pd.read_csv(registro).drop_duplicates("codigo", keep="last")
    print(f"{d['nota'].isna().sum()} archivos, {d['bytes'].sum() / 1e9:.2f} GB; fallas: {d['nota'].value_counts().to_dict()}")


def buscar(*palabras):
    """Busca en el nombre, la página, los encabezados (12 filas) y los rótulos (3 columnas) de cada hoja."""
    c = duckdb.connect()
    donde = " and ".join(["contains(todo, strip_accents(lower(?)))"] * len(palabras))
    d = c.execute(f"""with h as (
          select codigo, hoja, string_agg(valor, ' ' order by fila, columna) filter (where fila < 8) titulo, string_agg(valor, ' ') texto
          from read_parquet('{DATOS}/celdas/*.parquet')
          where (fila < 12 or columna < 3) and not regexp_matches(valor, '^[-0-9., ]+$') group by all),
        t as (select h.*, k.nombre, strip_accents(lower(concat_ws(' ', k.nombre, k.pagina, h.texto))) todo
          from h join read_parquet('{DATOS}/catalogo.parquet') k using (codigo))
        select codigo, hoja, nombre, left(titulo, 110) titulo from t where {donde} order by nombre, hoja limit 40""", list(palabras)).df()
    print(d.to_string(index=False) if len(d) else "Sin resultados")
    return d


def ver(codigo, hoja=None):
    d = duckdb.sql(f"select * from read_parquet('{DATOS}/celdas/{codigo}.parquet')").df()
    d = d[d["hoja"] == (hoja or d["hoja"].iloc[0])]
    print(d.pivot(index="fila", columns="columna", values="valor").fillna("").head(80).to_string(header=False, index=False, max_colwidth=40))


def prueba():
    global DATOS
    from tempfile import TemporaryDirectory
    m = ENLACE.findall('<a class="x" href="https://nube.ine.gob.bo/index.php/s/AbC123/download"><b>Cuadro&nbsp;1</b></a>')
    assert m[0][:2] == ("nube.ine.gob.bo", "AbC123") and limpio(m[0][2]) == "Cuadro 1"
    with TemporaryDirectory() as t:
        DATOS = Path(t)
        (DATOS / "celdas").mkdir()
        pd.DataFrame([dict(codigo="AbC123", nombre="Producción de cemento", pagina="Industria")]).to_parquet(DATOS / "catalogo.parquet")
        pd.DataFrame([dict(codigo="AbC123", hoja="H", fila=0, columna=0, valor="Potosí"), dict(codigo="AbC123", hoja="H", fila=1, columna=1, valor="12.5")]
                     ).to_parquet(DATOS / "celdas" / "AbC123.parquet")
        assert len(buscar("produccion", "potosi")) == 1 and len(buscar("cobre")) == 0
    print("prueba: bien")


if __name__ == "__main__":
    orden, *resto = sys.argv[1:] or [""]
    if orden == "bajar":
        bajar(*(float(x) for x in resto[:1]))
    elif orden == "buscar" and resto:
        buscar(*resto)
    elif orden == "prueba":
        prueba()
    elif orden == "ver" and resto:
        ver(*resto[:2])
    else:
        sys.exit(__doc__)
