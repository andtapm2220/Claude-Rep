"""Qué busca la gente en Google desde Bolivia. Alimenta el libro 18.

  python busquedas.py bajar      Google Trends: rubros, tiendas y categorías de compra; retoma si se corta
  python busquedas.py sugerir    lo que Google completa al escribir "comprar...", "precio de..." y cada rubro
  python busquedas.py            las cuentas
  python busquedas.py prueba

Google no da cantidades de búsquedas: da un índice. Aquí el nivel de cada rubro se mide contra "llantas" (llantas = 100).
Los términos están en busquedas_terminos.csv; la columna `mezcla` avisa qué más entra en esa búsqueda además de querer comprar.
"""
import hashlib
import html
import json
import re
import string
import sys
import time
import unicodedata

import numpy as np
import pandas as pd
import requests

from contrabando import AQUI, DATOS

DONDE = DATOS / "busquedas"
AGENTE = {"User-Agent": "Mozilla/5.0 (compatible; catalogo-precios/1.0)"}
API = "https://trends.google.com/trends/api/"
ANCLA = "llantas + neumaticos"
PAUSA = 3
PISO = 5            # por debajo de esto (llantas = 100) Google redondea a cero: no se puede leer
NO_VA = re.compile(r"\b(armas?|viagra|sicari\w+|drogas?|municion\w*)\b")       # sugerencias que no vienen al caso
# Categorías de Google Trends donde la gente busca cosas para comprar
CATEGORIAS = {18: "Compras", 47: "Autos y vehículos", 5: "Computadoras y electrónica", 44: "Belleza y cuidado personal", 11: "Casa y jardín", 71: "Comida y bebida", 8: "Juegos", 68: "Ropa", 66: "Mascotas", 45: "Salud", 22: "Libros", 78: "Electrónica de consumo", 271: "Electrodomésticos", 89: "Repuestos de vehículos", 273: "Motos", 390: "Celulares", 12: "Negocios e industria", 20: "Deportes"}
COMPRA = re.compile(r"\b(precios?|comprar|compra|ventas?|venta de|vend\w+|bolivia|la paz|santa cruz|cochabamba|el alto|oferta\w*|barat\w+|usad\w+|cuotas|credito|tiendas?|cuanto cuesta|costo|importadora)\b")
# Lo que se escribe sin querer comprar: tareas, dibujos, recetas, cómo usar lo que ya se tiene, homónimos
RUIDO = re.compile(r"dibuj|\bque (es|son|significa)\b|\bcomo\b|para que|letra|receta|video|sonar|ingles|descarg|gratis|\bpdf\b|pelicula|online|partes de|beneficio|auscult|cardiac|mickey|minnie|jefe en|mapa parlante|marcadores (tumor|liga)|mis marcadores|arroba|\bponer\b|formatear|driver|configurar|\bgato\b|promo|canje|dosis|embarazad")
_s = requests.Session()


def llano(t):
    return "".join(c for c in unicodedata.normalize("NFD", str(t).lower()) if unicodedata.category(c) != "Mn")


def pedir(url, params, pausa=PAUSA):
    """Con copia en disco: lo ya bajado no se vuelve a pedir. Si Google pide frenar (429), espera; a la cuarta, se detiene."""
    clave = json.dumps([url, {k: v for k, v in params.items() if k != "token"}], sort_keys=True)
    f = DONDE / "copia" / (hashlib.sha1(clave.encode()).hexdigest() + ".json")
    if f.exists():
        return json.loads(f.read_text())
    for espera in (60, 120, 300, None):
        time.sleep(pausa)
        r = _s.get(url, params=params, headers=AGENTE, timeout=40)
        if r.status_code != 429:
            break
        if espera is None:
            sys.exit("Google pidió frenar cuatro veces seguidas. Vuelve a correrlo más tarde: retoma donde quedó.")
        print("Google pide frenar; espero", espera, "s", flush=True)
        time.sleep(espera)
    r.raise_for_status()
    t = r.text
    d = json.loads(t[t.index("\n") + 1:] if t.startswith(")]}'") else t)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(d, ensure_ascii=False))
    return d


def explorar(terminos, plazo="today 5-y", categoria=0):
    q = dict(comparisonItem=[dict(keyword=t, geo="BO", time=plazo) for t in terminos], category=categoria, property="")
    return {w["id"]: w for w in pedir(API + "explore", dict(hl="es", tz=240, req=json.dumps(q)))["widgets"]}


