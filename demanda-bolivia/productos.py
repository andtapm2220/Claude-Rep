"""Une el mismo producto entre tiendas, por marca y modelo.

  python productos.py          comparación de precios (datos/comparacion.csv) y monedas sospechosas
  python productos.py prueba

Solo une cuando el nombre trae una marca conocida y un modelo (letras y números). Puede juntar versiones de un
mismo modelo, como con y sin accesorios: revisar antes de sacar conclusiones de un producto puntual.
"""
import re
import sys
from pathlib import Path

import duckdb

DATOS = Path(__file__).parent / "datos"
MARCAS = ("redragon logitech razer corsair hyperx xiaomi samsung tp-?link asus msi benq gigabyte kingston jbl sony epson hp canon lg "
          "philips oster tramontina bosch makita karcher dewalt stanley casio havit ugreen anker adata sandisk lenovo acer dell cougar "
          "haylou ezviz hikvision dahua cudy mercusys aoc viewsonic thermaltake steelseries genius").split()
MARCA = re.compile(r"\b(" + "|".join(MARCAS) + r")\b")
MEDIDA = re.compile(r"\d+(x\d+|gb|tb|mb|mm|cm|ml|kg|gr?|w|v|mah|hz|mhz|ghz|p|pulg|l|lt|oz|k|m|pcs|en1|dpi|rpm|btu|wh|mp|mbps|ms|bits?|pza?s?|piezas?|unid|u|und|un|lts?|grs?|kgs?|cms|puertos?|hojas?|pack|oz|ah|a|va|kva|kw|hp|psi|bar|lm|led|m2|mts?|y|x|pares?|cap|tab|comp|nos?|en|in|ft)+(?:\d+)?")


def clave(nombre):
    """'Mouse LOGITECH G-203 RGB' -> 'logitech g203'. None si no hay marca o modelo."""
    n = str(nombre).lower()
    marca = MARCA.search(n)
    modelo = next((p for w in re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", n) if len(p := w.replace("-", "")) >= 4
                   and re.search("[a-z]", p) and re.search(r"\d", p) and not MEDIDA.fullmatch(p)), None)
    return f"{marca[1].replace('-', '')} {modelo}" if marca and modelo else None


def main():
    archivos = [str(f) for f in DATOS.glob("*/2*T*.parquet") if f.parent.name != "ranking"]
    d = duckdb.execute("""select split_part(filename, '/', -2) tienda, nombre, precio, moneda, url
        from read_parquet($1, union_by_name=true, filename=true)
        qualify row_number() over (partition by split_part(filename, '/', -2), id order by momento desc) = 1 and evento <> 'baja'""", [archivos]).df()
    d = d[d["precio"] > 1]
    d["tienda"] = d["tienda"].str.replace(r"^\w+\.(ardunel\.com\.bo)$", r"\1", regex=True)      # una sucursal por ciudad
    d["producto"] = d["nombre"].map(clave)
    d = d.dropna(subset=["producto"]).drop_duplicates(["tienda", "producto"])
    d = d[d.groupby("producto")["tienda"].transform("size") > 1].sort_values(["producto", "precio"])
    d.to_csv(DATOS / "comparacion.csv", index=False, encoding="utf-8-sig")
    print(f"{d['producto'].nunique()} productos en 2 o más tiendas; {d['tienda'].nunique()} tiendas")

    bob = d[d["moneda"] == "BOB"]
    pares = d.merge(bob[["producto", "tienda", "precio"]], on="producto", suffixes=("", "_otra"))
    pares = pares[pares["tienda"] != pares["tienda_otra"]].groupby(["tienda", "moneda", "producto"]).agg(
        precio=("precio", "first"), otras=("precio_otra", "median"))
    r = (pares["precio"] / pares["otras"]).groupby(["tienda", "moneda"]).agg(razon="median", productos="size").reset_index()
    r = r[(r["productos"] >= 4) & ((r["moneda"] == "BOB") & (r["razon"] < .3) | (r["moneda"] == "USD") & (r["razon"] > .3))]
    print("\nMoneda sospechosa (precio frente a las demás tiendas en bolivianos):")
    print(r.round(2).to_string(index=False) if len(r) else "ninguna")


def prueba():
    assert clave("Mouse LOGITECH G-203 Lightsync") == clave("Logitech G203 RGB") == "logitech g203"
    assert clave("Cucharilla 12PZAS Tramontina") is None
    assert clave("Memoria Kingston 16GB 3200MHz") is None and clave("Mouse genérico X200") is None
    print("prueba: bien")


if __name__ == "__main__":
    prueba() if sys.argv[1:] == ["prueba"] else main()
