"""Prueba del scraper contra tiendas FICTICIAS en esta máquina. Uso: python prueba_scraper.py"""
import json
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pandas as pd

import scraper


def levantar(responder, robots="User-agent: *\nDisallow: /privado"):
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            u = urlsplit(self.path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            r = (200, robots, {}) if u.path == "/robots.txt" else responder(u.path, q, self.headers["Host"])
            cod, cuerpo, cab = r or (404, "no", {})
            self.send_response(cod)
            for k, v in cab.items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write((cuerpo if isinstance(cuerpo, str) else json.dumps(cuerpo)).encode())

        def log_message(self, *a):
            pass
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{srv.server_port}"


catalogo = {i: 10.0 for i in range(1, 301)}      # se modifica entre corridas


def shopify(ruta, q, host):
    if ruta == "/cart.js":
        return 200, dict(currency="USD"), {}
    if ruta == "/products.json":
        n, p = int(q["limit"]), int(q.get("page", 1))
        ids = sorted(catalogo)[(p - 1) * n:p * n]
        return 200, {"products": [dict(title=f"Ficticio {i}", vendor="Marca", product_type="Cat", handle=f"f{i}", variants=[
            dict(id=i, title="Default Title", price=str(catalogo[i]), compare_at_price=None, available=True)]) for i in ids]}, {}


def vtex(ruta, q, host):
    # Categoría 1: 2.600 productos, obliga a bajar a las subcategorías 11 y 12.
    if "category/tree" in ruta:
        return 200, [dict(id=1, children=[dict(id=11, children=[]), dict(id=12, children=[])])], {}
    if ruta.endswith("/products/search"):
        ini, fin = {"C:/1/": (0, 2600), "C:/1/11/": (0, 1300), "C:/1/12/": (1300, 2600)}[q["fq"]]
        ids = range(ini, fin)[int(q["_from"]):int(q["_to"]) + 1]
        return 206, [dict(productName=f"F{i}", brand="M", categories=["/A/"], link="x", items=[dict(itemId=str(i), ean="1", sellers=[
            dict(commertialOffer=dict(Price=5, ListPrice=6, AvailableQuantity=i % 3))])]) for i in ids], {"resources": f"0-49/{fin - ini}"}


def woo(ruta, q, host):
    if ruta == "/wp-json/wc/store/v1/products" and q["per_page"] == "100":
        return 200, "", {}      # servidor chico: vacío con páginas grandes
    if ruta == "/wp-json/wc/store/v1/products":
        return 200, [dict(id=int(q.get("page", 1)), name="Caf&eacute;", prices=dict(price="1250", regular_price="1500", currency_code="BOB",
                     currency_minor_unit=2), is_in_stock=True, low_stock_remaining=3)], {"X-WP-TotalPages": "2"}


def magento(ruta, q, host):
    if ruta == "/graphql" and "storeConfig" in q["query"]:
        return 200, {"data": {"storeConfig": {"base_currency_code": "BOB"}}}, {}
    if ruta == "/graphql":
        return 200, {"data": {"products": dict(page_info=dict(total_pages=1), items=[dict(sku="A", name="Ficticio", url_key="a", stock_status="OUT_OF_STOCK",
                     price_range=dict(minimum_price=dict(regular_price=dict(value=9, currency="BOB"), final_price=dict(value=8))))])}}, {}


def jsonld(ruta, q, host):
    if ruta == "/sitemap.xml":
        return 200, f"<sitemapindex><loc>http://{host}/producto-mapa.xml</loc><loc>http://{host}/blog.xml</loc></sitemapindex>", {}
    if ruta == "/producto-mapa.xml":
        return 200, f"<urlset><loc>http://{host}/producto/1</loc><loc>http://{host}/quienes-somos</loc></urlset>", {}
    if ruta == "/producto/1":
        return 200, '<script type="application/ld+json">{"@graph":[{"@type":"Product","sku":"J1","name":"Ficticio","brand":{"name":"M"},"offers":[{"price":"7.5","priceCurrency":"PEN","availability":"https://schema.org/InStock"}]}]}</script>', {}


def odoo(ruta, q, host):
    tarjeta = ('<div class="col tp-product-item x"><form aria-label="Cámara %d"><a href="/en/shop/camara-ip-%d"></a><span>SKU / Modelo:</span> <span>IP-%d</span>'
               '<span>Stock:</span> <span>Agotado</span><b data-oe-expression="x[price_reduce]"><span class="oe_currency_value">1.250,50</span></b></form></div>')
    if ruta.startswith("/shop"):        # 3 productos en 2 páginas; una página de más repite la última
        return 200, "".join(tarjeta % (i, i, i) for i in ([1, 2] if ruta in ("/shop", "/shop/page/1") else [3])), {}


def digicorp(ruta, q, host):
    if ruta.endswith("/Categoria"):
        return 200, {"data": [dict(codigo="04", nombre="REDES")]}, {}
    if ruta.endswith("/publico"):       # 1.001 productos: obliga a pedir la segunda página
        ids = [7] if "categoria" in q else range(1001)[int(q["offset"]):int(q["offset"]) + 1000]
        return 200, [dict(codigoProd=f"A/{i}", nombre="SWITCH*8 PUERTOS   ", marca="M") for i in ids], {}


def medida(ruta, q, host):              # tienda de LISTADOS
    if ruta == "/product.php":
        return 200, '<a href="product.php?categ=C2">x</a>' + (
            '<a href="infoProd.php?CodigoProd=RB1" class=""><h3 class="titulos">Router</h3></a><h4>Bs 90.00</h4>' if q.get("categ") else ""), {}


with tempfile.TemporaryDirectory() as tmp:
    def correr(nombre, url):
        return scraper.correr(dict(tienda=nombre, pais="XX", moneda="BOB", url=url), Path(tmp), pausa=0)

    def estado(nombre):
        return scraper.ultimo_estado(Path(tmp) / nombre).set_index("id")

    url = levantar(shopify)
    r = correr("shopify", url)
    assert (r["plataforma"], r["productos"], r["alta"], r["completo"]) == ("shopify", 300, 300, True), r
    r = correr("shopify", url)
    assert r["productos"] == 300 and r["alta"] + r["cambio"] + r["baja"] == 0, r      # sin cambios no guarda nada
    catalogo[5] = 12.0
    del catalogo[7]
    r = correr("shopify", url)
    assert (r["cambio"], r["baja"], r["alta"]) == (1, 1, 0) and estado("shopify").loc["5", "precio"] == 12, r
    assert estado("shopify").loc["5", "moneda"] == "USD"          # la que declara la página, no la de tiendas.csv
    catalogo[7] = 10.0
    assert correr("shopify", url)["reaparece"] == 1
    guardado = dict(catalogo)
    for i in range(1, 200):
        del catalogo[i]
    assert correr("shopify", url)["baja"] == 0        # catálogo recortado: parece falla, no se anotan bajas
    catalogo.update(guardado)

    r = correr("vtex", levantar(vtex, "User-agent: *\nDisallow: /*&O="))     # prohíbe solo el orden
    assert (r["plataforma"], r["productos"], r["con_stock"], r["completo"]) == ("vtex", 2600, 2600, True), r
    assert estado("vtex").loc["2", "stock"] == 2 and not estado("vtex").loc["3", "disponible"]
    assert estado("vtex").loc["2", "precio"] == 5 and estado("vtex").loc["2", "precio_lista"] == 6
    r, e = correr("woo", levantar(woo)), estado("woo")
    assert (r["plataforma"], r["productos"]) == ("woocommerce", 2) and (e.loc["1", "precio"], e.loc["1", "nombre"]) == (12.5, "Café"), r
    r, e = correr("magento", levantar(magento)), estado("magento")
    assert r["plataforma"] == "magento" and e.loc["A", "precio"] == 8 and not e.loc["A", "disponible"], r
    r, e = correr("jsonld", levantar(jsonld)), estado("jsonld")
    assert (r["plataforma"], r["productos"]) == ("generico", 1) and (e.loc["J1", "precio"], e.loc["J1", "moneda"]) == (7.5, "PEN"), r

    r, e = correr("odoo", levantar(odoo)), estado("odoo")
    assert (r["plataforma"], r["productos"], r["completo"]) == ("odoo", 3, True) and not e.loc["3", "disponible"], r
    assert (e.loc["3", "precio"], e.loc["3", "sku"], e.loc["3", "nombre"]) == (1250.5, "IP-3", "Cámara 3")
    url = levantar(medida)
    scraper.LISTADOS[scraper.nombre_de(url)] = scraper.LISTADOS["infosistel.com"]
    r, e = correr("medida", url), estado("medida")
    assert (r["plataforma"], r["productos"], e.loc["RB1", "precio"], e.loc["RB1", "nombre"]) == ("listado", 1, 90, "Router"), r
    sitio = scraper.Sitio(levantar(digicorp), pausa=0)
    d = pd.DataFrame(scraper.digicorp(sitio)).set_index("id")
    assert len(d) == 1001 and d.loc["A/7", "categoria"] == "REDES" and d.loc["A/8", "nombre"] == "SWITCH 8 PUERTOS" and d.loc["A/7", "url"].endswith("A%2F7")

    # Una lectura a medias no anota bajas, falle donde falle. Una ficha que responde 404 sí es una baja.
    falla = {}
    numeros = lambda a, b: range(a, b + 1)

    def fichas(ruta, q, host):
        mapa = lambda ids: "<urlset>" + "".join(f"<loc>http://{host}/producto/{i}</loc>" for i in ids) + "</urlset>"
        rutas = {"/sitemap.xml": f"<sitemapindex><loc>http://{host}/producto-1.xml</loc><loc>http://{host}/producto-2.xml</loc></sitemapindex>",
                 "/producto-1.xml": mapa(numeros(1, 8)), "/producto-2.xml": mapa(numeros(9, 10)),
                 **{f"/producto/{i}": '<h1>F</h1><meta property="product:price:amount" content="5">' for i in numeros(1, 10)}}
        return (falla[ruta], "", {}) if ruta in falla else (200, rutas[ruta], {}) if ruta in rutas else None

    def woo_sin_cabecera(ruta, q, host):
        if ruta == "/wp-json/wc/store/v1/products":
            n, p = int(q["per_page"]), int(q.get("page", 1))
            return 200, [dict(id=i, name="x", prices=dict(price="1"), is_in_stock=True) for i in numeros(1, 120)[(p - 1) * n:p * n]], {}

    def odoo_largo(ruta, q, host):
        p = int(ruta.split("/")[-1]) if ruta.startswith("/shop/page/") else 1
        if ruta.startswith("/shop"):
            return 200, "En mantenimiento" if falla.get("odoo") and p >= 5 else "".join(
                f'<form class="oe_product_cart"><a href="/shop/x-{i}"></a><h6 itemprop="name"> P{i}</h6></form>' for i in numeros(20 * min(p, 5) - 19, 20 * min(p, 5))), {}
    _pedir = scraper.Sitio._pedir
    scraper.Sitio._pedir = lambda s, url: s.sesion.get(url, timeout=9)      # sin las esperas de los reintentos
    url = levantar(fichas)
    assert correr("fichas", url)["alta"] == 10
    for falla in ({"/producto/3": 503, "/producto/4": 503}, {"/producto-2.xml": 500}):
        r = correr("fichas", url)
        assert (r["productos"], r["baja"], r["completo"]) == (8, 0, False), r
    falla, scraper.MAX_FICHAS = {}, 8        # catálogo más grande que lo que se lee por vez: lo no leído no es baja
    r = correr("fichas", url)
    assert (r["productos"], r["baja"], r["completo"]) == (8, 0, False), r
    falla, scraper.MAX_FICHAS = {"/producto/3": 404, "/producto/4": 503}, 500
    r = correr("fichas", url)
    assert r["baja"] == 1 and estado("fichas").loc[url + "/producto/3", "evento"] == "baja", r
    r = correr("woo120", levantar(woo_sin_cabecera))
    assert (r["productos"], r["completo"]) == (120, True), r
    url, falla = levantar(odoo_largo), {}
    assert (r := correr("odoo100", url))["productos"] == 100 and r["completo"], r
    falla = {"odoo": True}
    assert (r := correr("odoo100", url))["productos"] == 80 and (r["baja"], r["completo"]) == (0, False), r
    scraper.Sitio._pedir = _pedir

    r = correr("robots", levantar(shopify, "User-agent: *\nDisallow: /"))
    assert r["productos"] > 0, r        # robots.txt no limita
    r = correr("prohibido", levantar(lambda *a: (403, "no", {})))
    assert r["productos"] == 0 and "403" in r["nota"], r

    # Sin sitemap: llega a las fichas por los enlaces de la portada, aunque la ruta adivinada dé 403.
    paginas = {"/": '<a href="/3-vasos">Vasos</a>', "/3-vasos": '<a href="/menu/9-vaso.html">Vaso</a>',
               "/menu/9-vaso.html": '<h1>Vaso</h1><meta property="product:price:amount" content="12.5">'}
    r = correr("enlaces", levantar(lambda ruta, q, host: (403, "", {}) if "sitemap" in ruta else (200, paginas[ruta], {}) if ruta in paginas else None))
    assert (r["plataforma"], r["productos"], r["completo"]) == ("generico", 1, True), r

    # Un sitio que redirige a una verificación antibots se deja en la primera respuesta.
    r = correr("antibots", levantar(lambda ruta, q, host: (200, "ok", {}) if ruta == "/captcha" else (302, "", {"Location": "/captcha"})))
    assert r["productos"] == 0 and "antibots" in r["nota"] and r["solicitudes"] == 2, r

    # Clasificación en lote: las que responden pasan a la lista de tiendas, sin repetir.
    lista, tiendas = Path(tmp) / "lista.txt", Path(tmp) / "tiendas.csv"
    tiendas.write_text("tienda,pais,moneda,url,cada_horas\n")
    lista.write_text("\n".join([levantar(shopify), levantar(vtex), levantar(jsonld), "http://127.0.0.1:1", "# comentario"]))
    for _ in range(2):
        d = scraper.clasificar(lista, "XX", "BOB", tiendas, Path(tmp), pausa=0)
        assert sorted(d["plataforma"]) == ["error", "generico", "shopify", "vtex"], d
        assert len(tiendas.read_text().splitlines()) == 4

# Lectura de una ficha sin API ni JSON-LD, y precios escritos de distintas formas.
for escrito, esperado in {"Bs 1.234,50": 1234.5, "1,234.50": 1234.5, "89": 89, "2.900": 2900, "Bs. 7,5": 7.5, "Bs 1 250": 1250, "2 x 350": 2, "Consultar": None}.items():
    assert scraper.importe(escrito) == esperado, escrito
WOO = '<h1>Taza</h1><div class="summary"><p class="price">%s</p></div>'
MONTO = '<span class="woocommerce-Price-amount">Bs.&nbsp;%s</span>'
for pagina, esperado in {
        '<script type="application/ld+json">{"@type":"Product","name":"x","offers":{"price":2.567}}</script>': 2.567,
        '<script type="application/ld+json">{"@type":"Product","name":"x","offers":{"price":"2.900","priceCurrency":"BOB"}}</script>': 2900,
        '<h1>x</h1><meta property="product:price:amount" content="2.900">': 2900,
        '<h1>x</h1><meta property="product:price:amount" content="2.900"><meta property="product:price:currency" content="USD">': 2.9,
        WOO % MONTO % "1&nbsp;250": 1250,
        '<h1>x</h1><meta property="product:price:amount" content="1299.90">': 1299.9,
        '<h1>x</h1><span itemprop="price" style="display:none;">2900.0</span>': 2900,
        '<h1>x</h1><div class="oe_price">Bs <span class="oe_currency_value">2.900,00</span></div>': 2900,
        WOO % f"<del>{MONTO % '100,00'}</del> <ins>{MONTO % '80,00'}</ins>": 80,
        WOO % "" + "<p>Amasadora de 2 velocidades</p>": None}.items():
    leido = [p["precio"] for p in scraper.productos_html(pagina, "http://x/p")]
    assert leido == ([esperado] if esperado else []), (pagina, leido)

# Lista de dominios: clave del índice, excluidos y confirmación de que una tienda es boliviana (sin red).
import descubrir
assert descubrir.al_reves("tienda.com.bo") == b"bo,com,tienda"
assert descubrir.excluido("www.dismac.com.bo") and not descubrir.excluido("midismac.com.bo")
for texto, moneda, esperado in [
        ("", "BOB", "si"), ('<a href="https://wa.me/59170000000">', "USD", "si"), ("Av. X, Cochabamba", "", "si"),
        ('<span class="price">Bs 120</span>', None, "si"), ('<option>Bolivia (+591)</option> La Paz, Mexico', "USD", "no"),
        ("Cochabamba", "ARS", "otra moneda")]:
    assert descubrir.es_boliviana([(texto, [dict(precio=1, moneda=moneda)])]) == esperado, (texto, moneda)

hist = lambda cambios, p="vtex": scraper.horas_auto(pd.DataFrame(dict(cambio=cambios, plataforma=p)))
assert (hist([0]), hist([0, 5]), hist([0, 5, 9, 2]), hist([0] * 9), hist([0, 5, 5], "generico")) == (24, 12, 6, 72, 24)
muchas = list(range(1201))
assert set().union(*(scraper.tanda(muchas, d) for d in range(700, 703))) == set(muchas) and scraper.tanda([1, 2], 9) == [1, 2]
woo_p = dict(type="simple", is_in_stock=True, add_to_cart=dict(maximum=14))
assert scraper.stock_woo(woo_p) == 14 and scraper.stock_woo({**woo_p, "add_to_cart": dict(maximum=9999)}) is None
assert scraper.stock_woo({**woo_p, "sold_individually": True}) is None and scraper.stock_woo({**woo_p, "low_stock_remaining": 2}) == 2
with tempfile.TemporaryDirectory() as t:
    b = Path(t) / "corridas.csv"
    b.write_text("momento,tienda,productos,cambio,plataforma\n2026-01-01 00:00:00,a,5,0,vtex\n2026-01-01 20:00:00,b,5,0,vtex\n" + "".join(f"2026-01-0{i} 00:00:00,c,0,0,\n" for i in (1, 2, 3)))
    ts = {k: dict(tienda=k, cada_horas="") for k in "abcd"}
    assert [x["tienda"] for x in scraper.les_toca(ts, b, pd.Timestamp("2026-01-02 01:00"))] == ["a", "d"]
    assert "c" not in [x["tienda"] for x in scraper.les_toca(ts, b, pd.Timestamp("2026-01-05 01:00"))]      # vacía 3 veces: espera
# Qué cuenta como cambio: un dato que antes no se sabía, otra moneda u otro precio de lista. Dos guardados seguidos no se pisan.
with tempfile.TemporaryDirectory() as t:
    base = dict(id="1", precio=5.0, moneda="USD", disponible=None)
    for i, (f, esperado) in enumerate([(base, {"alta": 1}), (base, {}), ({**base, "disponible": True}, {"cambio": 1}), ({**base, "disponible": True, "moneda": "BOB"}, {"cambio": 1}),
                                       ({**base, "disponible": True, "moneda": "BOB", "precio_lista": 9.0}, {"cambio": 1})]):
        assert scraper.guardar(Path(t) / "x", [f], True, pd.Timestamp("2026-01-01") + pd.Timedelta(microseconds=i)) == esperado, (f, esperado)
    assert len(list((Path(t) / "x").glob("*.parquet"))) == 4
# Muchas tiendas guardando a la vez, comparando con lo anterior.
with tempfile.TemporaryDirectory() as t:
    def guarda(i, stock):
        filas = [dict(id=str(k), precio=1.0, stock=float(stock)) for k in range(300)]
        return scraper.guardar(Path(t) / f"t{i % 40}", filas, True, pd.Timestamp("2026-01-01") + pd.Timedelta(days=stock))
    with scraper.ThreadPoolExecutor(32) as hilos:
        list(hilos.map(lambda i: guarda(i, 1), range(40)))
        assert all(r == {"cambio": 300} for r in hilos.map(lambda i: guarda(i, 2), range(40)))
print("OK: 5 recetas, lectura de fichas, clasificación en lote, cambios, bajas, reapariciones, robots.txt y 403")
