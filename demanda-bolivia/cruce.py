"""Cruza todas las fuentes por tipo de producto, marca, empresa y departamento.

  python excel.py cruce      arma libros/12_Cruce.xlsx con lo que sale de aquí
  python cruce.py muestra    30 uniones de empresas al azar, para revisar a mano
  python cruce.py prueba
"""
import re
import sys
from collections import Counter, defaultdict
from functools import cache
from pathlib import Path
from urllib.parse import urlsplit

import pandas as pd

import fichas
import tiktok

AQUI = Path(__file__).parent
DATOS = AQUI / "datos"
# Direcciones donde conviven muchos negocios: no dicen quién es
AJENOS = fichas.AJENOS | {"facebook.com", "instagram.com", "tiktok.com", "wa.me", "linktr.ee", "google.com", "youtube.com", "store.link", "api.whatsapp.com", "wa.link", "sites.google.com", "l.facebook.com", "bit.ly", "github.io", "h3r0.link", "nextar.shop", "c21.com.bo"}
# Palabras de rubro o lugar: por sí solas no son el nombre de nadie
SUELTAS = fichas.GENERICAS | set("""BOLIVIA BOLIVIANA IMPORT EXPORT IMPORTACIONES IMPORTADORES GRUPO EMPRESA OFICIAL ONLINE SHOP CELULARES TECNOLOGIA ELECTRONICA ELECTRONIC ELECTRONICS
COMPUTER COMPUTACION TECH SYSTEMS GAMER GAMES HOUSE HOGAR KIDS BABY SPORT SPORTS MOTORS AUTO AUTOS PARTS CAR CENTER MUNDO CASA PLAZA CITY LAPAZ BO SERVICE SERVICIOS MUEBLES JUGUETES
JUGUETERIA PERFUMERIA BELLEZA BEAUTY FASHION DECO DECORACIONES ACCESORIOS NOVEDADES MULTISERVICIOS SOLUCIONES DIGITAL LIBROS FLORES CAFE RESTAURANT HOTEL PC PRINT MEDICA DENTAL PET PETSHOP EQUIPETROL MORALES CROWN""".split())
FUENTES = ["Tienda en línea", "Local a la calle", "Registros y aduana", "TikTok", "Tecnología y seguridad", "Proveedor de afuera"]


def sitio(u):
    if not isinstance(u, str) or not u.strip():
        return None
    s = urlsplit(u if "//" in u else "//" + u).netloc.lower().split(":")[0].removeprefix("www.")
    return s if "." in s and s not in AJENOS else None


def red(u):
    """Cuenta de Facebook, Instagram o TikTok."""
    m = re.search(r"(facebook|instagram|tiktok)\.com/@?([\w.%-]+)", str(u or ""))
    return f"{m[1]}/{m[2].lower().rstrip('.')}" if m and m[2].lower() not in ("profile.php", "pages", "p", "groups", "share", "people", "sharer", "watch") else None


def seco(nombre):
    """El nombre propio, pegado y sin forma legal ni 'Bolivia': 'Toyosa S.A.' y toyosa.com dan 'toyosa'."""
    n = str(nombre)
    if re.fullmatch(r"[\w-]+(\.[\w-]+)+", n) and " " not in n:              # un dominio
        p = [re.sub(r"(?<=.{4})(bolivia|bo|srl|store|shop)$", "", n.lower().split(".")[0].replace("-", ""))]
        q = [p[0].upper()]
    else:
        q = [x for x in fichas.clave(n).split() if x not in ("BOLIVIA", "BOLIVIANA", "DE", "LA", "EL", "LOS", "LAS", "DEL", "Y", "SRL", "SA", "LTDA", "OFICIAL", "BO")]
        p = [x.lower() for x in q]
    t = "".join(p)
    return t if len(t) >= 5 and not all(x in SUELTAS or x.isdigit() for x in q) else None


