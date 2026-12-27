"""Unidades vendidas aproximadas, por dos vías: el orden "más vendidos" y la baja del stock.

  python ventas.py ranking    piso de unidades vendidas desde que abrió cada tienda WooCommerce
  python ventas.py estimar    unidades acumuladas aproximadas por producto, desde el último ranking
  python ventas.py simular    cuánto falla el estimado según cómo se repartan de verdad las ventas
  python ventas.py historial  ventas entre dos fechas pasadas, de copias públicas de una tienda que muestra su contador
  python ventas.py contador   lee hoy ese contador en la tienda y lo compara con el piso y el estimado
  python ventas.py            ventas entre lecturas, según cuánto bajó el stock
  python ventas.py prueba     prueba corta con datos ficticios

RANKING. WooCommerce ordena "más vendidos" por ventas acumuladas y, en los empates, por id de mayor a menor.
Si el id sube de un producto al siguiente, ahí empieza un grupo que vendió menos. Contando grupos desde el
final (los que no vendieron nada) sale un piso: el grupo k vendió al menos k unidades. Cuenta los pedidos
registrados en el sistema de la tienda, incluso los que esperan pago; no ve ventas por WhatsApp ni en tienda física
que no se anoten ahí. La regla está en el código de WooCommerce: total_sales DESC, product_id DESC. Repetido cada día, muestra qué subió.

ESTIMAR. El piso es casi exacto donde muchos productos comparten cada cantidad, y se queda corto en los más
vendidos. Se busca la curva de ventas que, con ids al azar, daría el mismo piso: lognormal para el central,
Lomax (cola más larga) para el alto.
No se divide entre los meses desde la publicación: se probó y dio 14 veces lo real, porque las ventas no son
parejas y las tiendas cambian la fecha. El ritmo solo sale de comparar dos lecturas.

STOCK. Entre dos lecturas, si el stock baja se cuenta como venta; si sube, como reposición.
Es un piso y no una medida exacta: una reposición esconde ventas, y una baja también puede ser
un traslado, un ajuste de inventario o venta en tienda física. Cuanto más seguido se lea, mejor.
No se usan los escalones de VTEX (1, 10, 100, 99999) ni los topes de compra iguales para todo el catálogo.
"""
import csv
import datetime as dt
import math
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import requests
from scipy.optimize import minimize
from scipy.stats import norm

import scraper

DATOS = Path(__file__).parent / "datos"
ESCALONES = {0, 1, 10, 100, 99999}
SALTO = 0.8        # SUPUESTO: perder de golpe más de esta parte de un stock de 20 o más es ajuste, no venta


def confiable(stock):
    """El stock sirve si hay valores variados: ni escalones ni un mismo tope repetido."""
    s = stock.dropna()
    s = s[s > 0]
    return len(s) >= 5 and not set(s) <= ESCALONES and s.value_counts(normalize=True).iloc[0] < 0.6


def movimientos(d):
    """Una fila por cambio de stock: vendidas, repuestas o ajuste. `d` trae los eventos guardados de una tienda."""
    d = d.sort_values(["id", "momento"]).copy()
    # Un producto agotado deja de mostrar stock: vale 0
    d.loc[d["stock"].isna() & (d["disponible"] == False), "stock"] = 0      # noqa: E712
    d["antes"] = d.groupby("id")["stock"].shift()
    d["desde"] = d.groupby("id")["momento"].shift()
    d = d[d["antes"].notna() & d["stock"].notna() & (d["evento"] != "baja")]
    baja = (d["antes"] - d["stock"]).astype(float)
    ajuste = (d["antes"] >= 20) & (baja > SALTO * d["antes"])
    d["vendidas"] = baja.clip(lower=0).where(~ajuste, 0)
    d["repuestas"] = (-baja).clip(lower=0)
    d["ajuste"] = baja.where(ajuste, 0)
    d["monto"] = d["vendidas"] * d["precio"]
    return d


