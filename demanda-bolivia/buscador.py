"""Arma el buscador: junta catálogo, ventas, archivo de precios, importaciones y fichas de empresas en web/datos/.

  python precios.py && python catalogo.py && python fichas.py && python buscador.py
  python buscador.py prueba      revisa que lo escrito calce con las tablas de origen

La página es web/index.html. Para verla en la computadora: python -m http.server -d web
"""
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path
from urllib.parse import urlsplit

import duckdb
import numpy as np
import pandas as pd

from catalogo import DATOS, normal

WEB = Path(__file__).parent / "web" / "datos"
PARTES, PARTES_E = 60, 8
# Elegidos a mano: básicos de Hipermaxi con precio todos los meses
BASICOS = {"215422": "Arroz Caisy, 5 kg", "358970": "Leche en polvo Pil, 760 g", "672013": "Leche Pil en caja, 1 l", "304352": "Harina Princesa, 1 kg",
           "76015": "Pollo entero Sofía, kg", "5087": "Papa harinosa, 1 kg", "174670": "Azúcar Unagro, 1 kg", "341561": "Huevos Aranjuez, 18"}
# Rubro, códigos arancelarios y palabras del nombre. El vínculo producto-código es un supuesto mío, no viene de la aduana.
RUBROS = [
    ("Celulares", "851713 851714", r"celular|smartphone|iphone|galaxy [asz]\d|redmi|motorola moto"),
    ("Consolas de videojuegos", "950450", r"consola|playstation|ps5|ps4|xbox|nintendo"),
    ("Audífonos", "851830", r"audifonos?|auriculare?s?|headset|earbuds|airpods"),
    ("Parlantes", "851821 851822 851829", r"parlantes?|altavoz"),
    ("Teclados y mouse", "847160", r"mouse|teclados?"),
    ("Laptops y tabletas", "847130", r"laptop|notebook|portatil lenovo|macbook|ipad|tablet"),
    ("Monitores", "852852", r"monitor(?:es)?"),
    ("Televisores", "852872", r"televisor(?:es)?|smart tv"),
    ("Impresoras", "844331 844332", r"impresoras?"),
    ("Discos y memorias", "847170 852351 852352", r"ssd|disco duro|pendrive|flash memory|microsd"),
    ("Calculadoras", "8470", r"calculadoras?"),
    ("Refrigeradores", "8418", r"refrigerador(?:es)?|heladeras?|freezer|congelador"),
    ("Lavadoras y secadoras", "8450 845121", r"lavadoras?|lavasecadora|secadora de ropa"),
    ("Cocinas y hornos", "732111 851660 851650", r"cocina a gas|cocina \d+ hornallas|microondas|horno|encimera"),
    ("Licuadoras y batidoras", "8509", r"licuadoras?|batidoras?|procesadora"),
    ("Aire acondicionado", "8415", r"aire acondicionado|split"),
    ("Zapatos y zapatillas", "6402 6403 6404", r"zapatillas?|zapatos?|zap|sandalias?|botines?|sneakers?"),
    ("Ropa", "61 62", r"polera|poleras|camisa|pantalon|jeans?|vestido|chaqueta|sweater|short|buzo|chamarra|bikini|brasier"),
    ("Relojes", "9101 9102", r"reloj(?:es)?|smartwatch"),
    ("Lentes", "9004 900311 900319", r"gafas|lentes de sol|montura"),
    ("Perfumes", "3303", r"perfumes?|eau de|colonia|edt|edp"),
    ("Maquillaje y cremas", "3304", r"labial|esmalte|rimel|mascara de pestanas|maquillaje|rubor|delineador|serum|crema facial|protector solar|bloqueador"),
    ("Champú y cabello", "3305", r"shampoo|champu|acondicionador|tinte"),
    ("Desodorantes", "330720", r"desodorante|antitranspirante"),
    ("Jabones", "3401", r"jabon(?:es)?"),
    ("Detergentes y limpieza", "3402", r"detergente|lavavajillas?|limpiador multiuso"),
    ("Pañales y toallas", "9619", r"panal(?:es)?|toallas? higienicas?|tampones"),
    ("Medicamentos", "3004", r"tabletas?|comprimidos?|capsulas|jarabe|inyectable"),
    ("Suplementos", "210690", r"whey|creatina|proteina|suplemento|colageno"),
    ("Libros", "4901", r"libro|novela"),
    ("Lapiceros, lápices y marcadores", "9608 9609", r"boligrafo|lapiz|lapices|marcador(?:es)?|resaltador|lapicero"),
    ("Juguetes", "9503", r"juguete|muneca|lego|figura|rompecabezas|peluche"),
    ("Bicicletas", "8712", r"bicicletas?"),
    ("Motocicletas", "8711", r"motocicleta|moto \w+ \d+cc"),
    ("Llantas", "4011", r"llantas?|neumaticos?"),
    ("Rodamientos", "8482", r"rodamientos?|rod|bolas rigidos|conico"),
    ("Filtros de motor", "842123 842131", r"filtro de (?:aire|aceite|combustible)"),
    ("Pinturas", "3208 3209", r"pintura|latex|barniz"),
    ("Herramientas eléctricas", "8467", r"taladro|amoladora|atornillador|rotomartillo|lijadora"),
    ("Herramientas de mano", "8202 8203 8204 8205", r"alicate|martillo|destornillador(?:es)?|llave combinada|serrucho"),
    ("Bombas de agua", "8413", r"bomba (?:de agua|sumergible|centrifuga|periferica)"),
    ("Focos y lámparas", "8539 9405", r"foco|lampara|luminaria|reflector"),
    ("Mochilas, bolsos y maletas", "4202", r"mochilas?|maletas?|cartera|bolso"),
    ("Ollas y menaje de metal", "7323 7615", r"olla|sarten|bateria de cocina|cacerola"),
    ("Cubiertos y cuchillos", "8211 8215", r"cuchillos?|cubiertos|cucharas?|tenedor(?:es)?"),
    ("Muebles", "9401 9403", r"silla|sillon|sofa|mesa|escritorio|ropero|comoda"),
    ("Alimento para mascotas", "2309", r"alimento (?:para )?(?:perro|gato|canino|felino)|dog chow|pedigree|whiskas"),
    ("Leche", "0401 0402", r"leche (?!de coco|corporal|limpiadora)"),
    ("Yogur", "0403", r"yogurt?|biogurt"),
    ("Chocolates", "1806", r"chocolates?|bombones"),
    ("Galletas y panadería", "1905", r"galletas?|panettone|paneton"),
    ("Vinos", "2204", r"vino|malbec|cabernet|tannat"),
    ("Cervezas", "2203", r"cerveza"),
    ("Licores", "2208", r"whisky|ron|vodka|tequila|singani|gin"),
    ("Gaseosas y bebidas", "2202", r"gaseosa|coca cola|fanta|pepsi|energizante|jugo"),
    ("Café", "0901 210111 210112", r"cafe (?!cinturon|zapato)"),
    ("Aceites comestibles", "1507 1509 1512", r"aceite (?:fino|vegetal|de oliva|de girasol|de soya)"),
    ("Fideos", "1902", r"fideos?|spaghetti|tallarin"),
    ("Cámaras de seguridad", "852581 852582 852583 852589 852190", r"camara (?:ip|hdcvi|hdtvi|analogic\w*|domo|bullet|bala|pt|ptz|wifi|inalambrica|de seguridad|de vigilancia)|dvr|nvr|xvr"),
    ("Redes e internet", "851762", r"router|switch (?!hdmi|nintendo|kvm|usb)|access point|punto de acceso|antena (?:sectorial|wifi)|onu|olt|(?:sistema|wifi|router) mesh"),
    ("Alarmas y detectores", "853110", r"alarma(?! despertador)|sirena (?:de \d+ ?w|\d+ ?w|piezo\w*|inalambrica|exterior|interior|para exterior|con estrobo)|detector de (?:humo|movimiento|incendio)|sensor de movimiento|panel de alarma"),
    ("UPS, inversores y fuentes", "850440", r"ups|estabilizador|inversor|fuente de (?:poder|alimentacion)"),
]
PAISES = {"Peru": "Perú", "Mexico": "México", "Viet-Nam": "Vietnam", "Japon": "Japón", "Taiwan": "Taiwán", "Panama": "Panamá",
          "Corea (Sur), Republica De": "Corea del Sur", "Belgica": "Bélgica", "Turquia": "Turquía"}