@cache
def proveedores():
    """proveedores.csv más las marcas de motos y autos que tienen empresa boliviana comprobada."""
    p = pd.read_csv(AQUI / "proveedores.csv", dtype=str)
    ya = {(seco(e), str(m).upper()) for e, m in zip(p["empresa_boliviana"].fillna(""), p["marca"])}
    filas = []
    for r in pd.read_csv(AQUI / "vehiculos_marcas.csv", dtype=str).dropna(subset=["empresa_boliviana", "pais_marca"]).itertuples():
        if r.pais_marca.startswith("Bolivia") or re.search(r"no (nombrada|encontrad|consta)|^Sin comprobar", f"{r.empresa_boliviana} {r.nota}") or str(r.nota).startswith("Sin comprobar"):
            continue
        for e in re.sub(r"\([^)]*\)", "", r.empresa_boliviana).split(" / "):
            for m in re.sub(r"\([^)]*\)", "", r.marca).split(" / "):
                if (seco(e), m.strip().upper()) not in ya:
                    filas.append(dict(proveedor=m.strip(), pais_proveedor=re.sub(r" \(.*", "", r.pais_marca), empresa_boliviana=e.strip(), rubro={"Moto": "Motocicletas", "Auto": "Autos"}[r.que], marca=m.strip(),
                                      tipo_vinculo="representante declarado", fecha_dato=r.fecha_dato, prueba=r.prueba, url=r.url, fuente=urlsplit(r.url).netloc.removeprefix("www."), pais_supuesto="sí"))
    return pd.concat([p, pd.DataFrame(filas)], ignore_index=True)


def partes():
    """Cada aparición de una empresa en una fuente: nombre, fuente, llaves y lo que se sabe de ella ahí."""
    d = pd.read_parquet(DATOS / "catalogo.parquet", columns=["tienda", "empresa"]).groupby("empresa").agg(n=("tienda", "size"), t=("tienda", "first"))
    tiendas = pd.read_csv(AQUI / "tiendas.csv").set_index("tienda")["url"].map(sitio)
    for e, r in d.iterrows():
        yield dict(nombre=e, fuente="Tienda en línea", sitio=sitio(e) or tiendas.get(r.t), productos=r.n)
    f = pd.read_parquet(DATOS / "fichas_empresas.parquet")
    redes = pd.read_parquet(DATOS / "redes" / "negocios.parquet")
    redes = redes[redes["nombre"].notna()].assign(k=lambda x: x["nombre"].map(fichas.clave), r=lambda x: x["red"] + "/" + x["cuenta"].astype(str).str.lower())
    redes = redes.groupby("k")["r"].agg(set)
    for r in f[f["pais"] == "BO"].itertuples():
        otras = [x for x in r.fuentes if x != "Overture comercios"]
        if "Overture comercios" in r.fuentes:
            yield dict(nombre=r.empresa, fuente="Local a la calle", local="Mapa", sitio=sitio(r.sitio), redes=redes.get(r.clave, set()), ficha=r.clave)
        if otras:
            yield dict(nombre=r.empresa, fuente="Registros y aduana", sitio=sitio(r.sitio), ficha=r.clave, registros=", ".join(otras))
    c = pd.read_csv(AQUI / "tiktok_cuentas.csv", keep_default_na=False)
    leidas = pd.DataFrame(tiktok.leer("cuentas.jsonl")).sort_values("momento").drop_duplicates("cuenta", keep="last").set_index("cuenta")["seguidores"].dropna()
    for r in c[c["cuenta"].isin(leidas.index)].itertuples():
        yield dict(nombre=r.empresa, fuente="TikTok", sitio=sitio(r.empresa), redes={"tiktok/" + r.cuenta.lower()}, cuenta=r.cuenta, seguidores=leidas[r.cuenta], ciudad=r.ciudad, area=r.rubro.capitalize())
    for z, n in (("uyustus", "Uyustus"), ("eloysalmon", "Eloy Salmón")):
        t = pd.read_parquet(DATOS / z / "tiendas.parquet")
        for r in t[~t["cerrado"].fillna(False).astype(bool)].itertuples():
            yield dict(nombre=r.nombre, fuente="Local a la calle", local=n, sitio=sitio(r.web), redes={red(r.facebook)} - {None}, rubro=r.rubro, ciudad="La Paz")
    for r in pd.read_csv(AQUI / "competidores.csv").itertuples():
        yield dict(nombre=r.empresa, fuente="Tecnología y seguridad", sitio=sitio(r.dominio), redes={red(r.red_social)} - {None}, representa=r.representa if isinstance(r.representa, str) else None, ciudad=r.ciudades if isinstance(r.ciudades, str) else None, area=r.areas.capitalize() if isinstance(r.areas, str) else None)
    p = proveedores().dropna(subset=["empresa_boliviana"])
    for e, g in p.groupby("empresa_boliviana"):
        yield dict(nombre=e, fuente="Proveedor de afuera", proveedores=sorted(set(g["proveedor"].dropna())), area="; ".join(dict.fromkeys(g["rubro"].dropna())), marcas={m.strip() for x in g["marca"].dropna() for m in re.split(r"[;,]", re.sub(r"\([^)]*\)", "", x)) if m.strip()})


