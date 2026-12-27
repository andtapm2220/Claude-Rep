"""Qué productos llaman la atención en TikTok, tienda por tienda. Sin cuenta y gratis.

  python tiktok.py              lee las cuentas de tiktok_cuentas.csv: seguidores y vistas de cada video, y la ficha de los nuevos
  python tiktok.py boliviamarsrl galerialapaz    solo esas
  python tiktok.py prueba       prueba corta, sin internet

TikTok entrega por cuenta de 9 a 13 videos en su vista para incrustar (/embed/@cuenta), y en la página de cada video los me gusta,
comentarios, compartidos, guardados y el texto escrito encima, donde suele estar el precio. Cada lectura se agrega a datos/tiktok/,
así que al repetirla se ve cuánto creció cada video. Se puede cortar: retoma con los que falten.
Lee una cuenta cada 8 segundos y videos entre medio; si TikTok pide ir más despacio (429) espera, y si insiste se detiene. No guarda teléfonos, correos, comentarios ni a quién se nombra.
"""
import csv
import datetime as dt
import heapq
import json
import re
import sys
import time
import unicodedata
from collections import Counter
from pathlib import Path

import requests

AQUI = Path(__file__).parent
DATOS = AQUI / "datos" / "tiktok"
CABECERA = {"User-Agent": "Mozilla/5.0 (compatible; catalogo-precios/1.0)"}
PAUSA, PAUSA_CUENTA, ESPERA = 2.0, 8.0, 25.0      # segundos entre videos, entre cuentas, y cuando TikTok responde 429
NUMERO = r"\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?"
PRECIO = re.compile(rf"(?i)(?:(?<![a-z])(?:bs|bob)\.?\s*:?\s*({NUMERO})(?![\d%])|(?<![\d.,])({NUMERO})\s*(?:\.-)?\s*(?:bs|bolivianos|bob)\b)")


def limpio(s):
    """Sin correos, teléfonos ni gente nombrada (la cuenta o el nombre que sigue a la @). Los precios quedan."""
    s = unicodedata.normalize("NFKC", s or "")       # las letras "de fantasía" pasan a letras normales
    s = re.sub(r"\S+@\S+\.\w+|(?<!\w)@[^\s,;:]*(?: [A-ZÁÉÍÓÚÑ][\w.]*){0,3}", " ", s)
    s = re.sub(r"(?:\+?591[ .-]?)?(?<!\d)[67]\d{2}[ .-]?\d{2}[ .-]?\d{3}(?!\d)|(?<!\d)[67]\d{3}[ .-]?\d{4}(?!\d)|(?<!\d)[67](?:[ ._-]{0,3}\d){7}(?!\d)|(?<!\d)\d(?:[ ._-]{1,3}\d){6,}(?!\d)|\d{8,}|\+\d[\d .-]{7,}\d|(?<!\d)[234][ -]?\d{6}(?!\d)", " ", s)
    s = re.sub(r"(?:https?://)?wa\.me/\S*", " ", s)
    return re.sub(r"[ \t]+", " ", s).strip()


def sin_gente(v):
    """El texto de la ficha dice con exactitud qué tramos nombran a alguien."""
    d = v.get("desc") or ""
    u = d.encode("utf-16-le")                        # las posiciones vienen contadas en unidades de 16 bits
    for t in sorted(v.get("textExtra") or [], key=lambda t: -t.get("start", 0)):
        if t.get("userUniqueId") or t.get("userId"):
            u = u[:2 * t["start"]] + " ".encode("utf-16-le") + u[2 * t["end"]:]
    return limpio(u.decode("utf-16-le", "ignore"))


def normal(t):
    """Minúsculas, sin acentos ni signos. No es la de catalogo.py, que quita 'de' y junta números con unidades."""
    return " ".join(re.findall(r"[a-z0-9]+", unicodedata.normalize("NFKD", t.lower()).encode("ascii", "ignore").decode()))


def numero(x):
    x = re.sub(r"[.,](?=\d{3}(?:\D|$))", "", x)      # separador de miles
    return float(x.replace(",", "."))


