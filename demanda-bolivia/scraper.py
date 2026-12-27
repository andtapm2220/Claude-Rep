"""Scraper general de tiendas en línea, para cualquier país.

Reconoce la plataforma (Shopify, VTEX, WooCommerce, Magento) y usa su API pública. Odoo y las
tiendas a medida de LISTADOS se leen por sus listados.
Si no reconoce ninguna, saca las fichas del sitemap (o siguiendo enlaces) y lee cada
producto de JSON-LD, metadatos, microdatos o el precio visible.

  python scraper.py                      las tiendas a las que ya les toca, según la columna cada_horas de tiendas.csv
  python scraper.py todas                todas, les toque o no
  python scraper.py farmacorp dismac     solo esas
  python scraper.py https://una-tienda   una tienda cualquiera, sin agregarla al CSV
  python scraper.py clasificar lista.txt [PAIS MONEDA]
                                         revisa cientos de sitios (uno por línea), anota la plataforma
                                         de cada uno en datos/clasificacion.csv y suma a tiendas.csv
                                         los que respondieron

Guarda en datos/TIENDA/ solo lo que cambió (precio, stock, altas y bajas) y anota
cada corrida en datos/corridas.csv. Hace pausas y, si el sitio
responde 401, 403 o 405, o pide una verificación antibots, se detiene: no evade bloqueos.
"""
import csv
import datetime as dt
import gzip
import html
import json
import re
import socket
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import quote, unquote, urlencode, urljoin, urlsplit

import duckdb
import pandas as pd
import requests
from protego import Protego

AQUI = Path(__file__).parent
AGENTE = "Mozilla/5.0 (compatible; catalogo-precios/1.0)"
PAUSA = 1.0            # segundos entre solicitudes a un mismo sitio
MAX_FICHAS = 500       # tope de páginas en la receta genérica (una solicitud por producto)
MAX_MINUTOS = 10       # tope de tiempo de la receta genérica por tienda; conserva lo ya leído
CADA_HORAS = 24        # frecuencia inicial; si cada_horas está vacía en tiendas.csv, se ajusta sola entre los límites
LIMITES_HORAS = (6, 72)
TIENDAS_A_LA_VEZ = 32  # en paralelo entre tiendas; dentro de cada una, una solicitud por vez
MAX_LISTADOS = 60      # tope de páginas de categorías cuando no hay sitemap
MINIMO_BAJAS = 0.7     # con menos de esta parte del catálogo anterior no se anotan bajas
COLUMNAS = ["id", "sku", "ean", "nombre", "marca", "categoria", "url",
            "precio", "precio_lista", "moneda", "disponible", "stock"]
ANTIBOTS = re.compile(r"perfdrive\.com|captcha|/cdn-cgi/challenge", re.I)   # redirigir ahí es un rechazo
VIGILADAS = ["precio", "precio_lista", "moneda", "disponible", "stock"]
NO_EXISTE = (404, 410)    # la página ya no está; cualquier otro error es una lectura a medias y no permite anotar bajas


class Bloqueado(Exception):
    """El sitio no permite la consulta (401, 403, 405 o verificación antibots)."""


