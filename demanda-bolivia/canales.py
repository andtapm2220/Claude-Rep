"""Por dónde venden los mayoristas e importadores: qué canales muestra cada uno en la portada de su página y dónde paga anuncios.

  python canales.py leer      una visita a la portada de cada sitio; deja datos/canales/paginas.parquet
  python canales.py empleos   avisos de empleo de Trabajópolis (títulos del índice público)
  python canales.py           resumen
  python canales.py prueba

Mayorista es quien se declara así en su portada, figura así en competidores.csv, o lleva importadora o distribuidora en el nombre.
El código de anuncios (píxel) instalado dice que la empresa mide o paga publicidad en esa red, no cuánto gasta ni cuánto vende.
Una portada armada solo con JavaScript puede esconder enlaces: lo que no se ve no quiere decir que no exista.
No guarda teléfonos ni correos: solo si hay o no hay.
"""
import html
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd
import requests

from scraper import ANTIBOTS, AGENTE

AQUI = Path(__file__).parent
SALIDA = AQUI / "datos" / "canales" / "paginas.parquet"
NOMBRE = re.compile(r"\bmayor(?:ista|eo)?s?\b|importador|distribuidor|\bimports?\b|importaciones", re.I)
DICE = re.compile(r"\b(?:al |por |x )?por mayor\b|\bx mayor\b|\bal mayoreo\b|\bmayoristas?\b|\b(?:somos|es|una) (?:una? |los )?(?:empresa |canal |principales )?(?:importador|distribuidor)(?!\w* independientes)\w*"
                  r"|\bimportadora y (?:distribuidora|comercializadora)|\bquiero ser (?:un )?(?:distribuidor|revendedor)", re.I)
CANAL = {   # se buscan en el código de la portada
    "facebook": r"(?:facebook|fb)\.com/(?!tr\b|sharer|share|plugins|dialog|wordpress|2008|v\d)[\w.%-]{3,}",
    "instagram": r"instagram\.com/(?!p/|embed|reel/|explore|static)[\w.%-]{2,}",
    "tiktok": r"tiktok\.com/@[\w.%-]{2,}",
    "youtube": r"youtube\.com/(?:@|c/|channel/|user/)[\w%-]{2,}",
    "linkedin": r"linkedin\.com/(?:company|in)/[\w%-]{2,}",
    "whatsapp": r"wa\.me/|wa\.link/|api\.whatsapp\.com|web\.whatsapp\.com/send|whatsapp://|chat\.whatsapp\.com|joinchat|wa\.widget|getbutton",
    "telefono": r"href=[\"']tel:",
    "local": r"google\.[a-z.]+/maps|goo\.gl/maps|maps\.app\.goo\.gl|maps\.google|streetAddress|\b(?:[Ss]ucursal(?:es)?|[Nn]uestras tiendas|[Vv]is[ií]tanos|(?:[Aa]v\.|[Aa]venida|[Cc]alle|[Cc]\/) ?[A-ZÁÉÍÓÚÑ0-9])",
    "carrito": r"add[-_]to[-_]cart|/cart\b|/carrito|/checkout|woocommerce-cart|cart-count|añadir al carrito|agregar al carrito",
    "anuncios_meta": r"fbevents\.js|fbq\(|facebook\.com/tr\?|facebook_pixel|pixel_id.{0,20}facebook",
    "anuncios_tiktok": r"analytics\.tiktok\.com|ttq\.(?:load|page|track)",
    "anuncios_google": r"\bAW-\d{6,}|googleadservices|google_conversion|googlesyndication",
}
SENS = {"local"}      # aquí la mayúscula importa
CANAL = {k: re.compile(v, 0 if k in SENS else re.I) for k, v in CANAL.items()}


def senales(t):
    """Qué canales aparecen en el código de una página."""
    t = html.unescape(t).replace("\\/", "/")
    limpio = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<(script|style).*?</\1>", " ", t)))
    m = DICE.search(limpio)
    return dict({k: bool(r.search(t)) for k, r in CANAL.items()}, dice=limpio[max(0, m.start() - 40):m.end() + 60].strip() if m else None, letras=len(limpio))


def universo():
    """Sitio y nombre de cada empresa boliviana con página, de todas las fuentes ya cruzadas."""
    import cruce
    k = pd.read_csv(AQUI / "competidores.csv", dtype=str)
    tipo = dict(zip(k["dominio"].map(cruce.sitio), k["tipo"]))
    filas = {}
    for g, r in cruce.grupos():
        s = r["sitio"]
        en_linea = any(p["fuente"] == "Tienda en línea" for p in g)
        nombre = next((p["nombre"] for p in g if NOMBRE.search(str(p["nombre"]))), None)
        if s and (en_linea or nombre or s in tipo):
            filas.setdefault(s, dict(sitio=s, empresa=r["empresa"], rubro=r["area"] or r["rubro"], ficha=r["ficha"], cuenta=r["cuenta"], seguidores=r["seguidores"], tipo=tipo.get(s), por_nombre=bool(nombre)))
    return pd.DataFrame(filas.values())


