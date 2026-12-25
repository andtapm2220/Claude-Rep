"""Scraper general de tiendas en línea, para cualquier país.

Reconoce la plataforma (Shopify, VTEX, WooCommerce, Magento) y usa su API pública.
Si no reconoce ninguna, recorre el sitemap y lee los datos JSON-LD de cada producto.

  python scraper.py                      todas las tiendas de tiendas.csv
  python scraper.py farmacorp dismac     solo esas
  python scraper.py https://una-tienda   una tienda cualquiera, sin agregarla al CSV
  python scraper.py clasificar lista.txt [PAIS MONEDA]
                                         revisa cientos de sitios (uno por línea), anota la plataforma
                                         de cada uno en datos/clasificacion.csv y suma a tiendas.csv
                                         los que tienen API reconocida

Guarda en datos/TIENDA/ solo lo que cambió (precio, stock, altas y bajas) y anota
cada corrida en datos/corridas.csv. Respeta robots.txt, hace pausas y, si el sitio
responde 401, 403 o 405, se detiene: no evade bloqueos.
"""
import csv
import datetime as dt
import gzip
import html
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlencode, urljoin, urlsplit

import duckdb
import pandas as pd
import requests
from protego import Protego

AQUI = Path(__file__).parent
AGENTE = "Mozilla/5.0 (compatible; catalogo-precios/1.0)"
PAUSA = 1.0            # segundos entre solicitudes a un mismo sitio
MAX_FICHAS = 500       # tope de páginas en la receta genérica (una solicitud por producto)
MINIMO_BAJAS = 0.7     # con menos de esta parte del catálogo anterior no se anotan bajas
COLUMNAS = ["id", "sku", "ean", "nombre", "marca", "categoria", "url",
            "precio", "precio_lista", "moneda", "disponible", "stock"]
VIGILADAS = ["precio", "precio_lista", "disponible", "stock"]


class Bloqueado(Exception):
    """El sitio no permite la consulta (robots.txt, 401, 403 o 405)."""


class Sitio:
    def __init__(self, url, moneda="", pausa=PAUSA):
        p = urlsplit(url)
        self.base, self.moneda, self.pausa = f"{p.scheme}://{p.netloc}", moneda, pausa
        self.sesion = requests.Session()
        self.sesion.headers["User-Agent"] = AGENTE
        self.ultima, self.solicitudes, self.completo = 0.0, 0, True
        r = self._pedir(self.base + "/robots.txt")
        if r.status_code >= 500:
            raise Bloqueado(f"robots.txt respondió {r.status_code}")
        self.robots = Protego.parse(r.text if r.ok else "")
        self.pausa = max(pausa, float(self.robots.crawl_delay(AGENTE) or 0))

    def _pedir(self, url):
        for intento in range(4):
            time.sleep(max(0, self.ultima + self.pausa - time.monotonic()))
            try:
                r = self.sesion.get(url, timeout=40)
            except requests.RequestException:
                if intento == 3:
                    raise
                r = None
            self.ultima = time.monotonic()
            self.solicitudes += 1
            if r is not None and r.status_code != 429 and r.status_code < 500:
                return r
            if intento < 3:
                espera = r.headers.get("Retry-After", "") if r is not None else ""
                time.sleep(min(int(espera), 60) if espera.isdigit() else self.pausa * 2 ** (intento + 1))
        return r

    def get(self, ruta, **params):
        url = urljoin(self.base, ruta) + ("?" + urlencode(params) if params else "")
        if not self.robots.can_fetch(url, AGENTE):
            raise Bloqueado(f"robots.txt no permite {urlsplit(url).path}")
        r = self._pedir(url)
        if r.status_code in (401, 403, 405):
            raise Bloqueado(f"{r.status_code} en {urlsplit(url).path}")
        return r

    def json(self, ruta, **params):
        """(datos, cabeceras), o (None, cabeceras) si la respuesta no es JSON válido."""
        r = self.get(ruta, **params)
        try:
            return (r.json() if r.ok else None), r.headers
        except ValueError:
            return None, r.headers