ACCESORIO = re.compile(r"\b(funda|case|soporte|cable|repuesto|cargador|protector de pantalla|mica|adaptador|estuche|correa|base para)\b")
REGLAS = re.compile(r"\b(?:" + "|".join(rf"(?P<r{i}>(?:{r})(?:\b|(?<=\s)))" for i, (_, _, r) in enumerate(RUBROS)) + ")")


PARTE = re.compile(r"\b(?:(?<!\bh )p|para|(?<!vitamina )c|con|sin|organizador\w*|termometro|controlador|modulo|bandeja|repuestos?|junta|tapa|botellero|tabla)\b")     # "cubeta p/lavadora" no es una lavadora


def rubro(n):
    """Gana la palabra que aparece antes en el nombre: 'mochila para laptop' es mochila. Si antes dice 'para' o 'con', es una pieza de otra cosa."""
    if ACCESORIO.search(n):
        return None
    m = REGLAS.search(n + " ")
    if not m or PARTE.search(n[:m.start()]):
        return None
    r = int(m.lastgroup[1:])
    return None if RUBROS[r][0] == "Llantas" and not n.startswith("llanta") else r       # "neumático" también es una herramienta de aire


def corto(texto):
    x, s = int.from_bytes(hashlib.blake2b(texto.encode(), digest_size=5).digest()), ""
    while x:
        x, r = divmod(x, 36)
        s = "0123456789abcdefghijklmnopqrstuvwxyz"[r] + s
    return s


