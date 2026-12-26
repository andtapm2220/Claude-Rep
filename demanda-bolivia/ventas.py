"""Unidades vendidas aproximadas, a partir de cuánto baja el stock que muestran las tiendas.

  python ventas.py            resumen por tienda y productos más movidos
  python ventas.py prueba     prueba corta con datos ficticios

Entre dos lecturas, si el stock baja se cuenta como venta; si sube, como reposición.
Es un piso y no una medida exacta: una reposición esconde ventas, y una baja también puede ser
un traslado, un ajuste de inventario o venta en tienda física. Cuanto más seguido se lea, mejor.
No se usan los escalones de VTEX (1, 10, 100, 99999) ni los topes de compra iguales para todo el catálogo.
"""
import sys
from pathlib import Path

import pandas as pd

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
    print("prueba: bien")


if __name__ == "__main__":
    prueba() if sys.argv[1:] == ["prueba"] else main()