def pisos(ids):
    """Piso de ventas de cada producto en el orden "más vendidos", o None si la tienda no ordena por ventas."""
    nivel, niveles = 0, [0]
    for antes, este in zip(ids, ids[1:]):
        nivel += este > antes
        niveles.append(nivel)
    vendidos = sum(n < nivel for n in niveles)
    # Entre empates los ids bajan. Si ninguna racha que baja es más larga que las que saldrían revolviendo la lista, el orden no prueba nada
    racha = mayor = 1
    for antes, este in zip(ids, ids[1:]):
        racha = racha + 1 if este < antes else 1
        mayor = max(mayor, racha)
    if vendidos and len(ids) / math.factorial(min(mayor, 99)) > .01:
        return None
    if vendidos >= 10 and nivel > 0.65 * vendidos:      # casi todo sube: es orden por fecha o manual
        return None
    return [nivel - n for n in niveles]


def curva_lognormal(p, mu, ls):
    s = np.exp(ls)
    return np.exp(mu + s * norm.isf(p * norm.sf(-mu / s)))


def curva_lomax(p, la, lb):
    return 1 + np.exp(lb) * (p ** (-np.exp(-la)) - 1)


def piso_esperado(q, azar):
    """Piso medio que se vería si las ventas fueran q (de mayor a menor) y los ids estuvieran repartidos al azar."""
    q, total = np.floor(np.clip(q, 1, 1e7)), 0
    for u in azar:
        i = u[np.lexsort((-u, -q))]
        c = np.cumsum(np.r_[False, i[1:] > i[:-1]])
        total = total + c[-1] - c + 1
    return total / len(azar)


def ajustar(piso, curva, inicio):
    n = len(piso)
    p, azar = (np.arange(n) + .5) / n, np.random.default_rng(1).random((12, n))
    peso = 1 / np.sqrt(np.arange(n) + 1)        # la punta del ranking pesa más: ahí el piso se queda corto

    def error(x):
        with np.errstate(all="ignore"):
            q = curva(p, *x)
        return float(np.average(np.log(piso_esperado(q, azar) / piso) ** 2, weights=peso)) if np.isfinite(q).all() else 1e9
    r = min((minimize(error, np.add(inicio, d), method="Nelder-Mead", options=dict(maxiter=120, xatol=.01, fatol=1e-6))
             for d in ((0, 0), (-1, .5), (1, -.5))), key=lambda r: r.fun)
    return np.maximum(piso, np.floor(np.clip(curva(p, *r.x), 1, 1e7)))


def unidades(piso):
    """(central, alto) para los productos vendidos de una tienda, de mayor a menor.

    Devuelve vacío si no hay de dónde inferir la curva: menos de 30 productos, más de 0,15 escalones por producto
    o un alto de más de 3 veces el piso; sin ese freno llegó a dar miles de veces lo real. Cuánto falla depende de cómo
    se repartan las ventas de verdad, que no se sabe: `simular` lo mide. Con unos pocos superventas se queda corto.
    """
    piso = np.asarray(piso, float)
    vacio = np.full(len(piso), np.nan)
    if len(piso) < 30 or piso[0] > 0.15 * len(piso):
        return vacio, vacio
    a, b = ajustar(piso, curva_lognormal, (1., 0.)), ajustar(piso, curva_lomax, (.3, 1.))
    b = np.maximum(a, b)
    return (a, b) if b.sum() <= 3 * piso.sum() else (vacio, vacio)


def simular(tiendas=60):
    """Error del total estimado en tiendas inventadas, según la forma de las ventas. Solo la primera es la que supone el ajuste."""
    azar, filas = np.random.default_rng(1), []
    formas = {"lognormal, la que se ajusta": lambda n: np.exp(azar.normal(azar.uniform(.3, 1.2), azar.uniform(.8, 1.4), n)),
              "Pareto": lambda n: azar.pareto(azar.uniform(1, 1.8), n) + 1,
              "Zipf": lambda n: azar.uniform(.3, 1) * n / np.arange(1, n + 1) ** azar.uniform(.8, 1.1) + 1,
              "lognormal con 1% de superventas": lambda n: np.exp(azar.normal(.8, 1, n)) * np.where(azar.random(n) < .01, 20, 1)}
    for forma, f in formas.items():
        for _ in range(tiendas):
            n = int(azar.integers(100, 700))
            q, ids = np.r_[np.floor(f(n)), np.zeros(n)], azar.permutation(2 * n)
            o = np.lexsort((-ids, -q))
            p = pisos(ids[o].tolist())
            p = np.array([x for x in p or [] if x > 0])
            c, a = unidades(p)
            if len(c) and np.isfinite(c).all():
                filas.append((forma, c.sum() / q.sum() - 1, a.sum() >= q.sum()))
    r = pd.DataFrame(filas, columns=["forma", "e", "cubre"]).assign(abs=lambda d: d["e"].abs())
    r = r.groupby("forma").agg(tiendas=("e", "size"), sesgo=("e", "median"), error=("abs", "median"), p80=("abs", lambda x: x.quantile(.8)), alto_cubre=("cubre", "mean"))
    print((100 * r).round().assign(tiendas=r["tiendas"]).astype(int).to_string())