def precios(*textos):
    """Precios en bolivianos que dice el video, en orden y sin repetir. No cuentan los vales, los ahorros, los puntos ni lo que se paga al mes."""
    v = []
    for t in textos:
        for m in PRECIO.finditer(t or ""):
            if not re.search(r"(?i)(?:\bhasta|vales?|vouchers?|ahorr\w*|punto\w* =|gift card.{0,8}|premio\w*|sorte\w*)(?: (?:de|por|hasta))*\s*$", t[:m.start()]) and not re.match(r"(?i)\s*(?:al mes|mensual|en vales|de descuento|/ ?wp?)", t[m.end():]):
                v.append(numero(m[1] or m[2]))
    return list(dict.fromkeys(p for p in v if 2 <= p <= 300000))


def incrustado(html, clave):
    m = re.search(rf'id="{clave}"[^>]*>(.*?)</script>', html, re.S)
    return json.loads(m[1]) if m else None


def cuenta(html):
    """Datos de la cuenta y sus videos: ({...}, [(id, texto, vistas)])."""
    d = incrustado(html, "__FRONTITY_CONNECT_STATE__")
    d = next((v for k, v in d["source"]["data"].items() if k.startswith("/embed/@")), {}) if d else {}
    u = d.get("userInfo") or {}
    if not u.get("uniqueId"):
        return None, []
    return (dict(nombre=limpio(u.get("nickname")), seguidores=u.get("followerCount"), megusta=u.get("heartCount"), verificada=u.get("verified")),
            [(v["id"], limpio(v.get("desc")), v.get("playCount")) for v in d.get("videoList") or [] if not v.get("privateItem")])


def ficha(html):
    d = incrustado(html, "__UNIVERSAL_DATA_FOR_REHYDRATION__")
    v = (((d or {}).get("__DEFAULT_SCOPE__", {}).get("webapp.video-detail") or {}).get("itemInfo") or {}).get("itemStruct")
    if not v:
        return None
    n = lambda k: int(v["stats"].get(k) or 0)
    return dict(desc=sin_gente(v), encima=limpio(" / ".join(t.replace("\n", " ") for s in v.get("stickersOnItem") or [] for t in s.get("stickerText") or [])),
                vistas=n("playCount"), megusta=n("diggCount"), comentarios=n("commentCount"), compartidos=n("shareCount"), guardados=n("collectCount"),
                segundos=(v.get("video") or {}).get("duration"), anuncio=bool(v.get("isAd")), pais=v.get("locationCreated"), temas=v.get("diversificationLabels") or [],
                videos_cuenta=(v.get("authorStats") or {}).get("videoCount"))


def fecha(i):
    return dt.datetime.fromtimestamp(int(i) >> 32, dt.timezone.utc)      # el número del video lleva su hora de publicación


def leer(nombre):
    f = DATOS / nombre
    return [json.loads(l) for l in f.read_text(encoding="utf-8").split("\n") if l] if f.exists() else []