def unir(P):
    """Junta las apariciones que comparten página, cuenta de red social o nombre propio."""
    padre = list(range(len(P)))

    def raiz(i):
        while padre[i] != i:
            padre[i] = padre[padre[i]]
            i = padre[i]
        return i

    duenos = defaultdict(list)
    for i, p in enumerate(P):
        s = seco(p["nombre"])
        for k, como in [(("p", p.get("sitio")), "página"), (("f", p.get("ficha")), "nombre"), (("n", s), "nombre"), *((("r", x), "red social") for x in p.get("redes") or ())]:
            if k[1]:
                duenos[k].append((i, como))
    por = defaultdict(set)
    for k, g in duenos.items():
        if k[0] != "n" and len({seco(P[i]["nombre"]) or P[i]["nombre"] for i, _ in g}) > 4:      # un directorio, no una empresa
            continue
        for i, como in g[1:]:
            padre[raiz(i)] = raiz(g[0][0])
        if len(g) > 1:
            por[g[0][0]].add(g[0][1])
    grupos, como = defaultdict(list), defaultdict(set)
    for i, p in enumerate(P):
        grupos[raiz(i)].append(p)
    for i, c in por.items():
        como[raiz(i)] |= c
    return [(g, como[r]) for r, g in grupos.items()]


def resumen(g, como):
    """Lo que se sabe de una empresa, juntando sus apariciones."""
    # el nombre que más se repite, y si hay varios el que no es una dirección web
    c = Counter(seco(p["nombre"]) for p in g)
    nombres = sorted((p["nombre"] for p in g), key=lambda x: (sitio(x) is not None, -c[seco(x)], len(x)))
    una = lambda k: next((p[k] for p in g if p.get(k) not in (None, "", 0) and p[k] == p[k]), None)
    trae = {m for p in g for m in p.get("marcas") or ()} | {m.strip() for m in re.split(r"[;,]", re.sub(r"\([^)]*\)|(empresa|marca):", "", una("representa") or "")) if m.strip()}
    return dict(empresa=nombres[0], fuentes=[f for f in FUENTES if f in {p["fuente"] for p in g}], como=", ".join(sorted(como)), nombres=sorted({p["nombre"] for p in g}),
                          productos=sum(p.get("productos") or 0 for p in g) or None, sitio=una("sitio"), cuenta=una("cuenta"), seguidores=una("seguidores"), rubro=una("rubro"), ciudad=una("ciudad"),
                          local=[x for x in ("Mapa", "Uyustus", "Eloy Salmón") if x in {p.get("local") for p in g}], ficha=una("ficha"), registros=una("registros"), representa=una("representa"), proveedores=sorted({x for p in g for x in p.get("proveedores") or ()}), veces=len(g),
                trae=sorted({m.upper(): m for m in sorted(trae)}.values(), key=str.upper), redes=sorted({x for p in g for x in p.get("redes") or ()}), area=una("area"), n=len({p["fuente"] for p in g}))


@cache
def grupos():
    """Todas las empresas de todas las fuentes, ya unidas: (apariciones, resumen)."""
    return [(g, resumen(g, c)) for g, c in unir(list(partes()))]


def empresas():
    """Una fila por empresa que aparece en dos o más fuentes."""
    return pd.DataFrame([r for _, r in grupos() if r["n"] > 1]).assign(n=lambda d: d["fuentes"].map(len)).sort_values(["n", "productos"], ascending=False).reset_index(drop=True)


@cache
def _llaves():
    """De cada llave a su empresa. Una llave que cae en dos empresas distintas no sirve."""
    de = defaultdict(set)
    for i, (g, _) in enumerate(grupos()):
        for p in g:
            for k in (("sitio", p.get("sitio")), ("cuenta", str(p.get("cuenta") or "").lower()), ("ficha", p.get("ficha")), ("propio", seco(p["nombre"])), ("nombre", str(p["nombre"]).strip().lower()), *(("red", x) for x in p.get("redes") or ())):
                if k[1]:
                    de[k].add(i)
    return {k: next(iter(v)) for k, v in de.items() if len(v) == 1}