class Sitio:
    def __init__(self, url, moneda="", pausa=PAUSA, intentos=4, espera=40):
        p = urlsplit(url)
        self.base, self.moneda, self.pausa = f"{p.scheme}://{p.netloc}", moneda, pausa
        self.intentos, self.espera = intentos, espera
        self.sesion = requests.Session()
        self.sesion.headers["User-Agent"] = AGENTE
        self.ultima, self.solicitudes, self.completo = 0.0, 0, True
        self.idas = set()       # fichas que respondieron que ya no existen
        r = self._pedir(self.base + "/robots.txt")
        # Por decisión del dueño (26-12-2026) robots.txt no limita qué se lee: solo da los sitemaps y la pausa.
        self.robots = Protego.parse(r.text if r.ok else "")
        self.pausa = max(pausa, float(self.robots.crawl_delay(AGENTE) or 0))

    def _pedir(self, url):
        for intento in range(self.intentos):
            time.sleep(max(0, self.ultima + self.pausa - time.monotonic()))
            self.solicitudes += 1
            try:
                r = self.sesion.get(url, timeout=self.espera)
                destino = r.url
            except requests.RequestException as e:
                destino = e.request.url if e.request is not None else ""
                if intento == self.intentos - 1 and not ANTIBOTS.search(destino):
                    raise
                r = None
            if ANTIBOTS.search(destino) and not ANTIBOTS.search(url):
                raise Bloqueado("el sitio pide una verificación antibots")
            self.ultima = time.monotonic()
            if r is not None and r.status_code != 429 and r.status_code < 500:
                return r
            if intento < self.intentos - 1:
                espera = r.headers.get("Retry-After", "") if r is not None else ""
                time.sleep(min(int(espera), 60) if espera.isdigit() else self.pausa * 2 ** (intento + 1))
        return r

    def get(self, ruta, **params):
        url = urljoin(self.base, ruta) + ("?" + urlencode(params) if params else "")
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
    s.moneda = (s.json("/cart.js")[0] or {}).get("currency") or s.moneda      # la lista de productos no dice la moneda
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
    orden = dict(O="OrderByNameASC")      # con orden fijo la paginación es estable
    pendientes = [(c, f"/{c['id']}/") for c in arbol]
    while pendientes:
        cat, camino = pendientes.pop()
        desde = total = 0
        while desde <= total and desde < tope:
            d, cab = s.json(ruta, fq=f"C:{camino}", **orden, _from=desde, _to=desde + paso - 1)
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


def stock_woo(p):
    """Unidades disponibles: el aviso de "quedan N" o el tope del carrito, que es el stock si la tienda lo controla."""
    if p.get("low_stock_remaining") is not None:
        return numero(p["low_stock_remaining"])
    tope = (p.get("add_to_cart") or {}).get("maximum")
    if not p.get("is_in_stock") or p.get("sold_individually") or p.get("type") != "simple" or not tope or tope >= 9999:
        return None          # 9999 es "sin control de inventario"
    return numero(tope)


def woocommerce(s):
    pagina = paginas = 1
    tam = 100
    while pagina <= paginas:
        d, cab = s.json("/wp-json/wc/store/v1/products", per_page=tam, page=pagina, orderby="id", order="asc")
        if d is None and tam == 100 and pagina == 1:     # servidores chicos devuelven vacío con páginas grandes
            tam = 20
            continue
        if d is None:
            s.completo = False
            return
        paginas = int(cab.get("X-WP-TotalPages") or pagina + (len(d) == tam))     # sin la cabecera se sigue hasta una página a medio llenar
        for p in d:
            pr = p["prices"]
            div = 10 ** int(pr.get("currency_minor_unit") or 0)
            precio, lista = numero(pr.get("price")), numero(pr.get("regular_price"))
            yield dict(id=p["id"], sku=p.get("sku"), nombre=html.unescape(p["name"]),
                       marca=", ".join(b["name"] for b in p.get("brands") or []),
                       categoria=html.unescape(", ".join(c["name"] for c in p.get("categories") or [])),
                       url=p.get("permalink"), precio=precio and precio / div, precio_lista=lista and lista / div,
                       moneda=pr.get("currency_code"), disponible=p.get("is_in_stock"),
                       stock=stock_woo(p))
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