# Lo que las tiendas muestran en TikTok y los rubros de buscador.py no distinguen. Se busca en el texto y después en las etiquetas; gana lo que aparece antes.
PRODUCTOS = [
    ("Repuestos de celular", r"pantallas? (?:de|para) (?:celular|iphone|xiaomi|samsung)|modelos compatibles|probar pantallas|pantallotas|repuestos? (?:de|para) celular(?:es)?|flex de"),
    ("Celulares", r"celulares|smartphones?|iphone ?\d*|xiaomi \d+ ?\w*|redmi|poco [xfmc] ?\d|note ?\d+|samsung [as] ?\d+|galaxy|infinix|tecno (?:spark|camon|pova)|honor \w?\d+|pixel \d|a ?[0-5][5-7] (?:5g|a menos)|celular"),
    ("Consolas y juegos", r"game ?stick|arcade|game ?retro|ps ?[45]|playstation|nintendo|xbox|consolas?|videojuegos?|mandos?|joystick"),
    ("Televisores y decodificadores", r"televisor(?:es)?|smart ?tv|google tv|tv box|tv \w+ (?:de )?\d\d|decodificador(?:es)?|sintonizador(?:es)?|tdt|apagon ?analogico"),
    ("Computadoras y tabletas", r"mini ?pcs?|mac ?mini|pc ?de ?escritorio|pc ?gamer|pc|(?<!\d )pcs|ryzen|core i\d|laptops?|notebooks?|macbook|ipads?|tablets?|computadoras?|imac|kindle|memoria ram|procesador(?:es)?|tarjeta (?:grafica|de video)"),
    ("Cámaras y seguridad", r"camaras?|cctv|videovigilancia|dvr|nvr|imou|ezviz|hikvision|alarmas?|cercos? electricos?|grabador"),
    ("Audio", r"parlantes?|jbl|boombox|audifonos?|auriculares|airpods|equipo de sonido|amplificador(?:es)?|microfonos?|karaoke|barra de sonido"),
    ("Relojes inteligentes y relojes", r"smart ?watch(?:es)?|reloj(?:es)?"),
    ("Accesorios de electrónica", r"aros? ?de ?luz|power ?bank|cargador(?:es)?|cables?|proyector(?:es)?|alexa|echo dot|drones?|drone|tripodes?|fundas?|kits? tiktoker|impresoras?|teclados? (?!musical)|mouse|monitor(?:es)?|router|switch|starlink"),
    ("Ventiladores y clima", r"ventilador(?:es)?|aires? acondicionados?|calefactor(?:es)?|estufas?|climatizador(?:es)?"),
    ("Electrodomésticos", r"refrigerador(?:es)?|heladeras?|freezer|lavadoras?|cocinas? (?!de (?:madera|juguete))|microondas|hornos?|licuadoras?|batidoras?|freidoras?|arroceras?|picadoras?|pipoqueras?|maquinas? de cafe|aspiradoras?|electrodomesticos|planchas? (?!de cabello|de pelo)|sandwicheras?|cafeteras?|hervidor"),
    ("Equipos para salones de belleza", r"sillon(?:es)? de (?:maquillaje|barber\w+|peluqueria)|lava ?cabezas?|camillas?|lampara de unas"),
    ("Cuidado del cabello", r"rizador(?:es)?|estilizador(?:es)?|planchas? de (?:cabello|pelo)|secador(?:as?)? de (?:cabello|pelo)|cepillo alisador|shampoo|keratina|tintes?|cortadoras? de cabello|maquinas? de cortar"),
    ("Belleza y perfumes", r"unas (?:press|postizas|acrilicas)|afeitadoras?|depiladoras?|masajeador(?:es)?|perfumes?|fragancias?|maquillaje|skin ?care|serum|labial(?:es)?|cremas?|protector solar|bloqueador|cosmeticos?|mascarillas?|pestanas"),
    ("Juegos de mesa y coleccionables", r"juegos? ?de ?mesa|monopolio|funko ?pop|funkos?|figuras? de coleccion|cartas? pokemon|pokemon|rompecabezas|ajedrez"),
    ("Montables y bicicletas", r"carr(?:o|it|os|ito|itos)s? (?:a|de) bateria|autos? (?:a|de) bateria|triciclos?|bicicletas?|scooters?|patinetas?|patines|montables?|cuadratrack"),
    ("Juguetes", r"juguetes?|jugueteria|casitas? de (?:madera|munecas)|casita|casitademunecas|munec[oa]s?|peluches?|dinosaurios?|legos?|hot ?wheels|pistas? de carreras?|cocinas de (?:madera|juguete)|slime|didacticos?|barbie|labubu|inflables?|pistolas? de agua"),
    ("Navidad y fiestas", r"arbol(?:es|itos?)?|adornos?|pesebres?|nacimiento (?!de)|luces (?:de navidad|navidenas|arboles|adornos)|manteles|cotillon|globos|disfraz|disfraces|decoracion(?:es)? (?:navidena|de navidad)|canastas?|canastones"),
    ("Calzado", r"zapatillas?|zapatos?|calzados?|botines?|botas?|tenis|sandalias?|chuteras?|tacones|sneakers|abarcas|plataformas"),
    ("Ropa y accesorios", r"ropa|poleras?|jeans?|pantalon(?:es)?|vestidos?|chamarras?|chaquetas?|camisas?|blusas?|pijamas?|bikinis?|trajes?|fardos?|conjuntos? (?:de|deportivos?)|lenceria|mochilas?|carteras?|bolsos?|maletas?|gorras?|ponchos?|ponchillos|joyas?|aretes|anillos de|lentes de|camisetas?|uniformes (?:de|escolares|medicos|deportivos)|buzos?|shorts?|brasier(?:es)?|fajas?|abrigos?|outfits?"),
    ("Bebés", r"coches? (?:de|para) beb\w+|cunas?|bebes?|corral(?:es)?|biberon(?:es)?|panales|andador(?:es)?"),
    ("Motos y vehículos eléctricos", r"motos?|motocicletas?|moto electrica|vehiculos? electricos?|(?:auto|carro)s? ?(?:\d+ )?electricos?|cuadriciclos?|cascos?|torito|minibus(?:es)?"),
    ("Repuestos y accesorios de auto", r"repuestos?|autopartes|llantas?|aros|baterias? (?:de|para) (?:auto|carro|moto)s?(?! sierra)|aceite(?:s)? (?:de motor|sintetico|mobil|para motor)|lubricantes?|amortiguador(?:es)?|suspension|frenos?|filtros?|radio para auto|faros|motor(?:es)?"),
    ("Herramientas y construcción", r"herramientas?|taladros?|amoladoras?|atornillador(?:es)?|soldador(?:as?)?|compresor(?:es)?|bombas? de agua|ceramicas?|porcelanatos?|griferias?|sanitarios?|pinturas?|cemento|generador(?:es)?|motobombas?|hidrolavadoras?|sierras?|mezcladoras?|calaminas?|pisos? (?:de|flotante|vinilico)"),
    ("Energía e iluminación", r"paneles? solar(?:es)?|energia solar|inversor(?:es)?|ups|reguladores? de voltaje|estabilizador(?:es)?|focos?|lamparas?|luminarias?|reflector(?:es)?|led"),
    ("Muebles y colchones", r"muebles?|sillas?|sillon(?:es)?|sofas?|mesas? (?:pegables?|plegables?|gamer|de centro|de comedor|de noche|ratonas?)|escritorios? (?:gamer|en l|de|para)|roperos?|colchon(?:es)?|camas?|sommier|estantes?|closets?|juegos? de comedor"),
    ("Hogar y cocina", r"ollas?|sarten(?:es)?|vajillas?|termos?|tazas?|vasos?|cubiertos|cuchillos?|menaje|sabanas?|edredon(?:es)?|cortinas?|alfombras?|organizador(?:es)?|toallas?|tomatodos?|almohadas?|frazadas?|utensilios|piscinas?|carpas?|espejos?"),
    ("Libros y útiles", r"libros?|novelas?|cuadernos?|utiles|mochilas escolares|lapices|marcadores|boligrafos?|pizarras?|agendas?|material escolar|leer|leyendo|booktok"),
    ("Flores y regalos", r"flores (?!y diaz)|ramos? de|floreria|girasoles"),
    ("Equipos para negocios", r"puntos? de venta|gaveteros?|lector(?:es)? de codigos?|registradora|quiosco|autoservicio|montacargas?|guinches?|eslingas?|maquinaria|selladoras?"),
    ("Detectores de metales", r"detector(?:es)? de (?:metales|oro)|detectorismo|gold monster|minelab"),
    ("Deportes", r"pesas?|mancuernas?|trotadoras?|caminadoras?|gimnasio|pelotas?|balon(?:es)?|raquetas?|set de boxeo|futbol|suplementos?|proteinas?|creatina|whey"),
    ("Comida y bebidas", r"pollo|carnes?|parrilla|parrillada|pizzas?|chocolates?|galletas?|helados?|vinos?|cervezas?|bebidas?|panetones?|paneton|lacteos|yogurt?|cafe(?! racer)|snacks?|dulces|tortas?|salchichas?|recetas?|embutidos?|singani|whisky|refrescos?|frutas?|jugos?|nectar|avena|arroz|leche|picana"),
    ("Campo y mascotas", r"mascotas?|perros?|gatos?|semillas?|agroquimicos?|fertilizantes?|insecticidas?|herbicidas?|ganado|soya|maiz|tractor(?:es)?|cultivos?|veterinari[oa]s?|agro"),
    ("Salud y equipo médico", r"medicamentos?|farmacia|vitaminas?|tensiometro|equipos? medicos?|colageno|laboratorio"),
    ("Instrumentos musicales", r"guitarras?|violin(?:es)?|teclados? musical(?:es)?|piano|bateria acustica|instrumentos? musicales?|charango"),
]
REGLAS = re.compile(r"\b(?:" + "|".join(f"(?P<r{i}>(?:{r})(?=\\W|$|(?<=\\s)))" for i, (_, r) in enumerate(PRODUCTOS)) + ")")
# Etiquetas que la tienda pone en todo lo que publica: no dicen qué hay en ese video. Y frases donde el producto no es lo que se vende
RUIDO = re.compile(r"(?:escri\w+|llam\w+|contact\w+|consult\w+|desde|por|al|tu|su|nro|numero|numeros) (?:al |tu |su |el |de |nuestro )*(?:celular(?:es)?|whatsapp)|en vivo|casco viejo|luces camara|detras de camaras|(?:\d+ ?\w*|\w+) anillo|(?:el|lo) que vino|fundir el motor|motor de busqueda|arroz y feijao|herramientas? (?:web|digital(?:es)?|de ia|de dahua)|arbol de los angeles|clases de \w+|en (?:tu|la|el|una) (?:mochila|cartera|bolso)|bateria de rep\w+")


