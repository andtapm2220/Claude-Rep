"""Encuentra las tiendas en línea de un país y lee sus precios de meses pasados, sin visitarlas.

Usa Common Crawl, una copia pública y mensual de la web (respeta robots.txt).

  python descubrir.py buscar bo [COPIAS]    tiendas con dominio .bo en las últimas copias (5 por defecto);
                                            escribe tiendas_bo.csv
  python descubrir.py historia bo [PAGINAS] precio de hasta 20 productos por tienda en cada copia;
                                            escribe datos/archivo/bo/precios.parquet
  python descubrir.py lista ARCHIVO.csv [COPIAS]
                                            tiendas entre los dominios de la lista (columnas dominio, nombre,
                                            rubro, ciudad), aunque sean .com (3 copias por defecto); confirma
                                            si son bolivianas; escribe tiendas_com.csv y datos/archivo/com/

Sirve para cualquier dominio de país (pe, cl, py...). "buscar" no ve las tiendas que
usan .com (para esas está "lista") ni las que solo venden por redes sociales. Los sitios de EXCLUIDOS no se leen: rechazaron
nuestras consultas directas y leerlos por otra vía sería esquivar ese rechazo.
"""
import bisect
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
EXCLUIDOS = {"dismac.com.bo", "hipermaxi.com"}
MASIVO = 20          # un dominio .com con más bloques de índice que esto (unas 60 mil direcciones) es un sitio global
# Dominios que alojan tiendas de muchos dueños: el dominio solo no dice de quién es cada ficha
COMPARTIDOS = {"store.link", "railway.app", "tiendada.com", "ecwid.com", "framer.website", "take.app", "catalogst.com"}
# Direcciones que suelen ser la ficha de un producto
FICHA = re.compile(r"/products/[^/]+$|/(producto|product|tienda|shop|item|articulo|productos|p)/[^/]+|/p$"
                   r"|route=product/product|id_product=|/\d+-[^/]+\.html$", re.I)
PLATAFORMAS = {"shopify": "cdn.shopify.com|/cdn/shop/", "vtex": r"vtexassets|vteximg|vtex\.com",
               "woocommerce": "woocommerce", "magento": "Magento_|mage/cookies", "prestashop": "prestashop",
               "opencart": "route=product|catalog/view/", "odoo": "/web/assets/|oe_website_sale",
               "wix": "wixstatic", "tiendanube": "tiendanube|nuvemshop"}
# Señales de Bolivia en una página. Solo se anota sí o no: no se guarda el teléfono.
# Se pide un número completo o la ciudad junto a "Bolivia" para no contar los menús de países.
TELEFONO_BO = re.compile(r"(\+\s?591|wa\.me/591|phone=(%2B)?591)[\s().-]{0,3}[2-7](?:[\s.-]?\d){6,7}(?!\d)")
CIUDAD_BO = re.compile(r"(Santa Cruz de la Sierra|Cochabamba)|(La Paz|Santa Cruz|El Alto|Sucre|Tarija|Oruro|Potos[ií])"
                       r"\s*[,\-–]\s*Bolivia", re.I)
PRECIO_BS = re.compile(r">\s*(Bs\.?|BOB)(\s|&nbsp;)*\d|Price-currencySymbol[^>]*>\s*(Bs|BOB|&#66;&#115;)")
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


def parecen_tienda(todas):
    """(tiendas, muestra, páginas leídas) a partir de las fichas de producto de varias copias."""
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
    columnas = ["sitio", "url", "plataforma", "con_precio", "fichas", "copias", "ultima", "nombre", "precio", "moneda"]
    return d[columnas], muestra, leidas


def buscar(tld, n=5):
    todas = pd.concat([indice(c, tld).assign(copia=c) for c in copias(int(n))])
    d = parecen_tienda(todas)[0]
    d.to_csv(AQUI / f"tiendas_{tld}.csv", index=False)
    print(f"{todas['sitio'].nunique()} sitios con direcciones de producto; {len(d)} parecen tiendas, "
          f"{d['con_precio'].sum()} con precio legible")
    print(d.groupby("plataforma")["con_precio"].agg(["size", "sum"]).sort_values("size", ascending=False).to_string())