def estimar():
    archivo = sorted((DATOS / "ranking").glob("*.parquet"))[-1]
    d = pd.read_parquet(archivo)
    d = d.sort_values(["tienda", "puesto"])
    sin_prueba = [t for t, g in d.groupby("tienda") if pisos(g["id"].tolist()) is None]
    d = d[d["piso"] > 0]
    print(f"{d.loc[d['tienda'].isin(sin_prueba), 'tienda'].nunique()} tiendas con piso quedan fuera: su orden no se distingue de uno al azar")
    grupos = [g for _, g in d[d["completo"] & ~d["tienda"].isin(sin_prueba)].groupby("tienda")]
    for g in grupos:
        g["central"], g["alto"] = unidades(g["piso"])
    d = pd.concat(grupos)
    d.to_parquet(DATOS / "ventas_por_producto.parquet", index=False)
    d[["tienda", "puesto", "nombre", "categoria", "precio", "moneda", "piso", "central"]].to_csv(
        DATOS / "mas_vendidos.csv", index=False, encoding="utf-8-sig")
    r = d.groupby("tienda").agg(vendidos=("id", "size"), piso=("piso", "sum"), central=("central", "sum"), alto=("alto", "sum"))
    print(r.sort_values("central", ascending=False).head(40).round().to_string())
    print(f"\n{len(r)} tiendas, {(r['central'] > 0).sum()} con estimado central")


def historial(sitio="bgamer.pro", patron=r"En total ([\d.,]+) vendid", copias=14):
    """Contador de ventas en copias antiguas de Common Crawl. No visita la tienda."""
    import descubrir as cc
    d = pd.concat([cc.indice_lista(c, [sitio])[0] for c in cc.copias(copias)], ignore_index=True)
    d = d[d["sitio"].str.endswith(sitio)]

    def contador(f):
        m = re.search(patron, re.sub(r"<[^>]+>|\s+", " ", cc.leer(f)[0]))
        return m and int(re.sub(r"\D", "", m[1]))
    with ThreadPoolExecutor(6) as hilos:
        d["vendidos"] = list(hilos.map(contador, d.to_dict("records")))
    d = d.dropna(subset=["vendidos"]).assign(producto=d["url"].str.rstrip("/").str.split("/").str[-1],
                                             fecha=pd.to_datetime(d["fecha"].astype(str).str[:8])).sort_values("fecha")
    d[["producto", "fecha", "vendidos", "url"]].to_csv(DATOS / f"historial_{sitio}.csv", index=False)
    g = d.groupby("producto").agg(desde=("fecha", "first"), antes=("vendidos", "first"), hasta=("fecha", "last"),
                                  despues=("vendidos", "last"))
    g = g[(g["hasta"] - g["desde"]).dt.days >= 28]
    print(f"{len(g)} productos con dos fechas: {int((g['despues'] - g['antes']).sum())} vendidas, "
          f"{(g['despues'] > g['antes']).sum()} productos se movieron")


def contador(sitio="bgamer.pro", patron=r"En total ([\d.,]+) vendid"):
    """El único control con datos reales: lo que la tienda dice haber vendido contra lo que calculamos sin mirarlo."""
    v = pd.read_parquet(DATOS / "ventas_por_producto.parquet")
    v = v[v["tienda"] == sitio].assign(id=lambda x: x["id"].astype(str))
    u = pd.concat([pd.read_parquet(a, columns=["id", "url"]) for a in (DATOS / sitio).glob("2*T*.parquet")]).drop_duplicates("id")
    v = v.merge(u.assign(id=u["id"].astype(str)), on="id")

    def leer(url):
        try:
            r = requests.get(url, headers={"User-Agent": "Mozilla/5.0 (compatible; catalogo-precios/1.0)"}, timeout=25)
            m = re.search(patron, re.sub(r"<[^>]+>|\s+", " ", r.text)) if r.ok else None
            return m and int(re.sub(r"\D", "", m[1]))
        except requests.RequestException:
            return None
    with ThreadPoolExecutor(6) as hilos:
        v["real"] = list(hilos.map(leer, v["url"]))
    v["leido"] = dt.date.today().isoformat()
    v = v.dropna(subset=["real"])
    v[["id", "nombre", "url", "puesto", "piso", "central", "real", "leido"]].to_csv(DATOS / f"contador_{sitio}.csv", index=False)
    e = (v["central"] / v["real"] - 1).abs()
    print(f"{len(v)} productos con contador: real {v['real'].sum():.0f}, piso {v['piso'].sum():.0f}, estimado {v['central'].sum():.0f}; "
          f"error mediano {e.median():.0%}; el piso superó al real en {(v['piso'] > v['real']).sum()}")