def visitar(s):
    for u in (f"https://{s}/", f"https://www.{s}/"):
        try:
            r = requests.get(u, timeout=20, headers={"User-Agent": AGENTE})
        except requests.RequestException as e:
            nota = type(e).__name__
            continue
        if ANTIBOTS.search(r.url) or not r.ok:
            return dict(sitio=s, nota=f"{r.status_code}")
        r.encoding = r.apparent_encoding if "charset" not in r.headers.get("content-type", "").lower() else r.encoding
        return dict(sitio=s, nota="", **senales(r.text[:3_000_000]))
    return dict(sitio=s, nota=nota)


def leer():
    u = universo()
    u = u[u["sitio"] != "dismac.com.bo"]          # rechazó al programa con un 405
    with ThreadPoolExecutor(12) as hilos:
        d = u.merge(pd.DataFrame(hilos.map(visitar, u["sitio"])), on="sitio")
    d["momento"] = pd.Timestamp.now(tz="UTC").tz_localize(None)
    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    d.to_parquet(SALIDA, index=False)
    return d


def tabla():
    """Los sitios que abrieron, con `mayorista` según las tres pistas."""
    d = pd.read_parquet(SALIDA)
    d = d[d["nota"].eq("") & (d["letras"] > 200)].copy()
    d["dice"] = d["dice"].where(d["dice"].fillna("").str.contains(DICE))      # la frase guardada, con la regla de hoy
    d["mayorista"] = d["por_nombre"] | d["tipo"].isin(["mayorista", "importador"]) | d["dice"].notna()
    d[list(CANAL)] = d[list(CANAL)].astype(bool)
    return d


TIPOS = [("Distribuidora de consumo masivo", r"aliment|bebida|abarrot|l[aá]cte|cerve|gaseosa|licor|\bvinos?\b|food and beverage|pharmacy|farma|pharma|pañal|limpieza|convenience"),
         ("Tecnología, repuestos y ferretería", r"tecnolog|computa|seguridad|redes|telecom|electr[oó]nica|energ|herramient|ferreter|hardware(?! home)|construc|repuesto|vehicle|auto|moto|llanta|lubric|filtro|industrial|maquin|tornill|alumin|gr[aá]fic|imprenta|m[eé]dic|oficina|office"),
         ("Importadora popular", r"ropa|moda|fashion|jean|hogar|bazar|juguete|toys|peluche|celular|belleza|beauty|cosm[eé]t|makeup|libr|regalo|gift|muebl|zapat|calzad|variedad|shopping|craft|arts|sport|deport|accesorio|perfum|electronics store|electro")]
DESTINO = {"local": r"📍|direcci[oó]n|ubicaci[oó]n|ubicados|vis[ií]tanos|\bav\.|avenida|\bcalle|galer[ií]a|\blocal \d|tienda f[ií]sica|sucursal|planta baja|\bpiso \d",
           "contacto": r"whats|wsp|wpp|wa\.me|\bws\b|wasap|📲|escr[ií]be|☎|📞|contacto|consultas", "whatsapp": r"whats|wsp|wpp|wa\.me|\bws\b|wasap",
           "envios": r"env[ií]o|delivery|todo el pa[ií]s|encomienda", "vivo": r"\blive\b|en vivo|transmisi[oó]n"}
POR_MAYOR = r"(?:por|x) ?mayor\b|mayorista|mayoreo|revend|por docena|importador|importaciones|distribuidor"


def tiktok_destino():
    """A dónde manda cada cuenta de TikTok al cliente, según lo que escribe en sus videos."""
    import tiktok
    v = pd.concat([pd.DataFrame(tiktok.leer(x)) for x in ("vistas.jsonl", "fichas.jsonl")])
    v = v.assign(t=(v["desc"].fillna("") + " " + v["encima"].fillna("")).str.lower()).drop_duplicates(["cuenta", "id", "t"])
    g = v.groupby("cuenta").agg(t=("t", " ".join), videos=("id", "nunique"), vistas=("vistas", "median"))
    c = pd.read_csv(AQUI / "tiktok_cuentas.csv", keep_default_na=False).set_index("cuenta")["empresa"]
    q = pd.DataFrame(tiktok.leer("cuentas.jsonl")).drop_duplicates("cuenta", keep="last").set_index("cuenta")
    g = g.join(c).join(q[["nombre", "seguidores"]])
    for k, r in DESTINO.items():
        g[k] = g["t"].str.contains(r)
    g["mayorista"] = (g["t"] + " " + g["empresa"].fillna("") + " " + g["nombre"].fillna("")).str.lower().str.contains(POR_MAYOR)
    return g.drop(columns="t")


