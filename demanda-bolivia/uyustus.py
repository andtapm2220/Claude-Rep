"""Tiendas de la Uyustus, la Calatayud y la Buenos Aires (La Paz): junta Google Maps, Facebook, OpenStreetMap y directorios.

  python uyustus.py mapa      baja calles, OpenStreetMap y Overture (páginas de Facebook con ubicación) de la zona
  node uyustus_google.js      recorre Google Maps por punto y rubro (~40 min); se detiene si Google pide verificación
  python uyustus.py           une todo sin repetidos y estima cuántas faltan -> datos/uyustus/tiendas.parquet
  python uyustus.py prueba    prueba corta, sin internet

uyustus_leido.csv (directorios y redes, con enlace) y uyustus_contexto.csv se armaron a mano con buscador.
No se guardan teléfonos ni correos.
"""
import json
import math
import os
import re
import sys
import time
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path

import pandas as pd

AQUI = Path(__file__).parent
DATOS = AQUI / "datos" / "uyustus"
KY, KX = 111195, 111195 * math.cos(math.radians(16.495))
ESPEJOS = ["https://overpass-api.de/api/interpreter", "https://overpass.private.coffee/api/interpreter"]
# El tramo comercial de la Buenos Aires: del cruce con la Uyustus hasta la Max Paredes
SUR = -16.4995
CALLES = {"Uyustus": ["Calle Uyustus", "Uyustus"], "Calatayud": ["Calle Alejo Calatayud"], "Buenos Aires": ["Avenida Buenos Aires"]}
DICE = {"Uyustus": r"\bh?uyust", "Calatayud": r"calatayud", "Buenos Aires": r"buenos aires"}
# enlaces que no son la página propia del negocio
AJENA = r"facebook|instagram|tiktok|twitter|//x\.com|wa\.|whatsapp|bit\.ly|goo\.gl|google\.|canva|linktr|beacons|t\.me|youtu|linkedin"
SOBRE, VECINA = 40, 120   # metros a la calle: encima / a la vuelta
# (rubro, palabras en la categoría o el nombre). Gana el primero que aparece
RUBROS = [
    ("Galerías y centros comerciales", r"^galer[ií]a\b|^centro comercial|^mall\b|\bmall( center)?$|^mercado |marketplace|\bplaza uyustus|^uyusmarket|trading plaza"),
    ("Celulares y accesorios", r"m[oó]viles|celular|mobile_phone|iphone|smartphone|telefon[ií]a|\bcell?\b|xiaomi|samsung|huawei|honor store|fundas"),
    ("Computación", r"inform[aá]tic|computa|computer|laptop|\bpc\b|gamer|\bgames?\b|gaming|esports|consolas|videojuego|video_game|impresora|t[oó]ner|routers"),
    ("Electrónica, audio y seguridad", r"electr[oó]nic|electronics|parlante|audio|c[aá]maras? de seg|gps|gadget|tecnolog|hifi|\btech|digital"),
    ("Electrodomésticos", r"electrodom|appliance|l[ií]nea blanca"),
    ("Calzado", r"zapat|calzado|botas|shoe|sneaker"),
    ("Bolsos, relojes y bisutería", r"mochila|cartera|bolso|maleta|equipaje|reloj|joyer|jewel|bisuter|accesorios de moda|luggage"),
    ("Bebés y niños", r"beb[eé]s?\b|\bbaby\b|wawa|wawita|infantil"),
    ("Ropa y telas", r"ropa|boutique|fashion|clothes|apparel|chompa|chamarra|pantalon|jeans|lencer|textil|telas|mercer|traje|sombrer|moda|deportiv|polleras|modas|tela\b|bordad|uniform|camis|calcet"),
    ("Cosméticos y perfumes", r"cosm[eé]tic|perfum|maquillaje|belleza|beauty|makeup|personal_care|skin"),
    ("Juguetes, regalos y cotillón", r"juguet|toy|regalo|gift|peluche|cotill|fiesta|globos|party|novedades"),
    ("Hogar, bazar y muebles", r"hogar|bazar|menaje|mueble|furniture|colcha|cortina|alfombra|cocina|home_and_garden|decorac|vajilla|colch[oó]n"),
    ("Herramientas, luces y repuestos", r"herramient|ferreter|hardware|tools?\b|repuesto|auto_parts|car_parts|automotriz|led\b|luces|ilumin|el[eé]ctric|motocic|bicic"),
    ("Papelería y libros", r"papeler|librer|stationery|books|escolar"),
    ("Salud y farmacias", r"farmacia|pharmacy|[oó]ptica|optician|dental|dentista|m[eé]dic|health|cl[ií]nica|naturista|suplement|laboratorio"),
    ("Comida y abarrotes", r"restaur|comida|snack|caf[eé]|pastel|panader|food|bebida|licor|supermercado|abarrote|alimenta|convenience|supermarket|pollo|chifa|eatery|bar\b|confectionery|pastry"),
    ("Servicios", r"banco|bank|discoteca|karaoke|club\b|entertainment|cajero|agencia|abogad|professional|service|servicio|hotel|alojam|peluquer|salon|barber|imprenta|courier|env[ií]os|office|oficina|escuela|instituto|educa|iglesia|worship|church|religio|gimnasio|taller|estudio|laundry|travel|radio|consult|lawyer|contab|estacionamiento|parada|government|organiz"),
    ("Importadoras y mayoristas varias", r"import|mayorista|wholesale|distribuidor|warehouse"),
]
GALERIA, VAGO = "Galerías y centros comerciales", ("Sin rubro claro", "Importadoras y mayoristas varias")
NO_TIENDA = {"Servicios", "Salud y farmacias", "Comida y abarrotes"}