def producto(texto, propias=()):
    """Qué tipo de producto muestra: primero lo que dice el texto, después las etiquetas que la tienda no repite en todos sus videos."""
    et = re.findall(r"#(\w+)", texto)
    for t in (re.sub(r"#\w+", " ", texto), " ".join(e for e in et if normal(e) not in propias)):
        m = REGLAS.search(RUIDO.sub(" ", normal(t)) + " ")
        if m:
            return PRODUCTOS[int(m.lastgroup[1:])][0]


AUTOS = ("Autos eléctricos e híbridos", "Autos y camionetas")
ENCHUFE = re.compile(r"electric[oa]s?\b|hibrid[oa]s?\b|\bphev\b|\bhev\b|\bev\b|\bdm ?i\b|enchuf|electrolinera")
AUTO = re.compile(r"\b(?:autos?|suvs?|camionetas?|pick ?ups?|vagonetas?|vehiculos?|sedan|hatchback|minibus(?:es)?|camion(?:es)?|test drive|0 ?km|4x4|showroom|carroceria|autonomia|hp|tiggo|haval|gwm|byd|geely|changan|chery|toyota|nissan|suzuki|bmw|foton|poer|jetour)\b")
MOTO = re.compile(r"\b(?:motos?|motociclet\w+|trimotos?|scooters?|\d{3} ?cc|cilindrada|biker|motor)\b")