def pieza(w, id_):
    ruta = "multiline" if id_ == "TIMESERIES" else "comparedgeo" if id_.startswith("GEO") else "relatedsearches"
    return pedir(API + "widgetdata/" + ruta, dict(hl="es", tz=240, req=json.dumps(w[id_]["request"]), token=w[id_]["token"]))["default"]


def serie(terminos):
    d = pieza(explorar(terminos), "TIMESERIES")["timelineData"]
    return pd.DataFrame([x["value"] for x in d], columns=terminos, index=pd.to_datetime([int(x["time"]) for x in d], unit="s"), dtype=float)


def terminos():
    return pd.read_csv(AQUI / "busquedas_terminos.csv").fillna("")


def cadena(ts, ancla=ANCLA):
    """Nivel de cada término en los últimos 12 meses, con llantas = 100.

    Google redondea a enteros de 0 a 100 dentro de cada pedido de cinco: un término chico al lado de uno grande sale 0. Por eso primero
    se ordena a grandes rasgos contra el ancla y después se compara cada término solo con sus vecinos de tamaño, encadenando.
    """
    ts = [t for t in ts if t != ancla]
    grueso = {ancla: 1.0}
    for a in range(0, len(ts), 4):
        m = serie([ancla, *ts[a:a + 4]]).tail(52).mean()
        grueso |= {t: m[t] / max(m[ancla], .25) for t in ts[a:a + 4]}
    orden = sorted(grueso, key=grueso.get, reverse=True)
    nivel = {orden[0]: 1.0}
    for a in range(0, len(orden) - 1, 4):
        g = orden[a:a + 5]
        m = serie(g).tail(52).mean()
        nivel |= {t: nivel[g[0]] * m[t] / m[g[0]] for t in g[1:]}
    return pd.Series({t: 100 * v / nivel[ancla] for t, v in nivel.items()})


def bajar():
    x = terminos()
    for g, t in x.groupby("grupo"):
        n = cadena(t["termino"].tolist())
        n.rename("nivel").rename_axis("termino").to_csv(DONDE / f"nivel_{g}.csv")
        print(g, len(n), flush=True)
    for t in x["termino"]:
        w = explorar([t])
        for i in ("TIMESERIES", "GEO_MAP"):
            pieza(w, i)
        relacionadas(t)
        print(t, flush=True)
    for c in CATEGORIAS:
        pieza(explorar([""], "today 12-m", c), "RELATED_QUERIES")
        print(CATEGORIAS[c], flush=True)
    r = _s.get("https://trends.google.com/trending/rss", params=dict(geo="BO"), headers=AGENTE, timeout=40)
    r.raise_for_status()
    (DONDE / f"dia_{time.strftime('%Y-%m-%d')}.xml").write_text(r.text)


def sugerencias():
    base = ["comprar", "precio de", "donde comprar", "cuanto cuesta", "importar", "venta de"]
    return [(b, f"{b} {l}") for b in base for l in ["", *string.ascii_lowercase]] + [(n, f"{t.split(' + ')[0]} ") for n, t in terminos().query("grupo == 'rubro'")[["nombre", "termino"]].itertuples(index=False)]


def sugerir():
    f = []
    for b, q in sugerencias():
        d = pedir("https://www.google.com/complete/search", dict(client="chrome", hl="es-419", gl="bo", q=q), 1)
        f += [(b, q, i, s) for i, s in enumerate(d[1], 1)]
    pd.DataFrame(f, columns=["base", "escrito", "lugar", "sugerencia"]).to_csv(DONDE / "sugerencias.csv", index=False)
    print(len(f), "sugerencias")


def relacionadas(termino):
    """Lo que más escribe quien busca ese rubro y lo que más sube. Con varias palabras unidas por + Google suele devolverlo vacío: se pide solo la primera."""
    return pieza(explorar([termino.split(" + ")[0]]), "RELATED_QUERIES")["rankedList"]


def parte(rel, que=COMPRA):
    """Parte de las búsquedas relacionadas que huelen a compra (precio, comprar, tienda, ciudad), o a `que`, pesada por lo que se buscan."""
    v = {q["query"]: q["value"] for q in rel[0]["rankedKeyword"]} if rel else {}
    return sum(x for q, x in v.items() if que.search(llano(q))) / sum(v.values()) if len(v) >= 8 else None