def digicorp(s):
    """Catálogo público del mayorista. El precio y el stock piden cuenta de cliente: quedan vacíos."""
    ruta, fijos = "/api_neweb/api/Producto/publico", dict(conStock="false", conDescuento="false", porRelevancia="false")

    def lista(**filtro):
        desde = 0
        while True:
            d, _ = s.json(ruta, limit=1000, offset=desde, **fijos, **filtro)
            if d is None:
                s.completo = False
                return
            yield from d
            if len(d) < 1000:
                return
            desde += 1000

    arbol, _ = s.json("/api_neweb/api/Categoria")
    categoria = {p["codigoProd"]: c["nombre"] for c in (arbol or {}).get("data", []) for p in lista(categoria=c["codigo"])}
    for p in lista():
        cod = p["codigoProd"].strip()
        yield dict(id=cod, sku=cod, nombre=re.sub(r"[\s*]+", " ", p["nombre"]).strip(' "'), marca=p.get("marca"),
                   categoria=categoria.get(p["codigoProd"]), url="https://digicorp.com.bo/producto/" + quote(cod, safe=""))


def odoo(s):
    """Listado /shop de Odoo: unos 20 productos por solicitud, en vez de una ficha por vez."""
    pagina, vistos = 1, set()
    while True:
        r = s.get(f"/shop/page/{pagina}")
        nuevos = repetidos = 0
        for t in re.split(r'(?=<(?:form|div)\b[^>]*\b(?:oe_product_cart|tp-product-item)[\s"])', r.text if r.ok else "")[1:]:
            enlace = re.search(r'href="(?:/[a-z]{2}(?:_[A-Z]{2})?)?(/shop/(?!cart|category)[^"?#]*?-?(\d+))["?#]', t)
            nombre = (re.search(r'(?:o_wsale_products_item_title|itemprop="name").*?>\s*([^<>\s][^<]*)<', t, re.S)
                      or re.search(r'<form[^>]*aria-label="([^"]+)"', t))
            repetidos += bool(enlace and enlace[2] in vistos)
            if not enlace or not nombre or enlace[2] in vistos:
                continue
            vistos.add(enlace[2])
            nuevos += 1
            precio, lista = (re.search(k + r'.{0,60}?oe_currency_value">\s*([\d.,]+)', t, re.S) for k in ("price_reduce", "base_price"))
            campo = {k: re.search(k + r'[^<]*</span>\s*<span[^>]*>\s*([^<]*?)\s*<', t) for k in ("Marca", "SKU", "Stock")}
            campo = {k: html.unescape(m[1]) if m else None for k, m in campo.items()}
            yield dict(id=enlace[2], sku=campo["SKU"], nombre=html.unescape(nombre[1]).strip(), marca=campo["Marca"],
                       url=s.base + enlace[1], precio=precio and importe(precio[1]) or None, precio_lista=lista and importe(lista[1]) or None,
                       disponible=None if campo["Stock"] is None else not re.search("agotado|sin stock", campo["Stock"], re.I))
        if not nuevos:          # Odoo repite la última página cuando se pide una de más
            s.completo = r.ok and repetidos > 0     # una página sin productos puede ser un aviso de mantenimiento
            return
        pagina += 1


# Tiendas hechas a medida: por dónde empezar, qué enlaces seguir y cómo es la tarjeta de cada producto en el listado.
LISTADOS = {
    "securitysystemsbolivia.com": ("/", r'href="(/categoria/[^"]+)"',
        r'href="(?P<url>/producto/[^"]+)"(?:(?!<article).)*?tarjeta__marca">(?P<marca>[^<]*)<(?:(?!<article).)*?'
        r'&quot;sku&quot;:&quot;(?P<id>.*?)&quot;.*?&quot;nombre&quot;:&quot;(?P<nombre>.*?)&quot;,&quot;precio&quot;:(?P<precio>[\d.]+)'
        r'(?:(?!<article).)*?&quot;maximo&quot;:(?P<tope>\d+)'),
    "infosistel.com": ("/product.php", r'href="(product\.php\?categ=[^"]+)"',
        r'href="(?P<url>infoProd\.php\?CodigoProd=(?P<id>[^"]+))"[^>]*>\s*<h3 class="titulos">(?P<nombre>[^<]+)</h3>\s*</a>\s*<h4>Bs\s*(?P<precio>[\d.,]+)'),
    "compucenter.store": ("/", r'href="(/category/[^"]+)"',
        r'<a href="(?P<url>/product/(?P<id>[^"]+))"(?:(?!</article).)*?<img[^>]*alt="(?P<nombre>[^"]+)"(?:(?!</article).)*?>Bs</span><span>(?P<precio>[\d.,]+)<'),
    "sisegusa.com.bo": ("/", r'href="(/Catalogo/Productos/Categoria/[^"]+)"',
        r'href="(?P<url>/Catalogo/DetalleProducto/(?P<id>[^"]+?)/)"\s*>\s*<img(?:(?!DetalleProducto).)*?product_price">(?P<precio>[^<]*)<'
        r'(?:(?!product_item).)*?product_name.*?product_name[^>]*>\s*<div>(?P<nombre>[^<]+)<'),
    "cardozobolivia.com": ("/productos.html", r'href="(productos_[^"]+\.html)"',
        r'C[^\s<]{1,9}DIGO:\s*(?P<id>[^<]+?)\s*<(?:(?!DIGO:).)*?MARCA:\s*(?P<marca>[^<]+?)\s*</p>\s*<p>\s*(?P<nombre>[^<]+?)\s*<(?:(?!DIGO:).)*?Bs\.?\s*(?P<precio>[\d.,]+)'),
}