def limpio(v, dec=2):
    """NaN no existe en JSON; y 20.0 se escribe 20."""
    if v is None or pd.isna(v):
        return None
    v = round(float(v), dec)
    return int(v) if v == int(v) else v


def escribir(nombre, filas):
    ruta = WEB / nombre
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text("[\n" + ",\n".join(json.dumps(f, ensure_ascii=False, separators=(",", ":"), allow_nan=False) for f in filas) + "\n]\n", "utf-8")


def importaciones():
    c = duckdb.connect()
    ine = f"read_parquet('{DATOS}/importaciones/ine_*.parquet')"
    fin = c.execute(f"select max(make_date(gestion, mes, 1)) from {ine}").fetchall()[0][0]
    salida = []
    for nombre, codigos, _ in RUBROS:
        donde = " or ".join(f"starts_with(nandina, '{x}')" for x in codigos.split())
        m = c.execute(f"""select strftime(make_date(gestion, mes, 1), '%Y-%m') mes, sum(fro) usd, sum(kilos) kg
            from {ine} where {donde} group by 1 order by 1""").df()
        p = c.execute(f"""select despai, sum(fro) usd from {ine} where ({donde}) and make_date(gestion, mes, 1) > ?::date - interval 12 month
            group by 1 order by 2 desc""", [fin]).df()
        a = m.tail(12)["usd"].sum()
        salida.append(dict(n=nombre, c=codigos, m=[[r.mes, round(r.usd)] for r in m.itertuples()], a=round(a),
                           b=round(m.iloc[-24:-12]["usd"].sum()) if len(m) >= 24 else None,
                           k=round(m.tail(12)["kg"].sum()), p=[[PAISES.get(r.despai.title(), r.despai.title()), round(100 * r.usd / a, 1)] for r in p.head(5).itertuples()] if a else []))
    return salida, fin.strftime("%Y-%m")