def mayoristas():
    """Una fila por mayorista, importadora o distribuidora que se reconoce en cualquiera de las fuentes, con los canales donde se la vio."""
    import cruce
    pag, tk = tabla().set_index("sitio"), tiktok_destino()
    importa = {(z, n) for a, z in (("uyustus", "Uyustus"), ("eloysalmon", "Eloy Salmón")) for t in [pd.read_parquet(AQUI / "datos" / a / "tiendas.parquet")] for n in t.loc[t["importa"].fillna(False).astype(bool), "nombre"]}
    k = pd.read_csv(AQUI / "competidores.csv", dtype=str)
    tipo = dict(zip(k["empresa"], k["tipo"]))
    f = pd.read_parquet(AQUI / "datos" / "fichas_empresas.parquet", columns=["clave", "hechos", "pais"]).query("pais == 'BO'")
    rubro = {c: next((x["v"] for x in json.loads(h) if x["t"] == "Rubro"), "") for c, h in zip(f["clave"], f["hechos"])}
    filas = []
    for g, r in cruce.grupos():
        nombres = r["nombres"]
        p = pag.loc[r["sitio"]] if r["sitio"] in pag.index else None
        t = tk.loc[r["cuenta"]] if r["cuenta"] in tk.index else None
        por = [x for x, si in (("su nombre", any(NOMBRE.search(str(n)) for n in nombres)), ("su página", p is not None and isinstance(p["dice"], str)),
                               ("sus videos", t is not None and t["mayorista"]), ("la lista de tecnología", any(p_["fuente"] == "Tecnología y seguridad" and tipo.get(p_["nombre"]) in ("mayorista", "importador") for p_ in g)),
                               ("la zona", any((p_.get("local"), p_["nombre"]) in importa for p_ in g))) if si]
        if not por:
            continue
        ve = lambda c: p is not None and bool(p[c])
        texto = " ".join(str(x) for x in (r["area"], r["rubro"], *nombres, rubro.get(r["ficha"], "")) if isinstance(x, str)).lower()
        redes = " ".join(r["redes"])
        filas.append(dict(empresa=r["empresa"], tipo=next((n for n, x in TIPOS if re.search(x, texto)), "Sin clasificar"), ciudad=r["ciudad"], por=", ".join(por), local=bool(r["local"]) or ve("local") or (t is not None and t["local"]),
                          whatsapp=ve("whatsapp") or (t is not None and t["whatsapp"]), facebook="facebook/" in redes or ve("facebook"), instagram="instagram/" in redes or ve("instagram"), tiktok="tiktok/" in redes or ve("tiktok"),
                          pagina=bool(r["sitio"]), carrito=ve("carrito"), anuncios=ve("anuncios_meta") or ve("anuncios_tiktok") or ve("anuncios_google"), seguidores=r["seguidores"], vistas=t["vistas"] if t is not None else None, sitio=r["sitio"], cuenta=r["cuenta"]))
    return pd.DataFrame(filas)


UBICA = r"c[oó]mo llegar|ubicaci[oó]n|ubicad[oa]s|direcci[oó]n|📍|sucursal|vis[ií]ta|te esperamos|encu[eé]ntranos|estamos en|nuestra tienda|galer[ií]a"
LLEGAR = r"c[oó]mo llegar|puedes llegar|vas a llegar|ubicaci[oó]n (?:de|nuestra|\W)|^\W*ubicaci|nuestra (?:ubicaci|direcci)|d[oó]nde (?:estamos|encontra)"


def fijados():
    """Los videos que cada cuenta dejó fijos arriba de su perfil: están entre los tres primeros y son más viejos que alguno de abajo."""
    import tiktok
    encima, tk, filas = {x["id"]: x.get("encima") or "" for x in tiktok.leer("fichas.jsonl")}, tiktok_destino(), []
    v = pd.DataFrame(tiktok.leer("vistas.jsonl")).drop_duplicates(["cuenta", "id"])
    for c, g in v.groupby("cuenta", sort=False):
        ids = g["id"].astype("int64").tolist()
        for i, x in enumerate(g.itertuples()):
            t = f"{x.desc or ''} {encima.get(x.id, '')}"
            filas.append(dict(cuenta=c, id=x.id, vistas=x.vistas, fijo=i < 3 and max(ids[i + 1:], default=0) > ids[i], ubica=bool(re.search(UBICA, t, re.I)), llegar=bool(re.search(LLEGAR, t, re.I)), videos=len(ids)))
    d = pd.DataFrame(filas).query("videos >= 5")
    return d.join(tk[["empresa", "mayorista"]], on="cuenta")