def listado(s):
    inicio, seguir, tarjeta = LISTADOS[nombre_de(s.base)]
    pendientes, vistas = [s.base + inicio], set()
    while pendientes:
        u = pendientes.pop()
        vistas.add(u)
        r = s.get(u)
        if not r.ok:
            s.completo = False
            continue
        if not re.search(seguir, r.text) and not re.search(tarjeta, r.text, re.S):       # ni menú ni productos: no es el catálogo
            s.completo = False
        for h in re.findall(seguir, r.text):
            v = urljoin(u, html.unescape(h))
            if v not in vistas and v not in pendientes:
                pendientes.append(v)
        for m in re.finditer(tarjeta, r.text, re.S):
            f = {k: html.unescape(html.unescape(v)).strip() for k, v in m.groupdict().items()}
            tope = numero(f.pop("tope", None))
            yield {**f, "sku": unquote(f["id"]), "id": unquote(f["id"]), "url": urljoin(u, f.get("url") or u), "precio": importe(f["precio"]) or None,
                   "stock": tope if tope and tope < 100 else None}      # el tope del carrito es el stock, salvo el 100 parejo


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


def importe(x):
    """Número de un precio escrito a mano: 'Bs 1.234,50', '1,234.50', '89'."""
    t = re.sub(r"(?<![\d.,])\d{1,3}(?:[\s'’]\d{3})+(?!\d)", lambda m: re.sub(r"\D", "", m[0]), str(x if x is not None else ""))      # 1 250
    m = re.search(r"\d[\d.,]*", t)
    if not m:
        return None
    t = m[0].rstrip(".,")
    if re.search(r"[.,]\d{1,2}$", t):
        entero, decimales = re.split(r"[.,](?=\d{1,2}$)", t)
        t = re.sub(r"[.,]", "", entero) + "." + decimales
    elif re.fullmatch(r"\d{1,3}([.,]\d{3})+", t):
        t = re.sub(r"[.,]", "", t)
    return numero(t.replace(",", "."))


def importe_norma(x, moneda):
    """La norma es punto decimal, pero en Bs un texto como '2.900' son miles: no hay precios con tres decimales."""
    miles = isinstance(x, str) and moneda != "USD" and re.fullmatch(r"\s*\d{1,3}(\.\d{3})+\s*", x)
    return importe(x) if miles else numero(x) or importe(x)