def tabla(grupo="rubro"):
    """Una fila por rubro o tienda: nivel (llantas = 100), cambios, mes fuerte, departamento donde más se busca y qué escriben."""
    f = []
    n = pd.read_csv(DONDE / f"nivel_{grupo}.csv").set_index("termino")["nivel"]
    for x in terminos().query("grupo == @grupo").itertuples():
        w = explorar([x.termino])
        s = pieza(w, "TIMESERIES")["timelineData"]
        s = pd.Series([q["value"][0] for q in s], index=pd.to_datetime([int(q["time"]) for q in s], unit="s"), dtype=float)
        if not s.sum():          # casi nadie lo escribe: Google no da serie
            f.append(dict(nombre=x.nombre, termino=x.termino, mezcla=x.mezcla, nivel=n[x.termino], ceros=1.0, mes=0, depto=None, deptos={}, meses=[], escriben=[], cuanto=[], suben=[], serie=s))
            continue
        g = {q["geoName"].replace("Departamento Autónomo de ", ""): q["value"][0] for q in pieza(w, "GEO_MAP")["geoMapData"] if q["hasData"][0]}
        r = relacionadas(x.termino)
        m = s.resample("MS").mean()
        c = m[m.index.year.isin(range(2022, 2027))]
        mes = (c / c.groupby(c.index.year).transform("mean")).groupby(c.index.month).mean()
        # Que el mes fuerte no sea azar: en cuántos de los cinco años ese mes estuvo por encima del promedio de su año
        fiel = (c[c.index.month == mes.idxmax()] > c.groupby(c.index.year).mean().values).sum()
        f.append(dict(nombre=x.nombre, termino=x.termino, mezcla=x.mezcla, nivel=n[x.termino], cambio=s.tail(52).mean() / s.iloc[-104:-52].mean() - 1, cambio4=s.tail(52).mean() / s.head(52).mean() - 1, trimestre=s.tail(13).mean() / s.iloc[-65:-52].mean() - 1,
                      ceros=(s == 0).mean(), mes=int(mes.idxmax()), fuerza=mes.max(), fiel=int(fiel), meses=mes.tolist(), depto=max(g, key=g.get) if g else None, deptos=g, compra=parte(r), ruido=parte(r, RUIDO),
                      escriben=[q["query"] for q in r[0]["rankedKeyword"]] if r else [], cuanto=[q["value"] for q in r[0]["rankedKeyword"]] if r else [], suben=[(q["query"], q["formattedValue"]) for q in r[1]["rankedKeyword"]] if len(r) > 1 else [], serie=m))
    d = pd.DataFrame(f).sort_values("nivel", ascending=False).reset_index(drop=True)
    cs = ["cambio", "cambio4", "trimestre"]
    d[cs] = d[cs].replace([np.inf, -np.inf], np.nan)
    return d


def anuncia(t, atrasos=range(-3, 8), permutas=2000):
    """¿Buscar más anuncia importar más? Cambio contra el mismo mes del año anterior, en búsquedas y en kilos, rubro por rubro.

    Atraso 3: la búsqueda va tres meses antes que la importación. La probabilidad sale de barajar los signos de los rubros (son
    independientes entre sí; los meses de un mismo rubro no).
    """
    import ranking as K
    s, fin = K.series()
    f = []
    for x in t[t["ceros"] < .05].itertuples():
        if x.nombre not in s:
            continue
        a = np.log(x.serie[x.serie > 0]).rolling(3).mean()
        a.index = [d.year * 12 + d.month - 1 for d in a.index]
        k = s[x.nombre]["k"].rolling(3).mean()
        k = np.log(k[k > 0])
        dif = lambda q: pd.Series({i: q[i] - q[i - 12] for i in q.index if i - 12 in q.index})
        a, k = dif(a.dropna()), dif(k.dropna())
        a = a[a.index <= fin]
        f.append((x.nombre, a, k))
    # Se resta lo que hizo el rubro promedio ese mes: si no, un buen año para todos parecería acierto de cada rubro
    A, Q = (pd.DataFrame({n: q[j] for n, *q in f}) for j in (0, 1))
    A, Q = A.sub(A.mean(axis=1), axis=0), Q.sub(Q.mean(axis=1), axis=0)
    m = np.array([[A[n].corr(Q[n].rename(index=lambda i: i - h)) for h in atrasos] for n in A], dtype=float)
    azar = np.random.default_rng(1).choice([-1, 1], (permutas, len(m)))
    return pd.DataFrame([dict(atraso=h, rubros=int(np.isfinite(c).sum()), parecido=np.nanmean(c), suben=np.nanmean(c > 0), prob=(np.abs(np.nanmean(azar * c, axis=1)) >= abs(np.nanmean(c))).mean()) for h, c in zip(atrasos, m.T)])


