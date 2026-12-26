"""Señales de demanda y expansión con datos públicos.

  python senales.py                  las tres fuentes
  python senales.py empleo           anuncios de Trabajito (incremental, hasta ~10 minutos)
  python senales.py zofri            directorio de empresas y boletines de ventas de ZOFRI
  python senales.py puertos          toneladas por puerto, de los PDF de ASP-B (usa pdfplumber)
  python senales.py prueba           prueba corta, sin red

Salidas en datos/senales/*.parquet. Reutiliza scraper.Sitio (pausa, se detiene ante bloqueos).

Lo que NO se baja:
  - Trabajópolis: sus términos prohíben usar robots o scrapers sin permiso escrito.
  - Google Trends: robots.txt prohíbe /trends/explore.
No se guardan correos, teléfonos ni nombres de contacto.
"""
import datetime as dt
import io
import json
import re
import sys
import time

import pandas as pd

from registros import proveedor
from scraper import AQUI, Bloqueado, Sitio

SALIDA = AQUI / "datos" / "senales"
MINUTOS = 10
MESES = "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split()
CONTACTO = re.compile(r"\S+@\S+|(?:\+?591[\s-]?)?\b[267]\d{2}[\s-]?\d{2}[\s-]?\d{2,3}\b")


def guardar(filas, nombre):
    SALIDA.mkdir(parents=True, exist_ok=True)
    d = pd.DataFrame(filas)
    d.to_parquet(SALIDA / f"{nombre}.parquet", index=False)
    return d


def publicar(s, ruta, **kw):
    """POST que hace la propia página pública, con las mismas reglas que Sitio.get."""
    url = s.base + ruta
    time.sleep(s.pausa)
    r = s.sesion.post(url, timeout=s.espera, **kw)
    if r.status_code in (401, 403, 405):
        raise Bloqueado(f"{r.status_code} en {ruta}")
    r.raise_for_status()
    return r.json()["content"]


# --- Empleo ---

def anuncio(texto):
    """Campos de una ficha con JSON-LD JobPosting; el rubro sale de la ruta de navegación."""
    aviso, rubro = None, None
    for bloque in re.findall(r"<script[^>]*ld\+json[^>]*>(.*?)</script>", texto, re.S):
        try:
            x = json.loads(bloque, strict=False)
        except ValueError:
            continue
        if x.get("@type") == "JobPosting":
            aviso = x
        elif x.get("@type") == "BreadcrumbList" and len(x["itemListElement"]) >= 5:
            rubro = x["itemListElement"][3]["name"]
    if not aviso:
        return None
    lugar = aviso.get("jobLocation") or {}
    lugar = ((lugar[0] if isinstance(lugar, list) else lugar).get("address")) or {}
    empresa = (aviso.get("hiringOrganization") or {}).get("name")
    return dict(empresa=None if empresa in (None, "", "confidential") else CONTACTO.sub("", empresa).strip(),
                cargo=CONTACTO.sub("", aviso.get("title") or "").strip(),
                ciudad=lugar.get("addressLocality"), departamento=lugar.get("addressRegion"), rubro=rubro,
                fecha=(aviso.get("datePosted") or "")[:10] or None,
                vigente_hasta=(aviso.get("validThrough") or "")[:10] or None,
                tipo=str(aviso.get("employmentType") or "") or None)


def empleo():
    s = Sitio("https://www.trabajito.com.bo")
    mapa = s.get("/sitemap.xml")
    mapa.raise_for_status()
    avisos = dict(re.findall(r"<loc>([^<]+/trabajo/[^<]+)</loc>\s*<lastmod>([^<]+)</lastmod>", mapa.text))
    archivo = SALIDA / "empleo.parquet"
    filas = {f["url"]: f for f in pd.read_parquet(archivo).to_dict("records")} if archivo.exists() else {}
    pendientes = sorted((u for u in avisos if filas.get(u, {}).get("modificado") != avisos[u]),
                        key=avisos.get, reverse=True)      # lo más nuevo primero
    fin, hoy, fallas = time.monotonic() + MINUTOS * 60, dt.date.today().isoformat(), 0
    try:
        for n, url in enumerate(pendientes, 1):
            if time.monotonic() > fin:
                break
            try:
                r = s.get(url)
                f = anuncio(r.text) if r.ok else None
            except Bloqueado:
                raise
            except Exception as e:
                print("  falló", url, type(e).__name__)
                f = None
            if f:
                filas[url] = dict(f, url=url, modificado=avisos[url], leido=hoy)
            else:
                fallas += 1
            if n % 50 == 0:
                guardar(list(filas.values()), "empleo")
    finally:
        for url, f in filas.items():
            f["en_sitemap"] = url in avisos
        d = guardar(list(filas.values()), "empleo")
    faltan = sum(filas.get(u, {}).get("modificado") != v for u, v in avisos.items())
    print(f"empleo: {len(d)} anuncios guardados de {len(avisos)} en el sitemap; faltan {faltan}; sin ficha {fallas}; "
          f"vigentes {(d['vigente_hasta'].fillna('') >= hoy).sum()}")