def productos_html(texto, url):
    """Producto de una ficha, por orden de confianza: JSON-LD, metadatos, microdatos y precio visible."""
    hallados = False
    for p in productos_jsonld(texto):
        o = p.get("offers") or {}
        o = (o[0] if o else {}) if isinstance(o, list) else o
        o = o if isinstance(o, dict) else {}
        ps = o.get("priceSpecification") or {}
        ps = (ps[0] if ps else {}) if isinstance(ps, list) else ps
        ps = ps if isinstance(ps, dict) else {}
        precio = o.get("price") or o.get("lowPrice") or ps.get("price")
        precio = importe_norma(precio, o.get("priceCurrency") or ps.get("priceCurrency"))
        marca = p.get("brand")
        if precio:
            hallados = True
            yield dict(id=str(p.get("sku") or p.get("productID") or url), sku=str(p.get("sku") or "") or None,
                       ean=p.get("gtin13") or p.get("gtin"), nombre=html.unescape(str(p.get("name") or "")),
                       marca=str(marca.get("name") or "") if isinstance(marca, dict) else marca if isinstance(marca, str) else None,
                       categoria=p.get("category") if isinstance(p.get("category"), str) else None, url=url,
                       precio=precio, moneda=o.get("priceCurrency") or ps.get("priceCurrency"),
                       disponible="InStock" in str(o["availability"]) if o.get("availability") else None)
    if hallados:
        return
    meta = {}
    for etiqueta in re.findall(r"<(?:meta|span|link|div|p)\b[^>]*(?:property|name|itemprop)=[^>]*>", texto, re.I):
        a = {k.lower(): v for k, _, v in re.findall(r"""([\w:-]+)\s*=\s*(["'])(.*?)\2""", etiqueta, re.S)}
        clave = (a.get("property") or a.get("itemprop") or a.get("name") or "").lower()
        valor = a.get("content") or a.get("href")
        if clave and valor:
            meta.setdefault(clave, html.unescape(valor))
    moneda = meta.get("product:price:currency") or meta.get("og:price:currency") or meta.get("pricecurrency")
    precio = next((v for k in ("product:price:amount", "og:price:amount", "price") if (v := importe_norma(meta.get(k), moneda))), None)
    if not precio:      # microdatos con el valor como texto, y Odoo
        m = (re.search(r'itemprop="price"[^>]*>\s*([\d.,]+)', texto)
             or re.search(r'class="[^"]*\boe_price\b.{0,300}?oe_currency_value">\s*([\d.,]+)', texto, re.S))
        moneda = moneda or next(iter(re.findall(r'itemprop="priceCurrency"[^>]*>\s*([A-Z]{3})', texto)), None)
        precio = m and importe_norma(m[1], moneda) or None
    if not precio:      # WooCommerce sin metadatos: primer precio dentro del resumen del producto
        resumen = re.search(r'class="[^"]*\bsummary\b[^"]*".{0,6000}', texto, re.S)
        bloque = re.search(r'class="[^"]*\bprice\b[^"]*"(?:(?!</p>).)*Price-amount.*?</p>', resumen[0], re.S) if resumen else None
        if bloque:
            vigente = re.search(r"<ins\b.*?</ins>", bloque[0], re.S)   # en oferta, el vigente va en <ins>
            precio = importe(re.sub(r"<[^>]+>|&#?\w+;", " ", (vigente or bloque)[0].split(">", 1)[1]))
    if precio:
        titulo = re.search(r"<h1[^>]*>(.*?)</h1>", texto, re.S | re.I)
        nombre = html.unescape(re.sub(r"<[^>]+>|\s+", " ", titulo[1])).strip() if titulo else ""
        dispo = meta.get("product:availability") or meta.get("og:availability") or meta.get("availability")
        yield dict(id=url, nombre=nombre or meta.get("og:title"), url=url, precio=precio, moneda=moneda,
                   marca=meta.get("product:brand") or meta.get("og:brand"),
                   disponible=bool(re.search(r"in\s?_?stock", dispo, re.I)) if dispo else None)


ES_FICHA = re.compile(r"/(p|dp|item|articulo|produ\w*|tienda|shop)[/-][^/]+|/p$|/\d+-[^/]+\.html$|route=product/product|id_product=", re.I)