def rubro_vehiculo(tipo, texto, rubro):
    """En las cuentas que venden autos o motos, el tipo sale de lo que venden: ahí 'cámara' es la de retroceso."""
    n = normal(texto)
    if rubro.startswith("autos"):
        return AUTOS[0] if ENCHUFE.search(n) else AUTOS[1] if AUTO.search(n) else None
    if rubro.startswith("moto") or rubro.endswith("motos"):
        if re.search(r"\b(?:autos?|carros?|vehiculos?) (?:100 )?electric", n) and not re.search(r"\bmotos?\b", n):
            return AUTOS[0]
        return "Motos y vehículos eléctricos" if tipo is None and MOTO.search(n) else tipo
    return tipo


def tabla():
    """Un renglón por video con lo último leído, más cuánto creció desde la primera lectura."""
    import pandas as pd
    v = pd.DataFrame(leer("vistas.jsonl")).sort_values("momento", kind="stable")
    v["vistas"] = pd.to_numeric(v["vistas"])
    g = v.groupby("id")
    d = g.last().assign(primera=g["vistas"].first(), desde=g["momento"].first(), lecturas=g.size()).reset_index()
    f = pd.DataFrame(leer("fichas.jsonl") or [dict(id="", cuenta="", momento="")]).drop_duplicates("id", keep="last")
    f = f.reindex(columns=["id", "desc", "encima", "vistas", "megusta", "comentarios", "compartidos", "guardados", "pais", "temas", "videos_cuenta", "anuncio"]).rename(columns=dict(desc="desc_f", vistas="vistas_f"))
    d = d.merge(f, on="id", how="left")
    d[["desc", "desc_f", "encima"]] = d[["desc", "desc_f", "encima"]].map(limpio, na_action="ignore")      # por si la limpieza mejoró después de leer
    d["texto"] = d["desc_f"].where(d["desc_f"].fillna("").ne(""), d["desc"]).fillna("")
    d["encima"] = d["encima"].fillna("")
    d["fecha"] = [fecha(i).replace(tzinfo=None) - dt.timedelta(hours=4) for i in d["id"]]       # hora de Bolivia
    d["precios"] = [precios(a, b) for a, b in zip(d["texto"], d["encima"])]
    et = d["texto"].map(lambda t: {normal(e) for e in re.findall(r"#(\w+)", t)})
    n = d.groupby("cuenta")["id"].transform("size")
    veces = Counter((c, e) for c, x in zip(d["cuenta"], et) for e in x)
    d["producto"] = [producto(t + " " + e, {x for x in s if veces[c, x] > max(2, k * .4)}) for t, e, s, c, k in zip(d["texto"], d["encima"], et, d["cuenta"], n)]
    ru = pd.read_csv(AQUI / "tiktok_cuentas.csv", keep_default_na=False).set_index("cuenta")["rubro"]
    d["producto"] = [rubro_vehiculo(p, x + " " + e, ru.get(c, "")) for p, x, e, c in zip(d["producto"], d["texto"], d["encima"], d["cuenta"])]
    normales = d.groupby("cuenta")["vistas"].transform("median")
    d["contra"] = (d["vistas"] / normales).where((n >= 5) & (normales > 0))
    return d