def categorias():
    """Lo más buscado en cada categoría, últimos 12 meses. Lo que más sube se deja fuera: son partidos, noticias y nombres de personas."""
    f = []
    for c, n in CATEGORIAS.items():
        r = pieza(explorar([""], "today 12-m", c), "RELATED_QUERIES")["rankedList"]
        f += [(n, i, q["query"], q["value"]) for i, q in enumerate(r[0]["rankedKeyword"], 1)]
    return pd.DataFrame(f, columns=["categoria", "lugar", "busqueda", "valor"])


def leer_sugerencias():
    d = pd.read_csv(DONDE / "sugerencias.csv")
    return d[~d["sugerencia"].map(lambda x: bool(NO_VA.search(llano(x))))]


def lectura(x):
    """Qué canal pide cada rubro, por la distancia entre su puesto en búsquedas y su puesto en la aduana."""
    if x.nivel < PISO:
        return "Casi nadie lo escribe así en Google"
    d = x.puesto_entra - x.puesto_busca
    return "Se busca mucho para lo que entra" if d >= 15 else "Entra mucho y se busca poco: se vende sin Google" if d <= -15 else "Parejo"


def hoy():
    """Las tendencias del día que Google publica, con el piso de búsquedas que informa: lo único que da en cantidades."""
    f = sorted(DONDE.glob("dia_*.xml"))[-1]
    x = f.read_text()
    return f.stem[4:], [(html.unescape(a), int(re.sub(r"\D", "", b))) for a, b in re.findall(r"<item>\s*<title>(.*?)</title>\s*<ht:approx_traffic>(.*?)</ht", x, re.S)]


def con_aduana(t):
    """Une cada rubro con lo que entra por la aduana."""
    import ranking as K
    r = K.tabla()[0].set_index("rubro")
    t = t.set_index("nombre").join(r[["importado", "cambio_kilos", "tiendas"]].rename(columns={"cambio_kilos": "aduana_cambio"}))
    t["puesto_busca"], t["puesto_entra"] = t["nivel"].rank(ascending=False), t["importado"].rank(ascending=False)
    return t


def main():
    pd.set_option("display.width", 250, "display.max_columns", 30, "display.max_rows", 200, "display.max_colwidth", 90)
    t = con_aduana(tabla())
    print(t[["nivel", "cambio", "cambio4", "trimestre", "ceros", "mes", "fuerza", "fiel", "depto", "compra", "importado", "mezcla"]].round(2).to_string())
    limpio = t[t["mezcla"] == ""]
    print("parecido con lo que entra: todos", round(t["nivel"].corr(t["importado"], method="spearman"), 2), "| sin mezcla", round(limpio["nivel"].corr(limpio["importado"], method="spearman"), 2), len(limpio))
    print(anuncia(t.reset_index()).round(3).to_string())
    print(tabla("tienda")[["nombre", "nivel", "cambio", "cambio4", "mes", "depto", "mezcla"]].round(2).to_string())
    print(hoy())


def prueba():
    assert parte([{"rankedKeyword": [{"query": f"cosa {i}", "value": 1} for i in range(7)] + [{"query": "precio cosa", "value": 3}]}]) == .3
    assert not COMPRA.search("compradores preciosos") and COMPRA.search(llano("Cuánto cuesta"))
    x = terminos()
    assert not x.duplicated(["grupo", "nombre"]).any() and x["termino"].is_unique
    # Donde una quinta parte o más de lo que se escribe no es de compra, el rubro tiene que llevar su aviso
    falta = [q.nombre for q in x[(x["grupo"] == "rubro") & (x["mezcla"] == "")].itertuples() if (parte(relacionadas(q.termino), RUIDO) or 0) >= .2]
    assert not falta, falta
    n = pd.read_csv(DONDE / "nivel_rubro.csv").set_index("termino")["nivel"]
    assert abs(n[ANCLA] - 100) < 1e-9 and n.notna().all()
    # El encadenado contra una comparación directa que no se usó para armarlo
    a, b = "refrigerador + refrigeradores + heladera", "lavadora + lavadoras"
    d = serie([a, b]).tail(52).mean()
    assert abs(np.log((n[a] / n[b]) / (d[a] / d[b]))) < .25, (n[a] / n[b], d[a] / d[b])
    print("prueba: bien")


if __name__ == "__main__":
    {"bajar": bajar, "sugerir": sugerir, "prueba": prueba}.get("".join(sys.argv[1:2]), main)()