def fichas_por_sitemap(s):
    pendientes = list(s.robots.sitemaps) or [s.base + r for r in ("/sitemap.xml", "/sitemap_index.xml", "/wp-sitemap.xml")]
    vistos, fichas, bien = set(), [], True
    while pendientes and len(vistos) < 50:
        mapa = re.sub(r"^https?://" + re.escape(urlsplit(s.base).netloc), s.base, pendientes.pop(0))   # http o https, como la tienda
        if mapa in vistos or urlsplit(mapa).netloc != urlsplit(s.base).netloc:
            continue
        vistos.add(mapa)
        try:
            r = s.get(mapa)
        except Bloqueado as e:
            if list(s.robots.sitemaps) or "antibots" in str(e):
                raise
            continue        # la ruta era una suposición nuestra; se deja y se sigue por la portada
        if not r.ok:
            bien &= r.status_code in NO_EXISTE
            continue
        cuerpo = gzip.decompress(r.content) if r.content[:2] == b"\x1f\x8b" else r.content
        texto = cuerpo.decode("utf-8", "replace")
        locs = [html.unescape(u.strip()) for u in re.findall(r"<loc>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</loc>", texto, re.S)]
        if "<sitemapindex" in texto:
            pendientes += [u for u in locs if re.search("produ", u, re.I)] or locs
        else:
            fichas += [s.base + u.split(urlsplit(s.base).netloc, 1)[1] for u in locs if urlsplit(u).netloc == urlsplit(s.base).netloc]
    fichas = list(dict.fromkeys(fichas))
    return [u for u in fichas if ES_FICHA.search(u)] or fichas, bien and not pendientes


def fichas_por_enlaces(s, limite):
    """Sin sitemap: sigue los enlaces desde la portada, hasta MAX_LISTADOS páginas que no son fichas."""
    fichas, vistos, pendientes, bien = {}, set(), [s.base + "/"], True
    while pendientes and len(vistos) < MAX_LISTADOS and time.monotonic() < limite:
        u = pendientes.pop(0)
        vistos.add(u)
        r = s.get(u)
        bien &= r.ok or r.status_code in NO_EXISTE
        for h in re.findall(r"""<a\b[^>]*href=["']([^"'#]+)""", r.text if r.ok else "", re.I):
            v = urljoin(u, html.unescape(h))
            if urlsplit(v).netloc != urlsplit(s.base).netloc or re.search(r"\.(jpe?g|png|webp|pdf|zip)$|cart|login|account", v, re.I):
                continue
            if ES_FICHA.search(v):
                fichas[v] = 1
            elif v not in vistos and v not in pendientes:
                pendientes.append(v)
    return list(fichas), bien and not pendientes


def tanda(fichas, dia):
    """Las MAX_FICHAS que tocan ese día: un catálogo grande se recorre por partes, sin repetir siempre las primeras."""
    if len(fichas) <= MAX_FICHAS:
        return fichas
    i = dia * MAX_FICHAS % len(fichas)
    return (fichas[i:] + fichas[:i])[:MAX_FICHAS]


def generico(s):
    limite = time.monotonic() + MAX_MINUTOS * 60
    fichas, todas = fichas_por_sitemap(s)
    if not fichas:
        fichas, todas = fichas_por_enlaces(s, limite - MAX_MINUTOS * 30)      # la mitad del tiempo para buscar
    s.completo = len(fichas) <= MAX_FICHAS and todas
    for u in tanda(fichas, dt.date.today().toordinal()):
        if time.monotonic() > limite:
            s.completo = False
            return
        r = s.get(u)
        if r.status_code in NO_EXISTE:
            s.idas.add(u)
        elif not r.ok:
            s.completo = False
        yield from productos_html(r.text, u) if r.ok else ()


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
    if "apidigicorp" in s.base:
        return "digicorp", digicorp, motivos
    if nombre_de(s.base) in LISTADOS:
        return "listado", listado, motivos
    for nombre, (receta, ruta, params, prueba) in RECETAS.items():
        try:
            d, _ = s.json(ruta, **params)
            if d and prueba(d):
                return nombre, receta, motivos
        except Bloqueado as e:
            if "antibots" in str(e):        # rechaza a todo programa: no se prueba nada más
                raise
            motivos.append(f"{nombre}: {e}")
    try:
        if re.search(r"\b(?:oe_product_cart|tp-product-item)\b", s.get("/shop").text):
            return "odoo", odoo, motivos
    except (Bloqueado, requests.RequestException) as e:
        if "antibots" in str(e):
            raise
    return "generico", generico, motivos


