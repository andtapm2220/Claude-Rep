"""Encuentra las tiendas en línea de un país y lee sus precios de meses pasados, sin visitarlas.

Usa Common Crawl, una copia pública y mensual de la web (respeta robots.txt).

  python descubrir.py buscar bo [COPIAS]    tiendas con dominio .bo en las últimas copias (5 por defecto);
                                            escribe tiendas_bo.csv
  python descubrir.py historia bo [PAGINAS] precio de hasta 20 productos por tienda en cada copia;
                                            escribe datos/archivo/bo/precios.parquet

Sirve para cualquier dominio de país (pe, cl, py...). No ve las tiendas que usan .com
ni las que solo venden por redes sociales. Los sitios de EXCLUIDOS no se leen: rechazaron
nuestras consultas directas y leerlos por otra vía sería esquivar ese rechazo.
"""
import collections
import datetime as dt
import json
import re
import sys
import threading
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit

import pandas as pd
import requests

from scraper import AGENTE, productos_html

AQUI = Path(__file__).parent
CC = "https://data.commoncrawl.org/"
HILOS = 8
EXCLUIDOS = {"dismac.com.bo"}
# Direcciones que suelen ser la ficha de un producto
FICHA = re.compile(r"/products/[^/]+$|/(producto|product|tienda|shop|item|articulo|productos|p)/[^/]+|/p$"
                   r"|route=product/product|id_product=|/\d+-[^/]+\.html$", re.I)
PLATAFORMAS = {"shopify": "cdn.shopify.com|/cdn/shop/", "vtex": r"vtexassets|vteximg|vtex\.com",
               "woocommerce": "woocommerce", "magento": "Magento_|mage/cookies", "prestashop": "prestashop",
               "opencart": "route=product|catalog/view/", "odoo": "/web/assets/|oe_website_sale",
               "wix": "wixstatic", "tiendanube": "tiendanube|nuvemshop"}
local = threading.local()


def rango(archivo, desde, hasta):
    if not hasattr(local, "s"):
        local.s = requests.Session()
        local.s.headers["User-Agent"] = AGENTE
    for espera in (0, 2, 5, 15):
        time.sleep(espera)
        try:
            r = local.s.get(CC + archivo, headers={"Range": f"bytes={desde}-{hasta}"}, timeout=60)
        except requests.RequestException:
            continue
        if r.status_code == 206:
            return r.content
        if r.status_code not in (403, 429, 500, 502, 503, 504):   # Common Crawl limita con 403 y 503
            break
    raise OSError(f"Common Crawl no entregó {archivo}")


def descomprimir(crudo):
    partes = []
    while crudo:
        d = zlib.decompressobj(31)
        partes.append(d.decompress(crudo))
        crudo = d.unused_data
    return b"".join(partes)


def indice(copia, tld):
    """Fichas de producto de un país en una copia. El índice está ordenado por dominio al revés
    (bo,com,tienda), así que basta una búsqueda binaria y bajar solo el tramo del país."""
    destino = AQUI / "datos" / "archivo" / tld / f"{copia}.parquet"
    if destino.exists():
        return pd.read_parquet(destino)
    base = f"cc-index/collections/{copia}/indexes/"
    largo = int(requests.head(CC + base + "cluster.idx", headers={"User-Agent": AGENTE}, timeout=60).headers["Content-Length"])

    def ubicar(clave):
        a, b = 0, largo
        while b - a > 20000:
            m = (a + b) // 2
            if rango(base + "cluster.idx", m, m + 8000).split(b"\n", 2)[1] < clave:
                a = m
            else:
                b = m
        return a, b
    prefijo = tld.encode() + b","
    desde, hasta = ubicar(prefijo)[0], ubicar(tld.encode() + b"-")[1]
    lineas = [x.split(b"\t") for x in rango(base + "cluster.idx", desde, hasta + 8000).split(b"\n")[1:-1]]
    n = [i for i, x in enumerate(lineas) if x[0].startswith(prefijo)]
    if not n:
        sys.exit(f"{copia} no tiene sitios .{tld}")
    filas = []
    for archivo in dict.fromkeys(x[1] for x in lineas[max(n[0] - 1, 0):n[-1] + 1]):
        tramo = [x for x in lineas[max(n[0] - 1, 0):n[-1] + 1] if x[1] == archivo]
        crudo = rango(base + archivo.decode(), int(tramo[0][2]), int(tramo[-1][2]) + int(tramo[-1][3]) - 1)
        for x in descomprimir(crudo).split(b"\n"):
            if x.startswith(prefijo):
                _, momento, datos = x.split(b" ", 2)
                d = json.loads(datos)
                if d.get("status") == "200" and "html" in d.get("mime-detected", "") and FICHA.search(d["url"]):
                    filas.append((re.sub(r"^www\.|:\d+$", "", urlsplit(d["url"]).netloc.lower()), d["url"],
                                  momento.decode()[:8], d["filename"], int(d["offset"]), int(d["length"])))
    t = pd.DataFrame(filas, columns=["sitio", "url", "fecha", "archivo", "desde", "largo"])
    t = t[~t["sitio"].isin(EXCLUIDOS)].drop_duplicates("url")
    destino.parent.mkdir(parents=True, exist_ok=True)
    t.to_parquet(destino, index=False)
    return t


def leer(f):
    """(html, productos) de una página archivada."""
    try:
        cuerpo = descomprimir(rango(f["archivo"], f["desde"], f["desde"] + f["largo"] - 1)).split(b"\r\n\r\n", 2)[2]
    except (OSError, IndexError, zlib.error):
        return "", []
    try:
        texto = cuerpo.decode("utf-8")
    except UnicodeDecodeError:
        texto = cuerpo.decode("latin-1")
    return texto, list(productos_html(texto, f["url"]))