def limpio(s):
    """Sin correos ni números largos (teléfonos)."""
    return re.sub(r"\S+@\S+|\+?\d[\d \-]{5,}\d", "", s or "").strip(" .,-·|")


def llave(s):
    s = unicodedata.normalize("NFKD", (s or "").lower()).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-z0-9]+", " ", re.sub(r"['’`]", "", s))
    s = re.sub(r"\b(la paz|bolivia|srl|s r l|tienda|store|oficial|uyustus|huyustus|sucursal|importadora|importaciones|import|de|la|el|los|las|y)\b", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def rubro(*textos):
    t = " ".join(x for x in textos if x).lower()
    return next((n for n, p in RUBROS if re.search(p, t)), "Sin rubro claro")


def galeria(*textos):
    """Nombre de la galería si el texto lo dice: 'Galería Once29 Local PB4' -> 'Once29'."""
    t = " ".join(x for x in textos if x)
    for n in ("Trading Plaza", "UyusMarket", "Open Plaza", "Caparazón Mall", "Universal Center", "Gran Vía"):
        if re.search(n.replace("ó", "[oó]").replace("í", "[ií]").replace(" ", r"\s*"), t, re.I):
            return n
    m = re.search(r"\bgaler[ií]as?\s+(?:comercial(?:es)?\s+)?[\"“”'«]*([^,\"“”'»|·#()\-]+)", t, re.I)
    if not m:
        return None
    n = re.split(r"\b(?:local|piso|planta|of|oficina|n[°º]|nro|tienda|tda|caseta|puesto|stand|calle|av|avenida|c/|esq|subsuelo|1er|2do|primer|segundo|tercer|nivel|n|pb|zona|la paz bolivia)\b|\d+°", m[1], flags=re.I)[0].strip(" .:;")
    return n.title() if 2 < len(n) < 28 and not re.match(r"(?i)de |en |y |frente|comercial", n) else None


def llave_galeria(n):
    n = unicodedata.normalize("NFKD", n.lower()).encode("ascii", "ignore").decode()
    n = re.sub(r"\(.*?\)|\d+|\b(galerias?|centro|comercial|mall|edificio|sr|senor|locales|mezzanine|modulo|galpones|en|o|y|de|uyustus|center)\b", " ", n)
    n = re.sub(r"[^a-z]", "", n)
    return "charana" if "charana" in n else n


def misma_galeria(a, b):
    """'Las Vegas Jyv' es 'Las Vegas', pero 'La Paz' y 'La Paz Charaña' son dos."""
    if a == b:
        return True
    corta, larga = sorted((a, b), key=len)
    return corta != "lapaz" and (len(corta) >= 4 and larga.startswith(corta) or len(corta) >= 6 and SequenceMatcher(None, a, b).ratio() >= .85)


def distancia(lon, lat, tramos):
    r = 1e9
    x, y = lon * KX, lat * KY
    for a, b in tramos:
        ax, ay, dx, dy = a["lon"] * KX, a["lat"] * KY, (b["lon"] - a["lon"]) * KX, (b["lat"] - a["lat"]) * KY
        L = dx * dx + dy * dy
        t = 0 if L == 0 else max(0, min(1, ((x - ax) * dx + (y - ay) * dy) / L))
        r = min(r, math.hypot(x - ax - t * dx, y - ay - t * dy))
    return r


def tramos():
    via = {}
    for w in json.loads((DATOS / "calles.json").read_text())["elements"]:
        g = w["geometry"]
        via.setdefault(w["tags"]["name"], []).extend(s for s in zip(g, g[1:]) if min(s[0]["lat"], s[1]["lat"]) >= SUR)
    return {k: [s for n in v for s in via.get(n, [])] for k, v in CALLES.items()}


def mapa():
    """Calles y comercios de OpenStreetMap, y lugares de Overture (casi todos páginas de Facebook)."""
    import requests, pyarrow.dataset as ds, pyarrow.compute as pc, pyarrow.fs as fs, pyarrow.parquet as pq
    DATOS.mkdir(parents=True, exist_ok=True)
    caja = "(-16.512,-68.160,-16.484,-68.132)"
    pedidos = {"calles": f'way["highway"]["name"~"Uyustus|Calatayud|Buenos Aires"]{caja};out geom;',
               "osm": f'(nwr["shop"]{caja};nwr["amenity"~"marketplace|bank|pharmacy|restaurant"]{caja};nwr["office"]{caja};);out center tags;'}
    for n, q in pedidos.items():
        for i, u in enumerate(ESPEJOS * 3):
            time.sleep(8 * (i > 1))   # los servidores públicos se saturan a ratos
            try:
                r = requests.post(u, data={"data": "[out:json][timeout:50];" + q}, headers={"User-Agent": "catalogo-precios/1.0"}, timeout=60)
                r.raise_for_status()
                r.json()
                (DATOS / f"{n}.json").write_text(r.text)
                break
            except (requests.RequestException, ValueError) as e:
                print(n, u, str(e)[:90])
        else:
            sys.exit(f"{n}: ningún servidor respondió; no se cambia lo ya guardado")
    P = []   # un punto cada 75 m, para el recorrido de Google Maps
    for a, b in (s for v in tramos().values() for s in v):
        k = max(1, int(math.hypot((a["lon"] - b["lon"]) * KX, (a["lat"] - b["lat"]) * KY) / 15))
        for i in range(k + 1):
            y, x = a["lat"] + (b["lat"] - a["lat"]) * i / k, a["lon"] + (b["lon"] - a["lon"]) * i / k
            if all(math.hypot((y - v) * KY, (x - u) * KX) >= 75 for v, u in P):
                P.append((y, x))
    (DATOS / "puntos.json").write_text(json.dumps(P))
    from universo import S3
    v = sorted(x for x in re.findall(r"<Prefix>([^<]+/)</Prefix>", requests.get(S3, params={"list-type": 2, "prefix": "release/", "delimiter": "/"}, timeout=60).text) if x != "release/")[-1]
    extra = {"proxy_options": os.environ["HTTPS_PROXY"]} if os.environ.get("HTTPS_PROXY") else {}
    ca = os.environ.get("SSL_CERT_FILE") or "/root/.ccr/ca-bundle.crt"
    if os.path.exists(ca):
        extra["tls_ca_file_path"] = ca
    d = ds.dataset(f"overturemaps-us-west-2/{v}theme=places/type=place/", filesystem=fs.S3FileSystem(anonymous=True, region="us-west-2", **extra), format="parquet")
    f = pc.field
    b = (f("bbox", "xmin") > -68.155) & (f("bbox", "xmax") < -68.136) & (f("bbox", "ymin") > -16.506) & (f("bbox", "ymax") < -16.489)
    t = d.to_table(columns=["names", "basic_category", "addresses", "websites", "socials", "bbox"], filter=b)
    pq.write_table(t, DATOS / "overture.parquet")
    print("Overture", v, t.num_rows)


def leer():
    """Una fila por aparición: fuente, nombre, categoría, dirección, lon, lat, enlace, nota."""
    F = []
    for l in open(DATOS / "google.jsonl", encoding="utf-8"):
        for x in json.loads(l)["r"]:
            p = [y.strip() for y in x["ficha"].split(" · ") if y.strip(" ·")]
            F.append(dict(fuente="Google Maps", id=x["id"] or x["nombre"], nombre=x["nombre"], cat=p[0] if p else "", dir=p[-1] if len(p) > 1 else "", lon=x["lon"], lat=x["lat"],
                          url=f"https://www.google.com/maps/search/?api=1&query={x['lat']},{x['lon']}" if x["lat"] else None, nota=x["nota"], cerrado=x["cerrado"]))
    for i, x in enumerate(pd.read_parquet(DATOS / "overture.parquet").to_dict("records")):
        a = x["addresses"][0] if x["addresses"] is not None and len(x["addresses"]) else {}
        s = [y for c in ("socials", "websites") if x[c] is not None for y in x[c]]
        F.append(dict(fuente="Facebook" if any("facebook" in y for y in s) else "Overture", id=f"o{i}", nombre=(x["names"] or {}).get("primary"), cat=x["basic_category"] or "", dir=a.get("freeform") or "",
                      lon=x["bbox"]["xmin"], lat=x["bbox"]["ymin"], url=s[0] if s else None, web=next((y for y in s if not re.search(AJENA, y)), None)))
    for x in json.loads((DATOS / "osm.json").read_text())["elements"]:
        t, c = x["tags"], x.get("center", x)
        if t.get("name"):
            F.append(dict(fuente="OpenStreetMap", id=f"m{x['id']}", nombre=t["name"], cat=t.get("shop") if t.get("shop") not in (None, "yes") else t.get("amenity") or t.get("office") or "", dir=" ".join(filter(None, (t.get("addr:street"), t.get("addr:housenumber")))),
                          lon=c["lon"], lat=c["lat"], url=f"https://www.openstreetmap.org/{x['type']}/{x['id']}"))
    d = pd.read_csv(AQUI / "uyustus_leido.csv", dtype=str).fillna("")
    for i, x in enumerate(d.itertuples()):
        F.append(dict(fuente=x.fuente, id=f"d{i}", nombre=x.nombre, cat=x.rubro, dir=", ".join(filter(None, (f"{x.calle} {x.numero}".strip(), x.galeria, x.piso_local))), lon=None, lat=None, url=x.url or None))
    f = pd.DataFrame(F).drop_duplicates(["fuente", "id"])
    for c in ("nombre", "dir", "cat"):
        f[c] = f[c].fillna("").map(limpio)
    calle = f["nombre"].str.contains(r"(?i)^(?:av\.?|avenida|calle)?\s*(?:h?uyustus|calatayud|buenos aires)$")
    return f[f["nombre"].str.len().gt(1) & ~calle].reset_index(drop=True)


def ubicar(f):
    T = tramos()
    for c in T:
        # el punto genérico -16.5,-68.15 es el centro de la ciudad que Facebook pone cuando no hay dirección
        f[c] = [distancia(x, y, T[c]) if x == x and x is not None and not (abs(y + 16.5) < 2e-5 and abs(x + 68.15) < 2e-5) else None for x, y in zip(f["lon"], f["lat"])]
    f["metros"] = f[list(T)].astype(float).min(axis=1)
    cerca = f[list(T)].astype(float).fillna(9e9).idxmin(axis=1).where(f["metros"].notna())
    dice = pd.Series(None, index=f.index, dtype=object)
    for c, p in reversed(DICE.items()):
        dice = dice.mask(f["dir"].str.contains(p, case=False) & (f["metros"].isna() | f["metros"].lt(400)), c)
    f["calle"] = dice.fillna(cerca.where(f["metros"] <= VECINA))
    f["lugar"] = f["metros"].map(lambda m: "Sobre la calle" if m <= SOBRE else "A la vuelta").mask(dice.notna(), "Sobre la calle")
    return f[f["calle"].notna()].copy()


def igual(a, b, m):
    """¿Mismo negocio? Nombre casi igual; si son cortos o genéricos, exige además cercanía."""
    if not a or not b:
        return False
    s = 1.0 if a == b else SequenceMatcher(None, a, b).ratio()
    ta, tb = set(a.split()), set(b.split())
    dentro = min(len(ta), len(tb)) >= 2 and (ta <= tb or tb <= ta)
    return m <= 250 and (s >= .9 or dentro and m <= 120) and min(len(a), len(b)) >= 3


def unir(f):
    f["k"] = f["nombre"].map(llave)
    f = f[f["k"].ne("")].reset_index(drop=True)
    padre = list(range(len(f)))

    def raiz(i):
        while padre[i] != i:
            padre[i] = padre[padre[i]]
            i = padre[i]
        return i
    P = list(zip(f["k"], f["lon"], f["lat"]))
    for i, (a, xa, ya) in enumerate(P):
        for j in range(i):
            b, xb, yb = P[j]
            sin = xa != xa or xb != xb
            if igual(a, b, 0 if sin else math.hypot((xa - xb) * KX, (ya - yb) * KY)):
                padre[raiz(i)] = raiz(j)
    f["grupo"] = [raiz(i) for i in range(len(f))]
    orden = {"Google Maps": 0, "Directorio": 1, "Facebook": 2}
    R = []
    for _, g in f.assign(o=f["fuente"].map(orden).fillna(3)).sort_values("o").groupby("grupo"):
        de = lambda s: next((x for x in g.loc[g["fuente"].eq(s), "url"] if x), None)
        # Google clasifica fino; Facebook grueso: por eso el nombre pesa más que la categoría de Facebook
        ops = [rubro(x) for x in (*g["nombre"][:1], *g.loc[g["fuente"].eq("Google Maps"), "cat"], *g["nombre"], *g["cat"])]
        ops = ops if ops[0] == GALERIA else [x for x in ops if x != GALERIA]
        r = GALERIA if ops[0] == GALERIA else next((x for x in ops[1:] + ops[:1] if x not in VAGO), None) or next((x for x in ops if x != VAGO[0]), VAGO[0])
        if r == "Servicios" and re.search(r"import", g["nombre"].iloc[0], re.I):
            r = VAGO[1]
        dirs = sorted(filter(None, g["dir"]), key=lambda s: (bool(re.match(r"[0-9A-Z]{4}\+", s)), -len(s)))
        n = pd.to_numeric(g["nota"].astype("string").str.replace(",", "."), errors="coerce").max() if "nota" in g else None
        R.append(dict(nombre=g["nombre"].iloc[0], rubro=r, calle=g["calle"].mode()[0], lugar="Sobre la calle" if g["lugar"].eq("Sobre la calle").any() else "A la vuelta",
                      galeria=galeria(*g["dir"], *g["nombre"]), direccion=re.sub(r"^[0-9A-Z]{4}\+[0-9A-Z]{2,3},?\s*", "", dirs[0]) if dirs else None, nota=n,
                      fuentes=", ".join(sorted(g["fuente"].unique())), n_fuentes=g["fuente"].nunique(), importa=bool(re.search(r"import|mayor|wholesale|distribuid", " ".join([*g["nombre"], *g["cat"]]), re.I)),
                      cerrado=bool(g["cerrado"].eq(True).any()), google=de("Google Maps"), facebook=de("Facebook"), otra=next((x for s, x in zip(g["fuente"], g["url"]) if x and s not in ("Google Maps", "Facebook")), None),
                      web=g["web"].dropna().iloc[0] if g["web"].notna().any() else None,
                      lon=g["lon"].dropna().iloc[0] if g["lon"].notna().any() else None, lat=g["lat"].dropna().iloc[0] if g["lat"].notna().any() else None))
    return pd.DataFrame(R)


def faltan(a, b, ambos):
    """Chapman: si dos listas independientes comparten pocos nombres, hay muchos que ninguna vio. (estimado, mínimo, máximo al 95%)."""
    n = (a + 1) * (b + 1) / (ambos + 1) - 1
    e = math.sqrt((a + 1) * (b + 1) * (a - ambos) * (b - ambos) / ((ambos + 1) ** 2 * (ambos + 2)))
    return n, max(a + b - ambos, n - 1.96 * e), n + 1.96 * e


def main():
    f = ubicar(leer())
    t = unir(f)
    t.to_parquet(DATOS / "tiendas.parquet", index=False)
    print(f"{len(f)} apariciones -> {len(t)} negocios; comercio sobre las calles: {(t['lugar'].eq('Sobre la calle') & ~t['rubro'].isin(NO_TIENDA)).sum()}")
    print(t.groupby(["calle", "lugar"]).size().to_string(), "\n", t["rubro"].value_counts().to_string(), "\n", t["fuentes"].value_counts().head(8).to_string(), "\n", t["galeria"].value_counts().head(30).to_string())
    for n, x in (("comercio, sobre las calles", t[t["lugar"].eq("Sobre la calle") & ~t["rubro"].isin(NO_TIENDA)]), ("comercio, con las cuadras vecinas", t[~t["rubro"].isin(NO_TIENDA)])):
        g, o = x["fuentes"].str.contains("Google"), x["fuentes"].str.contains("Facebook")
        print(n, "Google", g.sum(), "Facebook", o.sum(), "ambos", (g & o).sum(), "-> estimado %.0f (%.0f a %.0f)" % faltan(g.sum(), o.sum(), (g & o).sum()))


def prueba():
    assert galeria("Galería Once29 Local PB4, Uyustus 1129") == "Once29" and galeria("frente al Puente Vita, Trading  plaza") == "Trading Plaza" and galeria("Uyustus 721") is None
    assert rubro("Tienda de móviles") == "Celulares y accesorios" and rubro("Tienda de ropa de mujer") == "Ropa y telas" and rubro("bank") == "Servicios" and rubro("") == "Sin rubro claro"
    assert limpio("Tienda X Cel.: 76293771") == "Tienda X Cel.:" and llave("CB Smart Bolivia") == "cb smart"
    assert igual("origins gamer", "origins gamers", 90) and not igual("origins gamer", "origins gamer", 900) and not igual("urban", "lapaz urban", 10)
    m = lambda a, b: misma_galeria(llave_galeria(a), llave_galeria(b))
    assert m("Las Vegas Jyv", 'Galería comercial "LAS VEGAS"') and not m("Galeria Cristal", "Galería Cristian") and m("Aztlan 518", "Galería Aztlan") and not m("Galería La Paz", "La Paz Charaña")
    n, a, b = faltan(100, 80, 20)
    assert round(n) == 389 and a < n < b and faltan(50, 50, 50)[0] == 50
    s = [({"lon": -68.15, "lat": -16.495}, {"lon": -68.14, "lat": -16.495})]
    assert abs(distancia(-68.145, -16.4959, s) - 100) < 1
    print("prueba: bien")


if __name__ == "__main__":
    {"mapa": mapa, "prueba": prueba}.get(sys.argv[1] if len(sys.argv) > 1 else "", main)()