# --- Guardado: solo cambios ---

def ultimo_estado(carpeta):
    if not list(carpeta.glob("*.parquet")):
        return pd.DataFrame(columns=COLUMNAS + ["evento"])
    with duckdb.connect() as con:       # una conexión por tienda: la global no admite varias a la vez
        return con.execute("""select * from read_parquet($1, union_by_name=true)
            qualify row_number() over (partition by id order by momento desc) = 1""",
                           [str(carpeta / "*.parquet")]).df()


def guardar(carpeta, filas, completo, momento, idas=()):
    """Compara con lo último guardado y escribe solo altas, cambios y bajas. Devuelve los conteos.

    Hay baja si faltó en una lectura completa, o si su ficha (`idas`) respondió que ya no existe."""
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
        igual = all(pd.isna(a[c]) and pd.isna(f[c]) if pd.isna(a[c]) or pd.isna(f[c]) else a[c] == f[c] for c in VIGILADAS)
        return None if igual else "cambio"

    hoy["evento"] = [evento(f) for f in hoy.to_dict("records")]
    partes = [hoy[hoy["evento"].notna()]]
    faltan = antes.loc[sorted(activos - set(hoy["id"]))]
    if not (completo and len(hoy) >= MINIMO_BAJAS * len(activos)):
        faltan = faltan[faltan["url"].isin(idas)]
    if len(faltan):
        bajas = faltan.reset_index()[COLUMNAS]
        partes.append(bajas.assign(evento="baja", disponible=False))
    cambios = pd.concat([p for p in partes if len(p)] or [hoy.head(0)])
    if len(cambios):
        tipos = {c: "string" for c in COLUMNAS + ["evento"]}
        tipos.update(precio="float64", precio_lista="float64", stock="float64", disponible="boolean")
        cambios = cambios.astype(tipos).assign(momento=momento)
        carpeta.mkdir(parents=True, exist_ok=True)
        destino = carpeta / f"{momento:%Y%m%dT%H%M%S%f}.parquet"      # con microsegundos: dos guardados seguidos no se pisan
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
        try:
            r.update(guardar(datos / tienda["tienda"], filas, r["completo"], inicio, s.idas))
        except Exception as e:
            r["completo"] = False
            notas.append(f"NO SE GUARDÓ: {type(e).__name__}: {e}")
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
            s = Sitio(url, pausa=pausa, intentos=2, espera=15)
            fila["plataforma"], _, notas = detectar(s)
            fila.update(sitemap=bool(list(s.robots.sitemaps)), nota="; ".join(notas)[:200])
        except Exception as e:
            fila.update(plataforma="error", nota=f"{type(e).__name__}: {e}"[:200])
        return fila

    with ThreadPoolExecutor(20) as hilos:
        d = pd.DataFrame(hilos.map(uno, urls.items()))
    datos.mkdir(exist_ok=True)
    d.to_csv(datos / "clasificacion.csv", index=False)
    nuevas = d[d["plataforma"].isin([*RECETAS, "odoo", "listado", "generico"]) & ~d["sitio"].isin(conocidas)]
    with open(archivo, "a", encoding="utf-8", newline="") as f:
        csv.writer(f, lineterminator="\n").writerows([n, pais, moneda, u, ""] for n, u in zip(nuevas["sitio"], nuevas["url"]))
    print(d["plataforma"].value_counts().to_string())
    print(f"{len(nuevas)} tiendas nuevas en {archivo.name}. Detalle en {datos.name}/clasificacion.csv")
    return d