def cargar():
    d = pd.read_parquet(DATOS / "catalogo.parquet")
    v = pd.read_parquet(DATOS / "ventas_por_producto.parquet")
    v = v[v["piso"] > 0].assign(id=lambda x: x["id"].astype(str)).drop_duplicates(["tienda", "id"])
    d["id"] = d["id"].astype(str)
    d = d.merge(v[["tienda", "id", "piso", "central", "alto"]], on=["tienda", "id"], how="left")
    t = pd.read_csv(Path(__file__).parent / "tiendas.csv").set_index("tienda")["url"]
    t["hipermaxi"] = "https://www.hipermaxi.com"
    d["url"] = d["url"].fillna("")
    d["base"] = d["tienda"].map(t).fillna("").str.rstrip("/")
    x = pd.read_parquet(DATOS / "empresas" / "contexto.parquet")
    x = x[x["serie"] == "usdt_paralelo_venta"].sort_values("fecha").iloc[-1]
    d["bs"] = np.where(d["moneda"] == "USD", d["precio"] * x["valor"], np.where(d["moneda"].isin(["BOB", "Bs"]), d["precio"], np.nan))
    # Existencias creíbles: varias tiendas ponen el mismo número de relleno en todo
    s = d["stock"].where(d["stock"].between(1, 500))
    d["stock"] = s.where(s.groupby(d["tienda"]).transform("nunique") >= 8)
    d["rubro"] = [rubro(n) for n in d["nombre"].map(normal)]
    return d, float(x["valor"]), x["fecha"]


def comprimir(s):
    """{'2026-01': 5, '2026-02': 5, '2026-04': 6} -> ['2026-01', '5,,x,6']: vacío repite el anterior y x es un mes sin dato."""
    ms = pd.period_range(min(s), max(s), freq="M").astype(str)
    v = [f"{limpio(s[m])}" if m in s else "x" for m in ms]
    return [ms[0], ",".join("" if i and x == v[i - 1] else x for i, x in enumerate(v))]


def anual(s):
    fin = max(s)
    antes = s.get(f"{int(fin[:4]) - 1}{fin[4:]}")
    return round(100 * (s[fin] / antes - 1), 1) if antes else None


def pasado(d):
    """Precios viejos (copias de Common Crawl) y el contador de vendidos de bgamer.pro, por dirección de página."""
    llave = lambda u: re.sub(r"^https?://(www\.)?", "", str(u)).split("?")[0].rstrip("/")
    a = pd.read_parquet(DATOS / "archivo" / "bo" / "precios.parquet")
    a = a[a["precio"] > 0].assign(f=lambda x: x["fecha"].astype(str))
    precios = {}
    for r in a.sort_values("f").itertuples():
        precios.setdefault(llave(r.url), {})[f"{r.f[:4]}-{r.f[4:6]}-{r.f[6:8]}"] = limpio(r.precio)
    h = pd.read_csv(DATOS / "historial_bgamer.pro.csv").dropna(subset=["vendidos"]).sort_values("fecha")
    vendidos = {}
    for r in h.itertuples():
        vendidos.setdefault(llave(r.url), {})[r.fecha] = int(r.vendidos)
    # Archivo diario de Mauricio Foronda: por id, o por nombre donde los id no coinciden
    m = pd.read_parquet(DATOS / "historial_precios.parquet").dropna(subset=["nombre"])
    m["n"] = m["nombre"].map({x: normal(x) for x in m["nombre"].unique()})
    por = {}
    for (t, i), g in m.groupby(["tienda", "id"], sort=False):
        s = dict(zip(g["mes"], g["precio"]))
        if len(s) > 2:
            por[t, i] = por[t, g["n"].iat[0]] = s
    meses = [por.get((t, i)) or por.get((t, n)) if t in ("hipermaxi", "fidalga", "farmacorp", "multicenter") else None
             for t, i, n in zip(d["tienda"], d["id"], d["nombre"].map(normal))]
    k = d["url"].map(llave)
    return pd.Series([comprimir(x) if x else None for x in meses], index=d.index), pd.Series([anual(x) if x else None for x in meses], index=d.index, dtype=float), k.map(lambda u: precios.get(u)), k.map(lambda u: vendidos.get(u))