def main(solo):
    DATOS.mkdir(parents=True, exist_ok=True)
    hoy = dt.datetime.now(dt.timezone.utc).date().isoformat()
    cuentas = solo or [r["cuenta"] for r in csv.DictReader(open(AQUI / "tiktok_cuentas.csv", encoding="utf-8"))]
    ya = {r["cuenta"] for r in leer("cuentas.jsonl") if r["momento"][:10] == hoy} if not solo else set()
    faltan = [c for c in cuentas if c not in ya]
    vistos = {r["id"] for r in leer("fichas.jsonl")}
    s, fichas = requests.Session(), []

    def guarda(archivo, /, **r):
        with open(DATOS / archivo, "a", encoding="utf-8") as f:
            f.write(json.dumps(dict(momento=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), **r), ensure_ascii=False) + "\n")

    def anota(c, videos):
        """El más visto de cada cuenta va primero, después el segundo..., para que un corte no deje tiendas sin leer."""
        for n, (i, _, v) in enumerate(sorted(videos, key=lambda x: -(x[2] or 0))):
            if i not in vistos:
                vistos.add(i)
                heapq.heappush(fichas, (n, -(v or 0), i, c))
    viejos = {}
    for r in leer("vistas.jsonl"):
        if r["cuenta"] in cuentas:
            viejos.setdefault(r["cuenta"], {})[r["id"]] = (r["id"], "", r["vistas"])
    for c, v in viejos.items():
        anota(c, v.values())

    toca, frenos, hechas = 0.0, 0, 0
    while faltan or fichas:
        cual = faltan and time.monotonic() >= toca
        if not cual and not fichas:
            time.sleep(max(0, toca - time.monotonic()))
            continue
        c, i = (faltan[0], None) if cual else fichas[0][3:1:-1]
        try:
            r = s.get(f"https://www.tiktok.com/embed/@{c}" if cual else f"https://www.tiktok.com/@{c}/video/{i}", headers=CABECERA, timeout=30)
        except requests.RequestException as e:
            r = None
            print("Corte de red:", type(e).__name__, flush=True)
        if r is None or r.status_code == 429:
            frenos += 1
            if frenos >= 12:
                return print("Me detengo: TikTok sigue pidiendo ir más despacio (429) o no hay red. Vuelve a correrlo más tarde y retoma.")
            toca = time.monotonic() + ESPERA
            time.sleep(PAUSA if cual else ESPERA)
            continue
        if cual:
            frenos, toca = 0, time.monotonic() + PAUSA_CUENTA
            faltan.pop(0)
            u, videos = cuenta(r.text)
            guarda("cuentas.jsonl", cuenta=c, http=r.status_code, **(u or {}))
            for v, d, n in videos:
                guarda("vistas.jsonl", cuenta=c, id=v, vistas=n, desc=d)
            anota(c, videos)
            print(f"{c}: {str(u['seguidores']) + ' seguidores, ' + str(len(videos)) + ' videos' if u else 'no existe o no se deja ver'}; faltan {len(faltan)} cuentas, {hechas} fichas leídas", flush=True)
        else:
            heapq.heappop(fichas)
            guarda("fichas.jsonl", cuenta=c, id=i, **(ficha(r.text) or {"error": True}))
            hechas += 1
            if not faltan and hechas % 50 == 0:
                print(f"{hechas} fichas; faltan {len(fichas)}", flush=True)
        time.sleep(PAUSA)
    print("listo")