def copias(n):
    """Últimas n copias. Se llaman por año y semana: se pregunta cuáles existen, de la más nueva a la más vieja.
    (La lista oficial está en index.commoncrawl.org, un servidor que falla a menudo.)"""
    halladas, lunes = [], dt.date.today()
    for _ in range(10 * n):
        nombre = "CC-MAIN-{0}-{1:02d}".format(*lunes.isocalendar()[:2])
        r = requests.head(f"{CC}cc-index/collections/{nombre}/indexes/cluster.idx", headers={"User-Agent": AGENTE}, timeout=30)
        if r.ok:
            halladas.append(nombre)
            if len(halladas) == n:
                break
        lunes -= dt.timedelta(days=7)
    if not halladas:
        sys.exit("Common Crawl no responde; probar en unos minutos")
    return halladas


def buscar(tld, n=5):
    todas = pd.concat([indice(c, tld).assign(copia=c) for c in copias(int(n))])
    # Tres fichas distintas por sitio, las más recientes
    muestra = (todas.sort_values("fecha", ascending=False).drop_duplicates("url").groupby("sitio").head(3)).to_dict("records")
    with ThreadPoolExecutor(HILOS) as h:
        leidas = list(h.map(leer, muestra))
    resumen = todas.groupby("sitio").agg(fichas=("url", "nunique"), copias=("copia", "nunique"), ultima=("fecha", "max"))
    sitios = collections.defaultdict(lambda: dict(plataforma="", nombre="", precio=None, moneda=""))
    for f, (texto, productos) in zip(muestra, leidas):
        s = sitios[f["sitio"]]
        s["url"] = "{0.scheme}://{0.netloc}".format(urlsplit(f["url"]))
        s["plataforma"] = s["plataforma"] or next((p for p, r in PLATAFORMAS.items() if re.search(r, texto)), "")
        for p in productos:
            if p.get("precio") and not s["precio"]:
                s.update(nombre=p["nombre"], precio=p["precio"], moneda=p.get("moneda") or "")
    d = pd.DataFrame.from_dict(sitios, orient="index").join(resumen).rename_axis("sitio").reset_index()
    d["con_precio"] = d["precio"].notna()
    d = d[d["con_precio"] | d["plataforma"].isin(["shopify", "vtex", "woocommerce", "magento", "prestashop", "opencart", "tiendanube"])]
    d = d.sort_values(["con_precio", "fichas"], ascending=False)
    d[["sitio", "url", "plataforma", "con_precio", "fichas", "copias", "ultima", "nombre", "precio", "moneda"]].to_csv(
        AQUI / f"tiendas_{tld}.csv", index=False)
    print(f"{todas['sitio'].nunique()} sitios con direcciones de producto; {len(d)} parecen tiendas, "
          f"{d['con_precio'].sum()} con precio legible")
    print(d.groupby("plataforma")["con_precio"].agg(["size", "sum"]).sort_values("size", ascending=False).to_string())


def historia(tld, paginas=20):
    carpeta = AQUI / "datos" / "archivo" / tld
    tiendas = set(pd.read_csv(AQUI / f"tiendas_{tld}.csv").query("con_precio")["sitio"])
    todas = pd.concat([pd.read_parquet(f) for f in sorted(carpeta.glob("CC-MAIN-*.parquet"))])
    todas = todas[todas["sitio"].isin(tiendas)]
    # Primero las fichas que aparecen en más copias: son las que dan historia
    veces = todas.groupby(["sitio", "url"]).size().rename("n").reset_index().sort_values(["n", "url"], ascending=[False, True])
    elegidas = todas.merge(veces.groupby("sitio").head(int(paginas)), on=["sitio", "url"])
    destino = carpeta / "precios.parquet"
    d = pd.read_parquet(destino) if destino.exists() else pd.DataFrame(columns=["archivo", "desde"])
    hechas = set(zip(d["archivo"], d["desde"]))
    faltan = [f for f in elegidas.to_dict("records") if (f["archivo"], f["desde"]) not in hechas]
    print(f"{len(faltan)} páginas por leer", flush=True)
    with ThreadPoolExecutor(HILOS) as h:
        for i in range(0, len(faltan), 1000):       # se guarda cada mil: si se corta, sigue desde ahí
            bloque = faltan[i:i + 1000]
            filas = [dict(sitio=f["sitio"], url=f["url"], fecha=f["fecha"], archivo=f["archivo"], desde=f["desde"],
                          nombre=p.get("nombre"), marca=p.get("marca"), precio=p.get("precio"), moneda=p.get("moneda"),
                          disponible=p.get("disponible"))
                     for f, (texto, ps) in zip(bloque, h.map(leer, bloque)) if texto for p in (ps[:1] or [{}])]
            nuevas = pd.DataFrame(filas).astype({"nombre": "string", "marca": "string", "moneda": "string",
                                                 "precio": "float64", "disponible": "boolean"})
            d = pd.concat([x for x in (d, nuevas) if len(x)])
            d.to_parquet(destino.with_suffix(".tmp"), index=False)
            destino.with_suffix(".tmp").replace(destino)
    v = d.dropna(subset=["precio"])
    print(f"En total {len(v)} precios de {v['url'].nunique()} productos "
          f"y {v['sitio'].nunique()} tiendas, del {v['fecha'].min()} al {v['fecha'].max()}")


if __name__ == "__main__":
    orden, *resto = sys.argv[1:] or [""]
    if orden not in ("buscar", "historia") or not resto or not re.fullmatch("[a-z]{2}", resto[0]):
        sys.exit(__doc__)
    globals()[orden](*resto[:2])