def buscar(nombre=None, web=None, cuenta=None, ficha=None, facebook=None):
    """La empresa que tiene esa página, cuenta, red o nombre, o None."""
    for k in (("ficha", ficha), ("cuenta", str(cuenta or "").lower()), ("sitio", sitio(web)), ("red", red(facebook)), ("nombre", str(nombre or "").strip().lower()), ("propio", seco(nombre) if nombre else None)):
        if k[1] and k in _llaves():
            return grupos()[_llaves()[k]][1]


# Columnas que se agregan en los demás libros con lo que saben las otras fuentes
OTRAS = dict(en=("También aparece en", 44, "", "C"), productos=("Productos leídos en su tienda en línea", 11, "n", "C"), seguidores=("Seguidores en TikTok", 11, "n", "L"),
             trae=("Marcas que trae o representa", 44, "", "L"), proveedores=("Proveedores de afuera", 44, "", "L"))


def corta(x, k=10):
    return ", ".join(x[:k]) + (f" y {len(x) - k} más" if len(x) > k else "") if x else None


def otras(r, salvo, *campos):
    """Los valores de esas columnas para la empresa r. `salvo` es la fuente del propio libro."""
    if r is None:
        return [None] * len(campos)
    en = [x for f in r["fuentes"] for x in (r["local"] if f == "Local a la calle" else [f + f" ({r['registros']})" if f == "Registros y aduana" else f]) if x not in salvo]
    v = dict(en=", ".join(en) or None, productos=r["productos"], seguidores=r["seguidores"], trae=corta(r["trae"]), proveedores=corta(r["proveedores"]))
    return [v[c] for c in campos]


# Tipo de producto común: (nombre, tipos de tiktok.py, rubros de buscador.py, códigos de aduana, rubros de uyustus.py, proveedores)
TIPOS = [
    ("Celulares", ["Celulares"], ["Celulares"], "851713 851714", ["Celulares y accesorios"], r"celular|smartphone|xiaomi|samsung"),
    ("Consolas y juegos", ["Consolas y juegos"], ["Consolas de videojuegos"], "950450", [], r"consola|videojuego"),
    ("Audio", ["Audio"], ["Audífonos", "Parlantes"], "8518", [], r"\baudio|parlante"),
    ("Computadoras y sus partes", ["Computadoras y tabletas"], ["Laptops y tabletas", "Monitores", "Teclados y mouse", "Discos y memorias", "Impresoras"], "8471 852852 844331 844332 852351 852352", ["Computación"], r"comput|tecnolog[ií]a"),
    ("Televisores", ["Televisores y decodificadores"], ["Televisores"], "852872", [], r"televis"),
    ("Cámaras y seguridad", ["Cámaras y seguridad"], ["Cámaras de seguridad", "Alarmas y detectores"], "852581 852582 852583 852589 852190 853110", ["Electrónica, audio y seguridad"], r"seguridad|cctv|c[aá]maras"),
    ("Relojes", ["Relojes inteligentes y relojes"], ["Relojes"], "9101 9102", ["Bolsos, relojes y bisutería"], r"reloj"),
    ("Electrodomésticos", ["Electrodomésticos"], ["Refrigeradores", "Lavadoras y secadoras", "Cocinas y hornos", "Licuadoras y batidoras"], "8418 8450 845121 732111 851660 851650 8509", ["Electrodomésticos"], r"electrodom"),
    ("Aire acondicionado y ventiladores", ["Ventiladores y clima"], ["Aire acondicionado"], "8415 841451", [], r"aire acond|climatiz"),
    ("Calzado", ["Calzado"], ["Zapatos y zapatillas"], "6401 6402 6403 6404 6405", ["Calzado"], r"calzado"),
    ("Ropa", ["Ropa y accesorios"], ["Ropa"], "61 62", ["Ropa y telas"], r"\bropa|textil|confecc"),
    ("Belleza y perfumes", ["Belleza y perfumes"], ["Perfumes", "Maquillaje y cremas"], "3303 3304", ["Cosméticos y perfumes"], r"perfum|cosm[eé]t|cuidado personal|belleza"),
    ("Juguetes, montables y bicicletas", ["Juguetes", "Montables y bicicletas"], ["Juguetes", "Bicicletas"], "9503 8712", ["Juguetes, regalos y cotillón"], r"juguet|biciclet"),
    ("Coches y cosas de bebé", ["Bebés"], [], "8715", ["Bebés y niños"], r"beb[eé]"),
    ("Motos", ["Motos y vehículos eléctricos"], [], "8711", [], r"\bmotos?\b|motocic"),
    ("Autos eléctricos e híbridos", ["Autos eléctricos e híbridos"], [], "870340 870350 870360 870370 870380", [], r"^autos\b|automotriz|veh[ií]culos"),
    ("Autos a gasolina o diésel", ["Autos y camionetas"], [], "870321 870322 870323 870324 870331 870332 870333 870390", [], r"^autos\b|automotriz|veh[ií]culos"),
    ("Repuestos, llantas y filtros", ["Repuestos y accesorios de auto"], ["Llantas", "Rodamientos", "Filtros de motor"], "8708 4011 8482 842123 842131", ["Herramientas, luces y repuestos"], r"llantas|neum[aá]tic|autopart|repuest"),
    ("Herramientas", ["Herramientas y construcción"], ["Herramientas eléctricas", "Herramientas de mano", "Bombas de agua"], "8467 8202 8203 8204 8205 8413", [], r"herramient"),
    ("Energía e iluminación", ["Energía e iluminación"], ["Focos y lámparas", "UPS, inversores y fuentes"], "8539 9405 854143 850440", [], r"energ[ií]a|solar|ilumin"),
    ("Muebles y colchones", ["Muebles y colchones"], ["Muebles"], "9401 9403 9404", ["Hogar, bazar y muebles"], r"mueble|colch"),
    ("Ollas, cubiertos y vajilla", ["Hogar y cocina"], ["Ollas y menaje de metal", "Cubiertos y cuchillos"], "7323 7615 8211 8215 6911 6912 7013", [], r"hogar|menaje"),
    ("Libros y útiles", ["Libros y útiles"], ["Libros", "Lapiceros, lápices y marcadores"], "4901 9608 9609 4820", ["Papelería y libros"], r"libro|papel|escritorio"),
    ("Mascotas y campo", ["Campo y mascotas"], ["Alimento para mascotas"], "2309", [], r"mascota"),
]