def leer_ranking(tienda, minutos=4):
    """Baja el orden "más vendidos" hasta llegar a los que no vendieron (300 seguidos sin que suba el id)."""
    nombre, filas, completo = tienda["tienda"], [], False
    try:
        s = scraper.Sitio(tienda["url"], tienda["moneda"])
        limite, pagina, tam = time.monotonic() + minutos * 60, 1, 100
        while time.monotonic() < limite:
            d, cab = s.json("/wp-json/wc/store/v1/products", per_page=tam, page=pagina, orderby="popularity", order="desc")
            if d is None and tam == 100 and pagina == 1:
                tam = 20
                continue
            if d is None:
                break
            for p in d:
                precio = scraper.numero(p["prices"].get("price"))
                filas.append(dict(tienda=nombre, puesto=len(filas) + 1, id=p["id"], nombre=scraper.html.unescape(p["name"]),
                                  categoria=scraper.html.unescape(", ".join(c["name"] for c in p.get("categories") or [])),
                                  precio=precio and precio / 10 ** int(p["prices"].get("currency_minor_unit") or 0),
                                  moneda=p["prices"].get("currency_code")))
            cola = [f["id"] for f in filas[-300:]]
            if pagina >= int(cab.get("X-WP-TotalPages") or 1) or len(cola) == 300 and cola == sorted(cola, reverse=True):
                completo = True
                break
            pagina += 1
    except Exception as e:      # una tienda caída no frena a las demás
        return nombre, [], f"{type(e).__name__}: {e}"[:80]
    v = pisos([f["id"] for f in filas])
    if v is None:
        return nombre, [], "no ordena por ventas"
    for f, n in zip(filas, v):
        f["piso"], f["completo"] = n, completo
    return nombre, filas, "" if completo else "incompleto: el piso cuenta solo desde donde llegó"


def ranking():
    c = pd.read_csv(DATOS / "corridas.csv")
    woo = set(c[(c["plataforma"] == "woocommerce") & (c["productos"] > 0)]["tienda"])
    with open(Path(__file__).parent / "tiendas.csv", encoding="utf-8") as f:
        tiendas = [t for t in csv.DictReader(f) if t["tienda"] in woo]
    with ThreadPoolExecutor(scraper.TIENDAS_A_LA_VEZ) as hilos:
        res = list(hilos.map(leer_ranking, tiendas))
    ahora = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    d = pd.DataFrame([f for _, filas, _ in res for f in filas]).assign(momento=ahora)
    (DATOS / "ranking").mkdir(exist_ok=True)
    d.to_parquet(DATOS / "ranking" / f"{ahora:%Y%m%dT%H%M%S}.parquet", index=False)
    print(pd.Series([nota.split(":")[0] or "bien" for _, _, nota in res]).value_counts().to_string())
    r = d.groupby("tienda").agg(vendidos=("piso", lambda p: (p > 0).sum()), piso=("piso", "sum"))      # sin montos: hay tiendas que inflan el precio de lo agotado
    r = r[r["piso"] > 0].sort_values("piso", ascending=False)
    print(f"\n{len(r)} de {len(res)} tiendas con pedidos registrados; piso de {r['piso'].sum()} unidades\n")
    print(r.head(40).to_string())