def al_reves(dominio):
    return ",".join(reversed(dominio.split("."))).encode()      # tienda.com.bo -> bo,com,tienda


def excluido(dominio):
    return any(dominio == x or dominio.endswith("." + x) for x in EXCLUIDOS)


def indice_lista(copia, dominios):
    """(fichas, páginas por dominio) de una lista de dominios en una copia. Son muchos, así que se baja
    cluster.idx una sola vez, se busca en memoria y cada bloque del índice se pide una sola vez."""
    carpeta = AQUI / "datos" / "archivo" / "com"
    destino, cuenta = carpeta / f"{copia}.parquet", carpeta / f"{copia}.paginas.csv"
    antes, ya = None, pd.DataFrame(columns=["dominio", "paginas", "masivo", "fallido"])
    if destino.exists() and cuenta.exists():      # solo se piden los dominios que faltan
        antes, ya = pd.read_parquet(destino), pd.read_csv(cuenta)
        dominios = [d for d in dominios if d not in set(ya["dominio"])]
        if not dominios:
            return antes, ya
    base = f"cc-index/collections/{copia}/indexes/"
    largo = int(requests.head(CC + base + "cluster.idx", headers={"User-Agent": AGENTE}, timeout=60).headers["Content-Length"])
    paso = 4_000_000

    def trozo(a):
        for espera in (30, 60):          # si Common Crawl frena, se espera más antes de rendirse
            try:
                return rango(base + "cluster.idx", a, min(a + paso, largo) - 1)
            except OSError:
                time.sleep(espera)
        return rango(base + "cluster.idx", a, min(a + paso, largo) - 1)
    with ThreadPoolExecutor(HILOS // 2) as h:
        entero = b"".join(h.map(trozo, range(0, largo, paso)))
    lineas = entero.split(b"\n")[:-1]
    claves = [x.split(b"\t", 1)[0] for x in lineas]
    bloques, masivos = collections.defaultdict(set), set()
    for d in dominios:
        a = max(bisect.bisect_right(claves, al_reves(d) + b")") - 1, 0)
        b = bisect.bisect_left(claves, al_reves(d) + b"-")        # cubre "dominio)" y "dominio,subdominio)"
        if b - a > (MASIVO * 5 if d.endswith(".bo") else MASIVO):
            masivos.add(d)
            continue
        for i in range(a, max(b, a + 1)):
            bloques[i].add(d)
    buscados = {al_reves(d): d for d in dominios}

    def bajar(i):
        _, archivo, desde, tam = lineas[i].split(b"\t")[:4]
        try:
            crudo = descomprimir(rango(base + archivo.decode(), int(desde), int(desde) + int(tam) - 1))
        except (OSError, zlib.error):
            return i, None
        halladas = []
        for x in crudo.split(b"\n"):
            partes = x.split(b")", 1)[0].split(b":")[0].split(b",")
            for n in range(2, len(partes) + 1):
                d = buscados.get(b",".join(partes[:n]))
                if d in bloques[i]:
                    halladas.append((d, x))
        return i, halladas
    filas, paginas, fallidos = [], collections.Counter(), set()
    with ThreadPoolExecutor(HILOS) as h:
        for i, halladas in h.map(bajar, list(bloques)):
            if halladas is None:
                fallidos |= bloques[i]
                continue
            for dominio, x in halladas:
                _, momento, datos = x.split(b" ", 2)
                j = json.loads(datos)
                paginas[dominio] += 1
                if j.get("status") == "200" and "html" in j.get("mime-detected", "") and FICHA.search(j["url"]):
                    filas.append((dominio, j["url"], momento.decode()[:8], j["filename"], int(j["offset"]), int(j["length"])))
    t = pd.DataFrame(filas, columns=["sitio", "url", "fecha", "archivo", "desde", "largo"]).drop_duplicates("url")
    c = pd.DataFrame([(d, paginas[d], d in masivos, d in fallidos) for d in dominios],
                     columns=["dominio", "paginas", "masivo", "fallido"])
    carpeta.mkdir(parents=True, exist_ok=True)
    c = c[~c["fallido"]]                                 # los fallidos se vuelven a pedir en la corrida siguiente
    if antes is not None:
        t, c = pd.concat([antes, t]).drop_duplicates("url"), pd.concat([ya, c])
    t.to_parquet(destino, index=False)
    c.to_csv(cuenta, index=False)
    print(f"{copia}: {len(bloques)} bloques, {len(t)} fichas, {len(masivos)} masivos, {len(fallidos)} sin respuesta", flush=True)
    return t, c


def es_boliviana(paginas):
    """"si", "no" (sin señal) u "otra moneda" (precios en otra moneda y ninguna señal de Bolivia)."""
    monedas = {str(p.get("moneda") or "").upper().strip(". ") for _, ps in paginas for p in ps if p.get("precio")}
    if monedas & {"BOB", "BS"}:
        return "si"
    if any(TELEFONO_BO.search(texto) or PRECIO_BS.search(texto) for texto, _ in paginas):
        return "si"
    if monedas - {"", "USD"}:
        return "otra moneda"
    return "si" if any(CIUDAD_BO.search(texto) for texto, _ in paginas) else "no"


def lista(archivo, n=3):
    o = pd.read_csv(archivo)
    o["dominio"] = o["dominio"].str.strip().str.lower().str.removeprefix("www.")
    o = o.drop_duplicates("dominio")
    dominios = [d for d in o["dominio"] if not excluido(d)]
    tablas, cuentas = zip(*[(t.assign(copia=c), p) for c in copias(int(n)) for t, p in [indice_lista(c, dominios)]])
    todas = pd.concat(tablas)
    todas = todas[todas["sitio"].isin(dominios)]
    c = pd.concat(cuentas).groupby("dominio")[["paginas", "masivo"]].max()
    d, muestra, leidas = parecen_tienda(todas)
    por_sitio = collections.defaultdict(list)
    for f, leida in zip(muestra, leidas):
        por_sitio[f["sitio"]].append(leida)
    d = d.assign(boliviana=["compartido" if s in COMPARTIDOS else es_boliviana(por_sitio[s]) for s in d["sitio"]])
    d = d.merge(o.rename(columns={"dominio": "sitio", "nombre": "comercio"})[["sitio", "comercio", "rubro", "ciudad"]], on="sitio")
    d.to_csv(AQUI / "tiendas_com.csv", index=False)
    b = d[d["boliviana"] == "si"]
    print(f"{len(dominios)} dominios consultados ({len(o) - len(dominios)} excluidos), {(c['paginas'] > 0).sum()} con páginas, "
          f"{int(c['masivo'].sum())} masivos sin leer, {todas['sitio'].nunique()} con direcciones de producto; "
          f"{len(d)} parecen tiendas, {len(b)} bolivianas, {b['con_precio'].sum()} de ellas con precio")
    print(d["boliviana"].value_counts().to_string())


def historia(tld, paginas=20):
    carpeta = AQUI / "datos" / "archivo" / tld
    t = pd.read_csv(AQUI / f"tiendas_{tld}.csv").query("con_precio")
    tiendas = set((t[t["boliviana"] == "si"] if "boliviana" in t else t)["sitio"])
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
    if orden == "lista" and resto:
        lista(*resto[:2])
    elif orden in ("buscar", "historia") and resto and re.fullmatch("[a-z]{2}|com", resto[0]):
        if resto[0] == "com" and orden == "buscar":
            sys.exit(__doc__)           # .com no es un país: se usa "lista"
        globals()[orden](*resto[:2])
    else:
        sys.exit(__doc__)