def diferencias(d):
    """Cuánto más caro está el mismo producto en la tienda más cara que en la más barata, por rubro.
    Solo lo disponible y con precio en bolivianos. Farmacorp y Amarket cuentan como una: sus catálogos y precios son casi idénticos."""
    x = d[d["precio"].notna() & (d["moneda"] != "USD") & d["disponible"].ne(False).fillna(True)]
    x = x.assign(e=x["empresa"].replace("amarket.com.bo", "farmacorp"))
    x = x.groupby(["grupo", "e"]).agg(p=("precio", "median"), r=("rubro", "first")).reset_index()
    g = x.groupby("grupo").agg(n=("e", "size"), a=("p", "min"), b=("p", "max"), r=("r", "first"))
    g = g[g["n"] > 1].assign(dif=lambda t: t["b"] / t["a"] - 1)
    r = g.groupby("r")["dif"].agg(["median", "size"])
    por_rubro = [[int(i), round(100 * f["median"], 1), int(f["size"])] for i, f in r[r["size"] >= 12].sort_values("median").iterrows()]
    # La misma canasta: productos presentes en los cuatro
    s = x[x["e"].isin(["hipermaxi", "fidalga", "farmacorp", "compro.bo"])].pivot(index="grupo", columns="e", values="p").dropna()
    return dict(rubros=por_rubro, n=len(g), canasta=[[t, round(float(v), 1)] for t, v in s.sum().sort_values().items()], canasta_n=len(s))


def inflacion():
    i = pd.read_csv(DATOS / "indice_precios.csv")
    return {s: [[m, round(v, 1)] for m, v in zip(g["mes"], g["indice"])] for s, g in i.groupby("serie")
            if s in ("Hipermaxi, alimentos y bebidas", "INE, alimentos y bebidas", "Carnes", "Lácteos y Derivados", "Frutas y Verduras", "Abarrotes", "Bebidas", "Cuidado Personal")}


def basicos(d):
    h = pd.read_parquet(DATOS / "historial_precios.parquet")
    h = h[(h["tienda"] == "hipermaxi") & h["id"].isin(BASICOS)].pivot(index="id", columns="mes", values="precio")
    k = d[d["tienda"] == "hipermaxi"].set_index("id")["grupo_id"]
    return [[BASICOS[i], limpio(f["2024-08"]), limpio(f.iloc[-1]), corto("g" + k[i])] for i, f in h.iterrows() if i in k.index]


def ventas_recientes():
    """Lo que bajó el stock entre las lecturas propias."""
    v = pd.read_parquet(DATOS / "ventas_estimadas.parquet")
    v = v[v["vendidas"] > 0]
    return dict(unidades=int(v["vendidas"].sum()), productos=len(v), tiendas=int(v["tienda"].nunique()),
                desde=v["desde"].min().isoformat()[:16], hasta=v["momento"].max().isoformat()[:16])


def control():
    v = pd.read_csv(DATOS / "contador_bgamer.pro.csv").sort_values("real", ascending=False)
    return dict(fecha=v["leido"].max(), n=len(v), real=int(v["real"].sum()), piso=int(v["piso"].sum()), central=round(v["central"].sum()),
                supera=int((v["piso"] > v["real"]).sum()),
                error=round(100 * (v["central"] / v["real"].clip(lower=1) - 1).abs().head(100).median(), 1),
                filas=[[r.nombre[:70], int(r.real), int(r.piso), round(r.central)] for r in v.head(20).itertuples()])