def numero(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


# --- Recetas: cada una entrega filas con las claves de COLUMNAS ---

def shopify(s):
    pagina = 1
    while True:
        d, _ = s.json("/products.json", limit=250, page=pagina)
        if d is None:           # Shopify corta en la página 100 (25 mil productos)
            s.completo = False
            return
        for p in d["products"]:
            for v in p["variants"]:
                extra = "" if v["title"] == "Default Title" else " " + v["title"]
                yield dict(id=v["id"], sku=v.get("sku"), nombre=p["title"] + extra, marca=p.get("vendor"),
                           categoria=p.get("product_type"), url=f"{s.base}/products/{p['handle']}",
                           precio=numero(v["price"]), precio_lista=numero(v.get("compare_at_price")),
                           disponible=v.get("available"))
        if len(d["products"]) < 250:
            return
        pagina += 1


def vtex(s):
    ruta, paso, tope = "/api/catalog_system/pub/products/search", 50, 2500
    arbol, _ = s.json("/api/catalog_system/pub/category/tree/4")
    if arbol is None:
        raise ValueError("VTEX sin árbol de categorías")
    vistos = set()
    pendientes = [(c, f"/{c['id']}/") for c in arbol]
    while pendientes:
        cat, camino = pendientes.pop()
        desde = total = 0
        while desde <= total and desde < tope:
            d, cab = s.json(ruta, fq=f"C:{camino}", O="OrderByNameASC", _from=desde, _to=desde + paso - 1)
            if d is None:
                s.completo = False
                break
            total = int((cab.get("resources") or "0/0").split("/")[-1])
            if desde == 0 and total > tope:
                if cat.get("children"):     # demasiado grande: se baja a las subcategorías
                    pendientes += [(h, f"{camino}{h['id']}/") for h in cat["children"]]
                    break
                s.completo = False          # sin subcategorías: solo se ven los primeros 2.500
            for p in d:
                for it in p["items"]:
                    if it["itemId"] in vistos or not it.get("sellers"):
                        continue
                    vistos.add(it["itemId"])
                    o = it["sellers"][0]["commertialOffer"]
                    yield dict(id=it["itemId"], sku=p.get("productReference"), ean=it.get("ean"),
                               nombre=it.get("nameComplete") or p["productName"], marca=p.get("brand"),
                               categoria=(p.get("categories") or [""])[0], url=p.get("link"),
                               precio=numero(o.get("Price")) or None, precio_lista=numero(o.get("ListPrice")) or None,
                               disponible=(o.get("AvailableQuantity") or 0) > 0, stock=numero(o.get("AvailableQuantity")))
            desde += paso
            if not d:
                break


def woocommerce(s):
    pagina = paginas = 1
    while pagina <= paginas:
        d, cab = s.json("/wp-json/wc/store/v1/products", per_page=100, page=pagina, orderby="id", order="asc")
        if d is None:
            s.completo = False
            return
        paginas = int(cab.get("X-WP-TotalPages") or 1)
        for p in d:
            pr = p["prices"]
            div = 10 ** int(pr.get("currency_minor_unit") or 0)
            precio, lista = numero(pr.get("price")), numero(pr.get("regular_price"))
            yield dict(id=p["id"], sku=p.get("sku"), nombre=html.unescape(p["name"]),
                       marca=", ".join(b["name"] for b in p.get("brands") or []),
                       categoria=html.unescape(", ".join(c["name"] for c in p.get("categories") or [])),
                       url=p.get("permalink"), precio=precio and precio / div, precio_lista=lista and lista / div,
                       moneda=pr.get("currency_code"), disponible=p.get("is_in_stock"),
                       stock=numero(p.get("low_stock_remaining")))
        pagina += 1


MAGENTO = """{products(filter:{price:{from:"0"}},pageSize:100,currentPage:%d){page_info{total_pages}
items{sku name url_key stock_status categories{name} price_range{minimum_price{
regular_price{value currency} final_price{value}}}}}}"""


def magento(s):
    pagina = paginas = 1
    while pagina <= paginas:
        d, _ = s.json("/graphql", query=re.sub(r"\s+", " ", MAGENTO % pagina))
        d = ((d or {}).get("data") or {}).get("products")
        if d is None:
            s.completo = False
            return
        paginas = d["page_info"]["total_pages"]
        for p in d["items"]:
            m = p["price_range"]["minimum_price"]
            yield dict(id=p["sku"], sku=p["sku"], nombre=p["name"],
                       categoria=", ".join(c["name"] for c in p.get("categories") or []),
                       url=f"{s.base}/{p['url_key']}.html", precio=m["final_price"]["value"],
                       precio_lista=m["regular_price"]["value"], moneda=m["regular_price"]["currency"],
                       disponible=p["stock_status"] == "IN_STOCK")
        pagina += 1


def productos_jsonld(texto):
    """Objetos schema.org/Product incrustados en una página."""
    for bloque in re.findall(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', texto, re.S | re.I):
        try:
            pila = [json.loads(bloque.strip(), strict=False)]
        except ValueError:
            continue
        while pila:
            x = pila.pop()
            if isinstance(x, list):
                pila += x
            elif isinstance(x, dict):
                tipo = x.get("@type")
                if "Product" in (tipo if isinstance(tipo, list) else [tipo]):
                    yield x
                else:
                    pila += [v for v in x.values() if isinstance(v, (list, dict))]


def generico(s):
    pendientes = list(s.robots.sitemaps) or [s.base + "/sitemap.xml"]
    vistos, fichas = set(), []
    while pendientes and len(vistos) < 50:
        mapa = pendientes.pop(0)
        if mapa in vistos or urlsplit(mapa).netloc != urlsplit(s.base).netloc:
            continue
        vistos.add(mapa)
        r = s.get(mapa)
        if not r.ok:
            continue
        cuerpo = gzip.decompress(r.content) if r.content[:2] == b"\x1f\x8b" else r.content
        texto = cuerpo.decode("utf-8", "replace")
        locs = [html.unescape(u.strip()) for u in re.findall(r"<loc>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</loc>", texto, re.S)]
        if "<sitemapindex" in texto:
            pendientes += [u for u in locs if re.search("produ", u, re.I)] or locs
        else:
            fichas += [u for u in locs if urlsplit(u).netloc == urlsplit(s.base).netloc]
    fichas = list(dict.fromkeys(fichas))
    fichas = [u for u in fichas if re.search(r"/(p|dp|item|produ\w*)[/-]|/p$", u, re.I)] or fichas
    s.completo = len(fichas) <= MAX_FICHAS and not pendientes
    for u in fichas[:MAX_FICHAS]:
        r = s.get(u)
        for p in productos_jsonld(r.text) if r.ok else ():
            o = p.get("offers") or {}
            o = (o[0] if o else {}) if isinstance(o, list) else o
            marca = p.get("brand")
            yield dict(id=str(p.get("sku") or p.get("productID") or u), sku=p.get("sku"),
                       ean=p.get("gtin13") or p.get("gtin"), nombre=html.unescape(str(p.get("name") or "")),
                       marca=marca.get("name") if isinstance(marca, dict) else marca,
                       categoria=p.get("category") if isinstance(p.get("category"), str) else None, url=u,
                       precio=numero(o.get("price") or o.get("lowPrice")), moneda=o.get("priceCurrency"),
                       disponible="InStock" in str(o["availability"]) if o.get("availability") else None)


RECETAS = {
    "shopify": (shopify, "/products.json", dict(limit=1), lambda d: "products" in d),
    "vtex": (vtex, "/api/catalog_system/pub/category/tree/1", {},
             lambda d: isinstance(d, list) and d and "children" in d[0]),
    "woocommerce": (woocommerce, "/wp-json/wc/store/v1/products", dict(per_page=1),
                    lambda d: isinstance(d, list) and d and "prices" in d[0]),
    "magento": (magento, "/graphql", dict(query="{storeConfig{base_currency_code}}"),
                lambda d: "storeConfig" in (d.get("data") or {})),
}


def detectar(s):
    """Prueba cada API. Devuelve (plataforma, receta, motivos de las que no están permitidas)."""
    motivos = []
    for nombre, (receta, ruta, params, prueba) in RECETAS.items():
        try:
            d, _ = s.json(ruta, **params)
            if d and prueba(d):
                return nombre, receta, motivos
        except Bloqueado as e:
            motivos.append(f"{nombre}: {e}")
    return "generico", generico, motivos


# --- Guardado: solo cambios ---

def ultimo_estado(carpeta):
    if not list(carpeta.glob("*.parquet")):
        return pd.DataFrame(columns=COLUMNAS + ["evento"])
    return duckdb.execute("""select * from read_parquet($1, union_by_name=true)
        qualify row_number() over (partition by id order by momento desc) = 1""",
                          [str(carpeta / "*.parquet")]).df()


def guardar(carpeta, filas, completo, momento):
    """Compara con lo último guardado y escribe solo altas, cambios y bajas. Devuelve los conteos."""
    hoy = pd.DataFrame(filas, columns=COLUMNAS)
    hoy["id"] = hoy["id"].astype(str)
    hoy = hoy.drop_duplicates("id", keep="last")
    antes = ultimo_estado(carpeta).set_index("id")
    activos = set(antes.index[antes["evento"] != "baja"])

    def evento(f):
        if f["id"] not in antes.index:
            return "alta"
        a = antes.loc[f["id"]]
        if a["evento"] == "baja":
            return "reaparece"
        igual = all((pd.isna(a[c]) and pd.isna(f[c])) or a[c] == f[c] for c in VIGILADAS)
        return None if igual else "cambio"

    hoy["evento"] = [evento(f) for f in hoy.to_dict("records")]
    partes = [hoy[hoy["evento"].notna()]]
    if completo and len(hoy) >= MINIMO_BAJAS * len(activos):
        bajas = antes.loc[sorted(activos - set(hoy["id"]))].reset_index()[COLUMNAS]
        partes.append(bajas.assign(evento="baja", disponible=False))
    cambios = pd.concat([p for p in partes if len(p)] or [hoy.head(0)])
    if len(cambios):
        tipos = {c: "string" for c in COLUMNAS + ["evento"]}
        tipos.update(precio="float64", precio_lista="float64", stock="float64", disponible="boolean")
        cambios = cambios.astype(tipos).assign(momento=momento)
        carpeta.mkdir(parents=True, exist_ok=True)
        destino = carpeta / f"{momento:%Y%m%dT%H%M%S}.parquet"
        cambios.to_parquet(destino.with_suffix(".tmp"), index=False)
        destino.with_suffix(".tmp").replace(destino)   # nunca queda un archivo a medias
    return cambios["evento"].value_counts().to_dict()


def correr(tienda, datos=AQUI / "datos", pausa=PAUSA):
    inicio = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    r = dict(momento=f"{inicio:%Y-%m-%d %H:%M:%S}", tienda=tienda["tienda"], pais=tienda["pais"], plataforma="",
             productos=0, alta=0, cambio=0, baja=0, reaparece=0, con_stock=0, completo=False,
             solicitudes=0, segundos=0, nota="")
    s, filas, notas = None, [], []
    try:
        s = Sitio(tienda["url"], tienda["moneda"], pausa)
        r["plataforma"], receta, notas = detectar(s)
        for f in receta(s):
            filas.append({"moneda": s.moneda, **{k: v for k, v in f.items() if v not in ("", None)}})
        r["completo"] = s.completo and bool(filas)
    except Exception as e:   # una tienda caída no frena a las demás; se guarda lo que alcanzó a bajar
        notas.append(f"{type(e).__name__}: {e}")
    if filas:
        r.update(guardar(datos / tienda["tienda"], filas, r["completo"], inicio))
    r.update(productos=len({str(f["id"]) for f in filas}), con_stock=sum(f.get("stock") is not None for f in filas),
             solicitudes=s.solicitudes if s else 0, nota="; ".join(notas)[:300],
             segundos=round((dt.datetime.now(dt.timezone.utc).replace(tzinfo=None) - inicio).total_seconds()))
    return r


def nombre_de(url):
    return re.sub(r"^www\.", "", urlsplit(url).netloc).replace(":", "_")


def clasificar(lista, pais="", moneda="", archivo=AQUI / "tiendas.csv", datos=AQUI / "datos", pausa=PAUSA):
    """Detecta la plataforma de cada sitio. Solo hace unas 5 solicitudes por sitio."""
    with open(archivo, encoding="utf-8") as f:
        conocidas = {nombre_de(t["url"]) for t in csv.DictReader(f)}
    urls = {}
    for linea in Path(lista).read_text(encoding="utf-8").splitlines():
        u = linea.split("#")[0].strip()
        if u:
            u = u if u.startswith("http") else "https://" + u
            urls.setdefault(nombre_de(u), f"{urlsplit(u).scheme}://{urlsplit(u).netloc}")

    def uno(item):
        nombre, url = item
        fila = dict(sitio=nombre, url=url, plataforma="", sitemap=False, nota="")
        try:
            s = Sitio(url, pausa=pausa)
            fila["plataforma"], _, notas = detectar(s)
            fila.update(sitemap=bool(list(s.robots.sitemaps)), nota="; ".join(notas)[:200])
        except Exception as e:
            fila.update(plataforma="error", nota=f"{type(e).__name__}: {e}"[:200])
        return fila

    with ThreadPoolExecutor(20) as hilos:
        d = pd.DataFrame(hilos.map(uno, urls.items()))
    datos.mkdir(exist_ok=True)
    d.to_csv(datos / "clasificacion.csv", index=False)
    nuevas = d[d["plataforma"].isin(RECETAS) & ~d["sitio"].isin(conocidas)]
    with open(archivo, "a", encoding="utf-8", newline="") as f:
        csv.writer(f, lineterminator="\n").writerows([n, pais, moneda, u] for n, u in zip(nuevas["sitio"], nuevas["url"]))
    print(d["plataforma"].value_counts().to_string())
    print(f"{len(nuevas)} tiendas nuevas en {archivo.name}. Detalle en {datos.name}/clasificacion.csv")
    return d


def main(args):
    if args[:1] == ["clasificar"] and len(args) > 1:
        clasificar(*args[1:4])
        return
    with open(AQUI / "tiendas.csv", encoding="utf-8") as f:
        tiendas = {t["tienda"]: t for t in csv.DictReader(f)}
    elegidas = []
    for a in args or tiendas:
        if a.startswith("http"):
            elegidas.append(dict(tienda=nombre_de(a), pais="", moneda="", url=a))
        elif a in tiendas:
            elegidas.append(tiendas[a])
        else:
            sys.exit(f"No conozco la tienda '{a}'. Opciones: {', '.join(tiendas)}")
    datos = AQUI / "datos"
    datos.mkdir(exist_ok=True)
    with ThreadPoolExecutor(8) as hilos:     # en paralelo entre tiendas, nunca dentro de una misma
        corridas = pd.DataFrame(hilos.map(correr, elegidas))
    bitacora = datos / "corridas.csv"
    corridas.to_csv(bitacora, mode="a", header=not bitacora.exists(), index=False)
    print(corridas.drop(columns=["momento", "pais"]).to_string(index=False))
    if not corridas["productos"].any():
        sys.exit("Ninguna tienda entregó productos")


if __name__ == "__main__":
    main(sys.argv[1:])