# --- ZOFRI ---

# Formas jurídicas chilenas y palabras de negocio; sin ninguna, el nombre se trata como de persona.
NEGOCIO = re.compile(r"\b(SPA|E\.?I\.?R\.?L|IMPORTADORA|EXPORTADORA|COMERCIAL|DISTRIBUIDORA|TRADING|MOTORS?|AUTOS?|"
                     r"AUTOPARTS|PARTS|TRUCKS|CENTER|CORPORATION|INTERNATIONAL|RENTAL|MOLINERA|ENGINE|GAS|CARNES|CIA|C[IÍ]A)\b", re.I)


def nombre_zofri(n):
    return n if NEGOCIO.search(n) else proveedor(n)


def zofri():
    s = Sitio("https://www.zofri.cl")
    empresas = publicar(s, "/api/businessDirectoryPEZAH")
    # Solo nombre, rubro y terreno: la respuesta trae también teléfono y correo, que se descartan.
    d = guardar([dict(empresa=nombre_zofri(e["Title"].strip()), rubro=", ".join(e.get("Rubro") or []) or None,
                      terreno=e.get("Terreno")) for e in empresas], "zofri_empresas")
    bol = publicar(s, "/api/statisticalBulletin", json={"language": "es"})
    b = guardar([dict(anio=int(x["Año"]), titulo=x["Titulo"].strip()) for x in bol], "zofri_boletines")
    (SALIDA / "zofri").mkdir(exist_ok=True)
    for x in bol:
        destino = SALIDA / "zofri" / (x["Año"] + "_" + re.sub(r"\W+", "_", x["Titulo"].strip()) + ".pdf")
        if not destino.exists():
            time.sleep(s.pausa)
            r = s.sesion.get(x["Archivo"], timeout=90)
            if r.content[:4] == b"%PDF":
                destino.write_bytes(r.content)
            else:
                print(f"zofri: {x['Titulo'].strip()} no bajó ({r.status_code})")
    print(f"zofri: {len(d)} empresas; {len(list((SALIDA / 'zofri').glob('*.pdf')))} de {len(b)} boletines en PDF")


# --- Puertos (ASP-B) ---

PDF_2026 = "/wp-content/uploads/2026/07/EstadisticaServiciosEnero-Junio.pdf"
PDF_2025 = "/wp-content/uploads/2026/01/INFORMACION-ESTADISTICA-ENERO-A-DICIEMBRE-2025-ASP-B.pdf"
PDF_2024 = "/wp-content/uploads/2025/11/Memoria-Institucional-ASPB-2024.pdf"


def toneladas(t):
    return float(t.replace(".", "").replace(",", "."))


def filas_mes(texto, n):
    """Líneas con 'mes v1 ... vn' (a veces tras texto de la columna vecina): (número de mes, [valores])."""
    for linea in texto.splitlines():
        m = re.search(r"\b(%s)\s+((?:[\d.]*\d,\d+\s*){%d})" % ("|".join(MESES), n), linea, re.I)
        if m:
            yield MESES.index(m[1].lower()) + 1, [toneladas(v) for v in m[2].split()]


def tabla_2026(pagina):
    """Tabla mes x puerto. Ilo puede venir vacío, así que cada número se ubica por su columna."""
    columnas = [("Arica", "importacion"), ("Arica", "exportacion"), ("Arica", "combustible"), ("Arica", "total"),
                ("Matarani", "total"), ("Ilo", "total"), ("Antofagasta", "total"), ("TODOS", "total")]
    titulos = ["Arica", "Exportaciones", "Diesel_Gasolina", "Total_Tn_Arica",
               "Matarani", "Ilo", "Antofagasta", "Total_Toneladas"]
    palabras = pagina.extract_words()
    altura = next(p["top"] for p in palabras if p["text"] == "Diesel_Gasolina")
    centro = {p["text"]: (p["x0"] + p["x1"]) / 2 for p in palabras if abs(p["top"] - altura) < 3}
    for mes in (p for p in palabras if p["text"] in MESES and p["top"] > altura):
        for p in palabras:
            if abs(p["top"] - mes["top"]) < 3 and re.fullmatch(r"[\d.]*\d,\d\d", p["text"]):
                i = min(range(8), key=lambda i: abs(centro[titulos[i]] - (p["x0"] + p["x1"]) / 2))
                yield MESES.index(mes["text"]) + 1, *columnas[i], toneladas(p["text"])