def precio_en_un_ano():
    """Cuánto cambió en un año el precio del mismo producto, por rubro: promedio sin contar cambios locos."""
    import duckdb
    from buscador import rubro
    from catalogo import normal
    fin = pd.Period(duckdb.sql(f"select max(mes) from '{DATOS}/historial_precios.parquet'").fetchall()[0][0]) - 1        # el último mes completo
    m = duckdb.sql(f"""with t as (select tienda, id, mes, precio, nombre from '{DATOS}/historial_precios.parquet')
        select a.nombre, b.precio / a.precio - 1 cambio, a.mes from t a join t b using (tienda, id)
        where a.mes = '{fin - 12}' and b.mes = '{fin}' and a.precio > 0""").df()
    m["rubro"] = [rubro(normal(n)) for n in m["nombre"]]
    return m.dropna(subset=["rubro"])


def tipos(d):
    """d es el catálogo de buscador.cargar(). Una fila por tipo de producto con lo que dice cada fuente."""
    import duckdb
    from buscador import RUBROS
    ine = f"'{DATOS}/importaciones/ine_*.parquet'"
    fin = duckdb.sql(f"select max(make_date(gestion, mes, 1)) from {ine}").fetchall()[0][0]
    indice = {n: i for i, (n, *_) in enumerate(RUBROS)}
    d = d.assign(r=pd.to_numeric(d["rubro"]))
    pre = precio_en_un_ano()
    pre["rubro"] = pd.to_numeric(pre["rubro"])
    v = pd.read_excel(AQUI / "libros" / "11_TikTok.xlsx", sheet_name="Videos")
    v["gmil"] = 1000 * v["Guardados"] / v["Vistas"].where(v["Vistas"] >= 200)
    z = pd.concat([pd.read_parquet(DATOS / x / "tiendas.parquet") for x in ("uyustus", "eloysalmon")])
    z = z[~z["cerrado"].fillna(False).astype(bool)].drop_duplicates(["nombre", "lon", "lat"])
    p = proveedores().dropna(subset=["proveedor", "empresa_boliviana"])
    filas = []
    for nombre, tk, rubros, codigos, zona, prov in TIPOS:
        donde = " or ".join(f"starts_with(nandina, '{c}')" for c in codigos.split())
        q = duckdb.execute(f"""select sum(fro) filter (f > ?::date - interval 12 month) a, sum(fro) filter (f <= ?::date - interval 12 month and f > ?::date - interval 24 month) b,
            sum(fro) filter (f > ?::date - interval 3 month) c, sum(fro) filter (f <= ?::date - interval 12 month and f > ?::date - interval 15 month) e,
            sum(kilos) filter (f > ?::date - interval 12 month) ka, sum(kilos) filter (f <= ?::date - interval 12 month and f > ?::date - interval 24 month) kb
            from (select *, make_date(gestion, mes, 1) f from {ine}) where {donde}""", [fin] * 9).fetchone()
        pais = duckdb.execute(f"select despai, sum(fro) u from {ine} where ({donde}) and make_date(gestion, mes, 1) > ?::date - interval 12 month group by 1 order by 2 desc limit 1", [fin]).fetchone()
        x, y, w = d[d["r"].isin([indice[r] for r in rubros])], v[v["Tipo de producto"].isin(tk)], pre[pre["rubro"].isin([indice[r] for r in rubros])]
        filas.append(dict(tipo=nombre, codigos=codigos, imp=q[0], imp_antes=q[1], tri=q[2], tri_antes=q[3], kilos=q[4], kilos_antes=q[5], pais=pais[0].title(), parte=pais[1] / q[0],
                          tiendas=x["empresa"].nunique() or None, productos=len(x) or None, bs=x["bs"].median(), sube=w["cambio"].clip(-.5, 1).mean() if len(w) >= 20 else None, medidos=len(w),
                          con_venta=x.loc[x["piso"].notna(), "empresa"].nunique() or None, piso=x["piso"].sum() or None, venta=(x["piso"] * x["bs"])[x["disponible"].ne(False).fillna(True)].sum() or None,
                          videos=len(y), tk=y["Tienda"].nunique(), vistas=y["Vistas"].median(), guarda=y["gmil"].median(), calle=int(z["rubro"].isin(zona).sum()) or None,
                          prov=p.loc[(p["rubro"].fillna("") + " ").str.contains(prov, case=False), "proveedor"].nunique() or None))
    return pd.DataFrame(filas), fin