def de_tienda(d):
    """Lo que se puede decir de cada tienda con su catálogo."""
    med = d[d["bs"].notna()].groupby("grupo").agg(m=("bs", "median"), t=("empresa", "nunique"))
    d = d.join(med[med["t"] > 1]["m"].rename("mediana"), on="grupo")
    salida = {}
    for e, g in d.groupby("empresa"):
        h, comp = [], g[g["mediana"].notna() & g["bs"].notna()]
        fecha = pd.Timestamp(g["momento"].max()).strftime("%Y-%m-%d")

        def pon(t, v, tipo="cálculo", f=f"su tienda en línea, {fecha}"):
            h.append(dict(t=t, v=v, f=f, tipo=tipo))
        mil = lambda n: f"{n:,.0f}".replace(",", ".")
        if e == "hipermaxi":
            fecha = "archivo diario de Mauricio Foronda, " + fecha
        pon("Productos en su tienda en línea", mil(len(g)), "leído", fecha if e == "hipermaxi" else f"su tienda en línea, {fecha}")
        if g["bs"].notna().any():
            pon("Precio mediano", f"Bs {mil(g['bs'].median())}")
        if g["disponible"].notna().mean() > .8:
            pon("Productos disponibles", f"{g['disponible'].astype(float).mean():.0%}".replace("%", " %"), "leído")
        if g["piso"].notna().any():
            pon("Unidades vendidas desde que abrió la tienda, como mínimo", mil(g["piso"].sum()), "cálculo", "orden de su catálogo por ventas")
        if g["central"].notna().any():
            pon("Unidades vendidas, estimación", mil(g["central"].sum()), "supuesto", "ajuste al orden por ventas; puede quedarse corto si unos pocos productos venden muchísimo")
        if g["stock"].notna().any():
            pon("Unidades en existencia a la vista", f"{mil(g['stock'].sum())} en {mil(g['stock'].notna().sum())} productos", "leído")
        if len(comp) >= 10:
            r = (comp["bs"] / comp["mediana"]).median() - 1
            como = "igual que las demás" if abs(r) < .01 else f"{abs(r):.0%} {'más caro' if r > 0 else 'más barato'}".replace("%", " %")
            pon("Precio frente a otras tiendas, mismo producto", f"{como} ({len(comp)} productos)")
        top = g[g["piso"].notna()].sort_values("piso", ascending=False).drop_duplicates("grupo").head(12)
        salida[e] = dict(h=h, top=[[corto(f"g{r.grupo_id}"), r.nombre[:90], int(r.piso)] for r in top.itertuples()],
                         sitio=urlsplit(g["base"].iat[0]).netloc.removeprefix("www."), n=len(g))
    return salida