def horas_auto(h):
    """Frecuencia según lo que pasó: la mitad de espera si hubo cambios de precio o stock, 1,5 veces más si no."""
    minimo, maximo = LIMITES_HORAS
    if h["plataforma"].iloc[-1] == "generico":
        minimo = CADA_HORAS         # se leen página por página: no más de una vez al día
    horas = CADA_HORAS
    for hubo in h["cambio"].iloc[1:] > 0:       # la primera lectura no tiene con qué compararse
        horas = min(max(horas / 2 if hubo else horas * 1.5, minimo), maximo)
    return horas


def les_toca(tiendas, bitacora, ahora):
    """Tiendas cuya última corrida ya cumplió su frecuencia. Si las tres últimas no dieron nada, se espera 7 veces más."""
    if not bitacora.exists():
        return list(tiendas.values())
    b = pd.read_csv(bitacora, parse_dates=["momento"]).sort_values("momento")
    ultima = b.groupby("tienda")["momento"].max()
    auto = {t: horas_auto(h) for t, h in b.groupby("tienda")}
    vacia = b.groupby("tienda")["productos"].agg(lambda p: len(p) >= 3 and not p.tail(3).any())

    def toca(t):
        if t["tienda"] not in ultima:
            return True
        horas = float(t.get("cada_horas") or auto[t["tienda"]]) * (7 if vacia[t["tienda"]] else 1)
        return ahora - ultima[t["tienda"]] >= pd.Timedelta(hours=horas - 0.5)      # media hora de holgura
    return [t for t in tiendas.values() if toca(t)]


def main(args):
    if args[:1] == ["clasificar"] and len(args) > 1:
        clasificar(*args[1:4])
        return
    with open(AQUI / "tiendas.csv", encoding="utf-8") as f:
        tiendas = {t["tienda"]: t for t in csv.DictReader(f)}
    datos = AQUI / "datos"
    datos.mkdir(exist_ok=True)
    candado = socket.socket()       # el sistema lo suelta solo si el programa se corta
    try:
        candado.bind(("127.0.0.1", 47113))
    except OSError:
        sys.exit("Ya hay otra lectura en marcha")
    bitacora = datos / "corridas.csv"
    ahora = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    elegidas = [] if args and args != ["todas"] else list(tiendas.values()) if args else les_toca(tiendas, bitacora, ahora)
    if not args and not elegidas:
        print("A ninguna tienda le toca todavía")
        return
    for a in args if args != ["todas"] else []:
        if a.startswith("http"):
            elegidas.append(dict(tienda=nombre_de(a), pais="", moneda="", url=a))
        elif a in tiendas:
            elegidas.append(tiendas[a])
        else:
            sys.exit(f"No conozco la tienda '{a}'. Opciones: {', '.join(tiendas)}")
    filas = []
    with ThreadPoolExecutor(TIENDAS_A_LA_VEZ) as hilos:     # en paralelo entre tiendas, nunca dentro de una misma
        for hecha in as_completed([hilos.submit(correr, t) for t in elegidas]):
            r = hecha.result()
            filas.append(r)
            pd.DataFrame([r]).to_csv(bitacora, mode="a", header=not bitacora.exists(), index=False)   # si se corta, no se pierde
            print(f"{len(filas)}/{len(elegidas)} {r['tienda']}: {r['productos']} productos, {r['con_stock']} con stock, "
                  f"{r['cambio']} cambios, {r['segundos']} s. {r['nota'][:90]}", flush=True)
    corridas = pd.DataFrame(filas)
    print(f"{(corridas['productos'] > 0).sum()} de {len(corridas)} tiendas con productos; {corridas['productos'].sum()} productos, "
          f"{corridas['con_stock'].sum()} con stock")
    if not corridas["productos"].any():
        sys.exit("Ninguna tienda entregó productos")


if __name__ == "__main__":
    main(sys.argv[1:])
