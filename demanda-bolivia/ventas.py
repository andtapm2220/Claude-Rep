"""Unidades vendidas aproximadas, por dos vías: el orden "más vendidos" y la baja del stock.

  python ventas.py ranking    piso de unidades vendidas desde que abrió cada tienda WooCommerce
  python ventas.py            ventas entre lecturas, según cuánto bajó el stock
  python ventas.py prueba     prueba corta con datos ficticios

RANKING. WooCommerce ordena "más vendidos" por ventas acumuladas y, en los empates, por id de mayor a menor.
Si el id sube de un producto al siguiente, ahí empieza un grupo que vendió menos. Contando grupos desde el
final (los que no vendieron nada) sale un piso: el grupo k vendió al menos k unidades. Cuenta los pedidos
registrados en el sistema de la tienda, incluso los que esperan pago; no ve ventas por WhatsApp ni en tienda física
que no se anoten ahí. La regla está en el código de WooCommerce: total_sales DESC, product_id DESC. Repetido cada día, muestra qué subió.

STOCK. Entre dos lecturas, si el stock baja se cuenta como venta; si sube, como reposición.
Es un piso y no una medida exacta: una reposición esconde ventas, y una baja también puede ser
un traslado, un ajuste de inventario o venta en tienda física. Cuanto más seguido se lea, mejor.
No se usan los escalones de VTEX (1, 10, 100, 99999) ni los topes de compra iguales para todo el catálogo.
"""
import csv
import datetime as dt
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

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
    if vendidos >= 10 and nivel > 0.65 * vendidos:      # casi todo sube: es orden por fecha o manual
        return None
    return [nivel - n for n in niveles]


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
        f["piso"] = n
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
        ultimo = d.sort_values("momento").groupby("id").tail(1)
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
    assert confiable(pd.Series([3, 14, 7, 22, 9, 5])) and not confiable(pd.Series([10, 100, 1, 10, 100])) and not confiable(pd.Series([20] * 9 + [3]))
    # ids en orden de ventas: 7 vendió más; luego 9 y 4 empatan; 8, 5 y 2 no vendieron
    assert pisos([7, 9, 4, 8, 5, 2]) == [2, 1, 1, 0, 0, 0] and pisos([5, 4, 3]) == [0, 0, 0] and pisos(list(range(20))) is None
    print("prueba: bien")


if __name__ == "__main__":
    {"prueba": prueba, "ranking": ranking}.get("".join(sys.argv[1:]), main)()