def llave_marca(x):
    import marcas
    y = marcas.normal(str(x)).strip()
    return marcas.ALIAS.get(y, y).upper()


@cache
def quien_trae():
    """Por marca: empresas bolivianas que dicen traerla o representarla, y proveedores de afuera."""
    k = llave_marca
    trae, afuera = defaultdict(set), defaultdict(set)
    for r in pd.read_csv(AQUI / "competidores.csv").dropna(subset=["representa"]).itertuples():
        for x in re.split(r"[;,/]", re.sub(r"\([^)]*\)", "", r.representa)):
            if (b := k(re.sub(r"^\s*(empresa|marca):", "", x))):
                trae[b].add(r.empresa)
    for r in proveedores().dropna(subset=["marca"]).itertuples():
        for x in re.split(r"[;,/]", r.marca):
            b = k(x)
            if isinstance(r.empresa_boliviana, str):
                trae[b].add(r.empresa_boliviana)
            if isinstance(r.proveedor, str) and k(r.proveedor) != b:
                afuera[b].add(r.proveedor)
    return trae, afuera


def marcas_cruzadas():
    """Una fila por marca que aparece en dos o más fuentes. Lee los libros 6 y 11, para que las cifras sean las mismas."""
    L = AQUI / "libros"
    m = pd.read_excel(L / "6_Marcas.xlsx", sheet_name="Marcas", keep_default_na=False, na_values=[""]).set_index("Marca")
    t = pd.read_excel(L / "11_TikTok.xlsx", sheet_name="Marcas", keep_default_na=False, na_values=[""]).set_index("Marca")
    k, (trae, afuera) = llave_marca, quien_trae()
    s = pd.read_parquet(DATOS / "empresas" / "senapi_marcas.parquet")
    pide = {k(r.marca): r.titular for r in s.itertuples() if len(k(r.marca)) > 3 and k(r.marca) in k(r.titular)}      # la pide su propio dueño
    d = m.join(t[["Tiendas que la muestran", "Vistas del video del medio", "Videos"]], how="outer")
    d["País de la marca"] = d["País de la marca"].fillna(t["País de la marca"])
    d["trae"], d["afuera"], d["pide"] = ([v.get(i) for i in d.index] for v in (trae, afuera, pide))
    cols = {"Tiendas que la venden": "Tiendas en línea", "Tiendas que la muestran": "TikTok", "Equipos con permiso vigente de la ATT": "Permisos ATT", "trae": "Quién la trae", "pide": "Registro de marca"}
    d["fuentes"] = [[n for c, n in cols.items() if v[c] is not None and v[c] == v[c]] for v in d.to_dict("records")]
    d["n"] = d["fuentes"].map(len)
    return d[(d["n"] > 1) | (d["Tiendas que la venden"].ge(8) & d["Tipo"].eq("Importada"))].sort_values(["n", "Tiendas que la venden"], ascending=False)