def prueba():
    assert limpio("Pide al 63121621 o @ana.r, tel 2-245678: 140 Bs") == "Pide al o , tel : 140 Bs"
    assert limpio("precio 💻 72.59..01.50 72..59.0.1-50 7_5_2_1_6_0_3 / 𝟳𝟮𝟱𝟵𝟬𝟭𝟱𝟬 Respuesta a @Ana Rojas hola") == limpio("precio 💻 / Respuesta a @☆ANA☆ hola") == "precio 💻 / Respuesta a hola"
    assert sin_gente({"desc": "🎄 @Ana Rojas mira", "textExtra": [{"start": 3, "end": 13, "userId": "1"}]}) == "🎄 mira"
    assert precios("SINTONIZADOR / 140 Bs / Entregas") == [140] and precios("A solo 3490 bs") == [3490] and precios("Bs. 1.299,50 antes Bs1,500") == [1299.5, 1500] and precios("50% de descuento, 2x1") == []
    assert precios("Precio: 89.90 bs") == [89.9] and precios("5000 mAh, 12 GB") == [] and precios("vales de hasta Bs 1.600, 1 punto = 1 Bs, ahorra 50 Bs, a 90 Bs") == [90]
    assert fecha("7608712282260000007").date().isoformat() == "2026-02-19"
    e = '<script id="__FRONTITY_CONNECT_STATE__" type="application/json">' + json.dumps({"source": {"data": {"/embed/@x": {"userInfo": {"uniqueId": "x", "nickname": "X", "followerCount": 5}, "videoList": [{"id": "1", "desc": "a", "playCount": 9}]}}}}) + "</script>"
    assert cuenta(e)[0]["seguidores"] == 5 and cuenta(e)[1] == [("1", "a", 9)] and cuenta("<html>") == (None, []) and ficha("<html>") is None
    p = [producto("Escríbenos al celular #lapaz"), producto("Nuevas tablets de Xiaomi #celulares", {"celulares"}), producto("A solo 90 Bs #zapatillas #parati"), producto("Cocinas de madera"), producto("Cocina a gas 4 hornallas"), producto("Av. Banzer 3er anillo, todos alrededor de la mesa"),
         producto("Café racer 250 cc"), producto("Termo que metes en la mochila"), producto("Batería de repuesto #herramientas")]
    assert p == [None, "Computadoras y tabletas", "Calzado", "Juguetes", "Electrodomésticos", None, None, "Hogar y cocina", "Herramientas y construcción"], p
    print("prueba: bien")


if __name__ == "__main__":
    prueba() if sys.argv[1:] == ["prueba"] else main(sys.argv[1:])