# A quién contratan para vender. Gana lo que aparece antes; lo que no vende (bancos, cobranza, salud) queda fuera.
NO_VENDE = r"billetera|qr|credito\w*|bancari\w+|caja de ahorro|social|salud|seguros?|captaciones|microcredito"
EMPLEOS = [("Redes, chat o página", r"community|marketing digital|redes sociales|social media|online|en linea|e ?commerce|tik ?tok|live|streamer|contenido\w*|creador\w*|whatsapp|chat|trafficker|canales digitales|ventas? digital\w*"),
           ("Teléfono", r"call ?center|contact center|telemarketing|televentas|teleoperador\w*"),
           ("Tienda o mostrador", r"tiendas?|mostrador|showroom|sala de ventas|salon de ventas|cajer[oa]s?|dependiente|retail|vendedor\w* (?:de )?(?:ropa|calzado|mueble\w*|interno|libreria|farmacia)|boutique|promotor\w*|impulsador\w*|mercaderista|reponedor\w*"),
           ("Visita al cliente", r"preventa\w*|pre ventista|preventista\w*|prevendedor\w*|ruta|autoventa\w*|ventas (?:de )?campo|extern[oa]s?|visitador\w*|canal (?:tradicional|horizontal|mayorista|detallista|moderno|farma|pharma)|mayorista\w*|cobertura|vendedor\w* cobrador|b2b"),
           ("Vendedor o ejecutivo, sin decir dónde", r"vendedor\w*|ventas?|(?:ejecutiv\w+|asesor\w*|representante) comercial\w*")]


def puesto(cargo):
    from tiktok import normal
    t = normal(re.sub(r"/\w{1,2}\b|\(\w{1,2}\)", "", cargo))
    return None if re.search(rf"\b(?:{NO_VENDE})\b", t) else next((n for n, r in EMPLEOS if re.search(rf"\b(?:{r})\b", t)), None)


def empleos(bajar=False):
    """Avisos de empleo de ventas: Trabajito (senales.py empleo) y los títulos del índice público de Trabajópolis."""
    archivo = SALIDA.parent / "trabajopolis.parquet"
    if bajar:
        r = requests.get("https://www.trabajopolis.bo/trabajo.xml", timeout=40, headers={"User-Agent": AGENTE})
        r.raise_for_status()
        pd.DataFrame(dict(cargo=[c.replace("-", " ") for c in re.findall(r"<loc>https://www\.trabajopolis\.bo/trabajo/\d+/([^<]+)", r.text)], leido=pd.Timestamp.now())).to_parquet(archivo, index=False)
    a, b = pd.read_parquet(archivo), pd.read_parquet(AQUI / "datos" / "senales" / "empleo.parquet")
    d = pd.concat([a.assign(fuente="Trabajópolis"), b[b["en_sitemap"]].assign(fuente="Trabajito")])
    return d.assign(puesto=d["cargo"].map(puesto))[["fuente", "cargo", "puesto"]]


def prueba():
    x = senales('<a href="https:\\/\\/www.facebook.com\\/mitienda">f</a><a href="https://wa.me/59170000000">w</a><p>Ventas por mayor y menor. Av. Buenos Aires</p><script>fbq("init","1")</script>')
    assert x["facebook"] and x["whatsapp"] and x["local"] and x["anuncios_meta"] and x["dice"] and not x["tiktok"] and not x["instagram"], x
    y = senales('<script src="https://connect.facebook.net/es_LA/sdk.js"></script><a href="https://www.facebook.com/sharer/sharer.php?u=x">compartir</a><p>alcanzar al mayor número; productos de distribuidores independientes</p>')
    assert not y["facebook"] and not y["anuncios_meta"] and y["dice"] is None, y
    s = pd.read_csv(AQUI / "canales_supuestos.csv")
    assert (s["bajo"] <= s["medio"]).all() and (s["medio"] <= s["alto"]).all() and s.groupby(["tipo", "papel"])["medio"].sum().eq(100).all()
    assert [puesto(c) for c in ("VENDEDOR PREVENTISTA", "Community Manager", "Promotor de Billetera Digital", "asesor comercial de sala de ventas", "Contador")] == ["Visita al cliente", "Redes, chat o página", None, "Tienda o mostrador", None]
    print("prueba: bien")


if __name__ == "__main__":
    if sys.argv[1:] == ["prueba"]:
        prueba()
    elif sys.argv[1:] == ["empleos"]:
        print(empleos(bajar=True)["puesto"].value_counts().to_string())
    else:
        if sys.argv[1:] == ["leer"]:
            leer()
        d = tabla()
        print(len(d), "sitios;", d["mayorista"].sum(), "mayoristas")
        print(d.groupby("mayorista")[list(CANAL)].mean().T.round(3).to_string())