DEPTO = [("Santa Cruz", r"santa cruz|montero|warnes|pail[oó]n|la guardia|cotoca|sat[eé]lite|san ignacio|cuatro ca"), ("La Paz", r"la paz|el alto|caranavi|coroico|viacha"), ("Cochabamba", r"cochabamba|quillacollo|sacaba|cercado"),
         ("Chuquisaca", r"sucre|chuquisaca"), ("Oruro", r"oruro"), ("Potosí", r"potos[ií]|uyuni|villaz[oó]n"), ("Tarija", r"tarija|yacuiba|bermejo"), ("Beni", r"\bbeni\b|trinidad|riberalta"), ("Pando", r"pando|cobija")]


def deptos(x):
    return [d for d, r in DEPTO if re.search(r, str(x or "").lower())]


def departamentos():
    b = pd.read_excel(AQUI / "libros" / "4_Empresas.xlsx", sheet_name="Comercios por municipio")
    d = b.groupby("Departamento").sum(numeric_only=True)
    a_depto = dict(zip(b["Municipio"], b["Departamento"]))
    e = pd.read_excel(AQUI / "libros" / "4_Empresas.xlsx", sheet_name="Empresas", usecols=["Municipio o departamento", "Productos en su tienda en línea"]).dropna()
    linea = Counter(next((a_depto[x] for x in re.split(r"[;,] ?", str(m)) if x in a_depto), None) or next(iter(deptos(m)), None) for m in e["Municipio o departamento"])
    t = pd.read_excel(AQUI / "libros" / "11_TikTok.xlsx", sheet_name="Tiendas")
    tk = Counter(x for c in t["Ciudad"].dropna() for x in deptos(c))
    emp = pd.read_parquet(DATOS / "senales" / "empleo.parquet")
    em = Counter(x for c in emp["departamento"].fillna("") for x in deptos(c)[:1])
    bus = pd.read_parquet(DATOS / "transporte" / "salidas.parquet")
    sale = Counter(x for c in bus.loc[bus["nacional"], "origen"] for x in deptos(c)[:1])
    cel = pd.read_csv(DATOS / "mercado" / "celulares_audifonos_departamento_2026.csv").set_index("departamento")
    meta = pd.read_csv(AQUI / "publicos_meta.csv").query("interes == 'todos'").set_index("lugar")["personas_desde"]
    import vehiculos
    r, h = vehiculos.registrados(), vehiculos.hogares().groupby("departamento")[["hogares", "con_moto"]].sum()
    motos = r[(r["clase"] == "moto") & (r["anio"] == r["anio"].max())].groupby("departamento")["n"].sum()
    for n, v in (("motos", motos), ("conmoto", h["con_moto"] / h["hogares"]), ("linea", linea), ("tiktok", tk), ("empleo", em), ("buses", sale), *((k, cel[k].round(-3)) for k in ("cel_bajo", "cel_central", "cel_alto")), ("meta", meta)):
        d[n] = [v.get(i) for i in d.index]
    return d.sort_values("Personas (censo)", ascending=False)