def main():
    global WEB
    d, dolar, dolar_fecha = cargar()
    d["mensual"], d["anual"], d["precios_viejos"], d["contador"] = pasado(d)
    primero = d.drop_duplicates("grupo").set_index("grupo")
    d["grupo_id"] = d["grupo"].map(primero["tienda"] + "/" + primero["id"])    # estable entre corridas
    tiendas = sorted(d["empresa"].unique())
    n_t = {t: i for i, t in enumerate(tiendas)}
    imp, mes = importaciones()
    fichas = pd.read_parquet(DATOS / "fichas_empresas.parquet")
    fichas["sitio"] = fichas["sitio"].fillna("")
    locales = de_tienda(d)

    con, sin, partes = [], [], [[] for _ in range(PARTES)]
    d = d.sort_values("bs", na_position="last", kind="stable")
    columnas = ["empresa", "nombre", "precio", "moneda", "bs", "url", "base", "disponible", "stock", "piso", "central", "alto", "precios_viejos",
                "contador", "rubro", "momento", "grupo", "mensual", "anual"]
    actual, filas = None, []

    def cerrar(filas):
        gid = primero.at[filas[0].grupo, "tienda"] + "/" + primero.at[filas[0].grupo, "id"]
        k = corto("g" + gid)
        nombre = primero.at[filas[0].grupo, "nombre"][:110]
        bs = [f.bs for f in filas if f.bs == f.bs]
        ts = list(dict.fromkeys(n_t[f.empresa] for f in filas))
        vend = {}
        for f in filas:
            n = max(int(f.piso) if f.piso == f.piso else 0, max(f.contador.values()) if f.contador else 0)    # el contador de la tienda manda
            if n:
                vend[n_t[f.empresa]] = vend.get(n_t[f.empresa], 0) + n
        r = next((int(f.rubro) for f in filas if f.rubro == f.rubro and f.rubro is not None), -1)
        fila = [k, nombre, limpio(min(bs), 1) if bs else 0, limpio(max(bs), 1) if bs else 0, " ".join(map(str, ts)), r]
        sube = next((f.anual for f in filas if f.anual == f.anual and f.anual is not None), None)
        if vend or sube is not None:
            fila.append(" ".join(f"{t}:{n}" for t, n in vend.items()))
        if sube is not None:
            fila.append(limpio(sube, 1))
        interesa = len(ts) > 1 or vend or any(f.empresa == "hipermaxi" or f.stock == f.stock or f.precios_viejos or f.contador for f in filas)
        (con if interesa else sin).append(fila)
        ofertas = []
        for f in filas:
            u = f.url or ""
            o = [n_t[f.empresa], f.nombre[:110], limpio(f.precio), f.moneda if f.moneda == "USD" else "", u[len(f.base):] if f.base and u.startswith(f.base) else u,
                 None if pd.isna(f.disponible) else int(f.disponible), limpio(f.stock), limpio(f.piso), limpio(f.central, 0), limpio(f.alto, 0),
                 list(f.precios_viejos.items()) if f.precios_viejos else 0, list(f.contador.items()) if f.contador else 0, f.mensual or 0]
            while o[-1] in (None, 0, "") and len(o) > 5:
                o.pop()
            ofertas.append(o)
        partes[int(k, 36) % PARTES].append([k, ofertas])

    d["precios_viejos"] = d["precios_viejos"].map(lambda x: x if isinstance(x, dict) else None)
    d["contador"] = d["contador"].map(lambda x: x if isinstance(x, dict) else None)
    for f in d[columnas].sort_values("grupo", kind="stable").itertuples(index=False):
        if f.grupo != actual and filas:
            cerrar(filas)
            filas = []
        actual = f.grupo
        filas.append(f)
    cerrar(filas)
    vendido = lambda f: sum(int(x.split(":")[1]) for x in f[6].split()) if len(f) > 6 else 0
    con.sort(key=lambda f: (-len(f[4].split()), -vendido(f)))

    # Empresas: las fichas de registros públicos más las tiendas, unidas solo por dominio web
    por_sitio = {v["sitio"]: t for t, v in locales.items()}
    indice, partes_e, usadas, vistas = [], [[] for _ in range(PARTES_E)], set(), set()

    def empresa(nombre, clave, pais, sitio, fuentes, hechos, series, tienda):
        k = corto("e" + clave + pais)
        if k in vistas:
            return
        vistas.add(k)
        L = locales.get(tienda)
        indice.append([k, nombre[:90], pais if pais != "BO" else "", sitio or "", len(fuentes) + bool(L), n_t[tienda] if L else -1])
        partes_e[int(k, 36) % PARTES_E].append(dict(k=k, f=fuentes + (["Tienda en línea"] if L else []), h=(L["h"] if L else []) + hechos, s=series, top=L["top"] if L else []))
    # Una ficha sin página que se llama igual que el dominio de una tienda es esa tienda. Si varias comparten página, la tienda es la que se llama como el dominio, y entre esas la de nombre más corto
    limpia = fichas["clave"].str.lower().str.replace(r"\W", "", regex=True)
    dominio = {re.sub(r"\W", "", x.split(".")[0]): x for x in por_sitio if x}
    fichas["sitio"] = [s or (dominio.get(n, "") if p == "BO" else "") for s, n, p in zip(fichas["sitio"], limpia, fichas["pais"])]
    fichas["suya"] = [bool(s) and n.startswith(re.sub(r"\W", "", s.split(".")[0])) for s, n in zip(fichas["sitio"], limpia)]
    fichas["largo"] = limpia.str.len().where(fichas["suya"], 0)
    for f in fichas.sort_values(["suya", "largo", "peso"], ascending=[False, True, False]).itertuples():
        t = por_sitio.get(f.sitio) if f.sitio else None
        t = None if t in usadas else t
        if t:
            usadas.add(t)
        empresa(f.empresa, f.clave, f.pais, f.sitio, list(f.fuentes), json.loads(f.hechos), json.loads(f.series), t)
    for t, L in locales.items():
        if t not in usadas:
            empresa(t.split(".")[0].replace("-", " ").title() if "." not in t or t.count(".") < 3 else t, t, "BO", L["sitio"], [], [], [], t)
    de_n = {x[5]: x[0] for x in indice if x[5] >= 0}
    n_e = {x[5]: x[1] for x in indice if x[5] >= 0}

    listo, WEB = WEB, WEB.with_name("datos.tmp")       # se arma aparte: si se corta, queda lo anterior
    shutil.rmtree(WEB, ignore_errors=True)
    escribir("productos-1.json", con)
    corte = -(-len(sin) // 4)
    for i in range(4):
        escribir(f"productos-{i + 2}.json", sin[i * corte:(i + 1) * corte])
    for i, p in enumerate(partes):
        escribir(f"p/{i}.json", p)
    escribir("empresas.json", indice)
    for i, p in enumerate(partes_e):
        escribir(f"e/{i}.json", p)
    base = d.drop_duplicates("empresa").set_index("empresa")["base"]
    escribir("general.json", [dict(dolar=round(dolar, 2), dolar_fecha=dolar_fecha, leido=d["momento"].max().strftime("%Y-%m-%d"), mes=mes, productos=len(d),
                                   con_precio=int(d["precio"].notna().sum()), grupos=len(con) + len(sin), empresas=len(indice), piso=int(d["piso"].sum()), rubros=imp,
                                   dif=diferencias(d), recientes=ventas_recientes(), control=control(), indice=inflacion(), basicos=basicos(d),
                                   tiendas=[[t, de_n[n_t[t]], n_e[n_t[t]], base[t], locales[t]["n"]] for t in tiendas])])
    peso = sum(f.stat().st_size for f in WEB.rglob("*.json"))
    shutil.rmtree(listo, ignore_errors=True)
    WEB = WEB.rename(listo)
    print(f"{len(con)} productos con señal y {len(sin)} más, {len(indice)} empresas, {peso / 1e6:.1f} MB en {len(list(WEB.rglob('*.json')))} archivos")


def prueba():
    lee = lambda n: json.loads((WEB / n).read_text("utf-8"))
    assert RUBROS[rubro(normal("Mochila para laptop 15.6"))][0].startswith("Mochilas") and rubro(normal("Funda para iPhone 15")) is None
    assert rubro(normal("CUBETA PARTE SUPERIOR P/LAVADORA BOSCH")) is None and rubro(normal("Inflador de llantas 12 oz")) is None and RUBROS[rubro(normal("H&P Jeans Skinny"))][0] == "Ropa" and RUBROS[rubro(normal("Llanta Camel 57-584"))][0] == "Llantas"
    g = lee("general.json")[0]
    p = [f for i in range(1, 6) for f in lee(f"productos-{i}.json")]
    assert len(p) == g["grupos"] and len({f[0] for f in p}) == len(p), "códigos cortos repetidos"
    ofertas = {k: o for i in range(PARTES) for k, o in lee(f"p/{i}.json")}
    assert comprimir({"2026-01": 5, "2026-02": 5, "2026-04": 6}) == ["2026-01", "5,,x,6"] and anual({"2025-03": 10, "2026-03": 12}) == 20
    assert set(ofertas) == {f[0] for f in p} and sum(map(len, ofertas.values())) == g["productos"]
    assert sum(1 for o in ofertas.values() for x in o if x[2] is not None) == g["con_precio"]
    assert sum(x[7] or 0 for o in ofertas.values() for x in o if len(x) > 7) == g["piso"]
    e = {x["k"] for i in range(PARTES_E) for x in lee(f"e/{i}.json")}
    assert e == {x[0] for x in lee("empresas.json")} and {t[1] for t in g["tiendas"]} <= e
    print("prueba: bien")


if __name__ == "__main__":
    prueba() if sys.argv[1:] == ["prueba"] else main()