def main():
    filas = []
    for carpeta in sorted(p for p in DATOS.iterdir() if p.is_dir()):
        archivos = sorted(carpeta.glob("2*T*.parquet"))
        if not archivos:
            continue
        d = pd.concat([pd.read_parquet(a) for a in archivos])
        if "stock" in d and confiable(d["stock"]):
            filas.append((carpeta.name, d, movimientos(d)))
    if not filas:
        sys.exit("Ninguna tienda muestra stock confiable todavía")
    c = pd.read_csv(DATOS / "corridas.csv", parse_dates=["momento"])
    c = c[c["productos"] > 0].groupby("tienda")["momento"].agg(["min", "max", "size"])
    resumen = []
    for t, d, m in filas:
        dias = (c.loc[t, "max"] - c.loc[t, "min"]).total_seconds() / 86400 if t in c.index else 0
        ultimo = d.sort_values("momento").groupby("id").tail(1).query("evento != 'baja'")
        resumen.append(dict(tienda=t, lecturas=int(c.loc[t, "size"]) if t in c.index else 1, dias=round(dias, 1),
                            con_stock=int(ultimo["stock"].notna().sum()), unidades_en_stock=int(ultimo["stock"].sum()),
                            valor_stock=round((ultimo["stock"] * ultimo["precio"]).sum()), vendidas=int(m["vendidas"].sum()),
                            monto=round(m["monto"].sum()), repuestas=int(m["repuestas"].sum()), ajustes=int(m["ajuste"].sum()),
                            moneda=d["moneda"].mode().iat[0] if d["moneda"].notna().any() else ""))
    r = pd.DataFrame(resumen).sort_values("con_stock", ascending=False)
    print(r.to_string(index=False))
    m = pd.concat([m.assign(tienda=t) for t, _, m in filas])
    m[["tienda", "id", "nombre", "marca", "precio", "moneda", "desde", "momento", "antes", "stock", "vendidas", "repuestas",
       "ajuste", "monto"]].to_parquet(DATOS / "ventas_estimadas.parquet", index=False)
    top = m[m["vendidas"] > 0].groupby(["tienda", "nombre"])["vendidas"].sum().nlargest(20)
    print("\n" + (top.to_string() if len(top) else "Falta una segunda lectura para ver ventas"))


def prueba():
    t = pd.to_datetime(["2026-01-01", "2026-01-02", "2026-01-03", "2026-01-04"])
    d = pd.DataFrame(dict(id="a", momento=t, stock=[14, 11, 30, None], disponible=[True, True, True, False], precio=10.0, evento="cambio"))
    m = movimientos(d)
    assert (m["vendidas"].tolist(), m["repuestas"].tolist(), m["ajuste"].tolist()) == ([3, 0, 0], [0, 19, 0], [0, 0, 30]) and m["monto"].sum() == 30
    d = pd.DataFrame(dict(id="a", momento=t[:2], stock=[100, 15], disponible=True, precio=1.0, evento="cambio"))
    assert movimientos(d)["ajuste"].tolist() == [85]        # perder 85% de golpe es un ajuste, no ventas
    m = movimientos(d.assign(stock=[100, 90], precio=2.0))
    assert (m["vendidas"].tolist(), m["monto"].tolist()) == ([10], [20])
    assert confiable(pd.Series([3, 14, 7, 22, 9, 5])) and not confiable(pd.Series([10, 100, 1, 10, 100])) and not confiable(pd.Series([20] * 9 + [3]))
    # ids en orden de ventas: 7 vendió más; luego 9 y 4 empatan; 8, 5 y 2 no vendieron
    assert pisos([17, 19, 14, 18, 15, 12, 9, 8, 7, 6, 5]) == [2, 1, 1] + [0] * 8 and pisos([5, 4, 3]) == [0, 0, 0] and pisos(list(range(20))) is None
    assert sum(pisos(np.random.default_rng(i).permutation(800).tolist()) is not None for i in range(50)) <= 2      # un orden al azar no pasa
    # tienda simulada: el central debe acercarse más que el piso al total verdadero
    azar = np.random.default_rng(3)
    q = np.sort(np.floor(np.maximum(1, np.exp(azar.normal(1.2, 1.2, 300)))))[::-1]
    piso = piso_esperado(q, [azar.random(300)])
    assert np.isnan(unidades(np.arange(50, 0, -1))[0]).all()        # todo vende distinto: no se puede inferir
    assert abs(unidades(piso)[0].sum() / q.sum() - 1) < 0.2 < 1 - piso.sum() / q.sum()
    print("prueba: bien")


if __name__ == "__main__":
    {"prueba": prueba, "ranking": ranking, "estimar": estimar, "simular": simular, "historial": historial, "contador": contador}.get("".join(sys.argv[1:]), main)()