def coinciden(t, m):
    """¿Dos fuentes ordenan igual las cosas? Correlación de orden: 1 es igual, 0 nada que ver, -1 al revés."""
    from scipy.stats import spearmanr
    t = t.assign(crece=t["imp"] / t["imp_antes"], crece3=t["tri"] / t["tri_antes"]).query("videos >= 15")
    pares = [("Tipos de producto", "Vistas en TikTok", "Cuánto creció la importación en un año", t["vistas"], t["crece"]),
             ("Tipos de producto", "Vistas en TikTok", "Cuánto creció la importación en los últimos 3 meses", t["vistas"], t["crece3"]),
             ("Tipos de producto", "Guardados en TikTok", "Cuánto creció la importación en un año", t["guarda"], t["crece"]),
             ("Tipos de producto", "Vistas en TikTok", "Cuánto se importa", t["vistas"], t["imp"]),
             ("Tipos de producto", "Tiendas en línea que lo venden", "Cuánto se importa", t["tiendas"], t["imp"]),
             ("Tipos de producto", "Tiendas que lo muestran en TikTok", "Tiendas en línea que lo venden", t["tk"], t["tiendas"]),
             ("Tipos de producto", "Tiendas que lo muestran en TikTok", "Tiendas en Uyustus y Eloy Salmón", t["tk"], t["calle"]),
             ("Marcas", "Tiendas en línea que la venden", "Tiendas que la muestran en TikTok", m["Tiendas que la venden"], m["Tiendas que la muestran"]),
             ("Marcas", "Tiendas en línea que la venden", "Equipos con permiso de la ATT", m["Tiendas que la venden"], m["Equipos con permiso vigente de la ATT"]),
             ("Marcas", "Tiendas en línea que la venden", "Unidades vendidas, mínimo", m["Tiendas que la venden"], m["Vendidos, mínimo"]),
             ("Marcas", "Tiendas que la muestran en TikTok", "Unidades vendidas, mínimo", m["Tiendas que la muestran"], m["Vendidos, mínimo"])]
    for que, a, b, x, y in pares:
        z = pd.concat([x, y], axis=1).astype(float).dropna()
        r, p = spearmanr(z.iloc[:, 0], z.iloc[:, 1])
        yield [que, a, b, len(z), r, p, "No se puede afirmar" if p >= .05 else "Coinciden" if r >= .5 else "Coinciden algo" if r > 0 else "Van al revés"]


def prueba():
    assert seco("Toyosa S.A.") == seco("toyosa.com.bo") == "toyosa" and seco("Dunamis Bolivia") == seco("dunamisbolivia.com") == "dunamis"
    assert seco("Importadora Bolivia") is None and seco("Farmacia") is None
    assert sitio("https://www.Hupi.com.bo/x") == "hupi.com.bo" and sitio("https://www.facebook.com/x") is None and red("https://www.facebook.com/AbC") == "facebook/abc"
    g = unir([dict(nombre="Casa Luna", fuente="A", redes={"facebook/1"}), dict(nombre="Otra cosa", fuente="B", redes={"facebook/1"}), dict(nombre="Ferreteria", fuente="A"), dict(nombre="Ferreteria", fuente="B")])
    assert sorted(len(x) for x, _ in g) == [1, 1, 2]                    # una palabra de rubro no une
    assert deptos("Santa Cruz y La Paz") == ["Santa Cruz", "La Paz"]
    from buscador import RUBROS
    assert not {r for x in TIPOS for r in x[2]} - {n for n, *_ in RUBROS} and not {k for x in TIPOS for k in x[1]} - {n for n, _ in tiktok.PRODUCTOS} - set(tiktok.AUTOS) and not {z for x in TIPOS for z in x[4]} - {n for n, _ in __import__("uyustus").RUBROS}
    c = [x for t in TIPOS for x in t[3].split()]
    assert not [(a, b) for a in c for b in c if a != b and a.startswith(b)] and len(c) == len(set(c))      # ningún código de aduana se cuenta dos veces
    p = proveedores()
    assert {"BYD", "Geely"} <= set(p["marca"]) and not p.duplicated(["proveedor", "empresa_boliviana", "marca", "url", "prueba"]).any()
    r = buscar(nombre="Digicorp")
    assert r and r["productos"] > 5000 and "Tienda en línea" not in otras(r, ["Tienda en línea"], "en")[0]
    assert buscar(nombre="Farmacia") is None or seco("Farmacia") is None
    print("prueba: bien")


if __name__ == "__main__":
    if sys.argv[1:] == ["prueba"]:
        prueba()
    else:
        e = empresas()
        print(len(e), Counter(e["n"]), Counter(e["como"]))
        for r in e.sample(30, random_state=7).itertuples():
            print(r.como, "|", " || ".join(r.nombres), "|", ", ".join(r.fuentes))