def puertos():
    import pdfplumber
    s = Sitio("https://aspb.gob.bo")
    filas = []

    def abrir(ruta):
        r = s.get(ruta)
        r.raise_for_status()
        return pdfplumber.open(io.BytesIO(r.content))

    def anotar(anio, mes, puerto, flujo, valor, ruta):
        filas.append(dict(anio=anio, mes=mes, puerto=puerto, flujo=flujo, toneladas=valor, fuente=s.base + ruta))

    with abrir(PDF_2026) as pdf:
        for mes, puerto, flujo, v in tabla_2026(pdf.pages[1]):
            anotar(2026, mes, puerto, flujo, v, PDF_2026)
    with abrir(PDF_2025) as pdf:
        for mes, valores in filas_mes(pdf.pages[1].extract_text(), 3):
            for flujo, v in zip(("importacion", "exportacion", "total"), valores):
                anotar(2025, mes, "TODOS", flujo, v, PDF_2025)
    with abrir(PDF_2024) as pdf:
        for pagina in pdf.pages[25:32]:
            texto = pagina.extract_text() or ""
            puerto = re.search(r"Movimiento de Carga (?:Puerto )?(Arica|Antofagasta|Matarani)", texto)
            if puerto:
                for mes, valores in filas_mes(texto, 2):
                    for anio, v in zip((2023, 2024), valores):
                        anotar(anio, mes, puerto[1], "total", v, PDF_2024)
    if not filas:
        raise RuntimeError("no se pudo leer ninguna tabla: ¿cambiaron los PDF?")
    d = guardar(filas, "puertos")
    print(f"puertos: {len(d)} filas, {d['anio'].min()}-01 a {d['anio'].max()}-"
          f"{d[d['anio'] == d['anio'].max()]['mes'].max():02d}")


def prueba():
    html = ('<script type="application/ld+json">{"@type":"JobPosting","title":"Vendedor 70012345",'
            '"datePosted":"2026-01-02T10:00:00","hiringOrganization":{"name":"confidential"},'
            '"jobLocation":{"address":{"addressLocality":"Oruro"}}}</script>')
    f = anuncio(html)
    assert f["cargo"] == "Vendedor" and f["empresa"] is None and f["ciudad"] == "Oruro" and f["fecha"] == "2026-01-02"
    assert list(filas_mes("enero 1.000,50 2,00\nTotal 9,00 9,00", 2)) == [(1, [1000.5, 2.0])]
    assert list(filas_mes("texto al lado Abril 3,00 4,00", 2)) == [(4, [3.0, 4.0])]
    if (SALIDA / "puertos.parquet").exists():      # las partes deben sumar el total publicado
        d = pd.read_parquet(SALIDA / "puertos.parquet").query("anio == 2026")
        t = d[d["flujo"] == "total"].pivot(index="mes", columns="puerto", values="toneladas").fillna(0)
        assert (t[["Arica", "Matarani", "Ilo", "Antofagasta"]].sum(axis=1) - t["TODOS"]).abs().max() < 1
    if (SALIDA / "empleo.parquet").exists():
        d = pd.read_parquet(SALIDA / "empleo.parquet")
        assert d["url"].is_unique and not d["cargo"].str.contains("@").any()
    assert nombre_zofri("Pak Autos") == "Pak Autos" and nombre_zofri("Mario Pérez") == "PERSONA NATURAL"
    print("prueba: bien")


if __name__ == "__main__":
    fuentes = dict(empleo=empleo, zofri=zofri, puertos=puertos, prueba=prueba)
    errores = 0
    for nombre in sys.argv[1:] or ["empleo", "zofri", "puertos"]:
        if nombre not in fuentes:
            sys.exit(f"Opciones: {', '.join(fuentes)}")
        try:
            fuentes[nombre]()
        except Exception as e:      # una fuente caída no frena a las demás
            errores += 1
            print(f"{nombre}: ERROR {type(e).__name__}: {e}"[:300])
    sys.exit(1 if errores else 0)
