"""Historial de precios de cinco cadenas y un índice propio, desde el archivo diario de Mauricio Foronda.

  python precios.py          datos/historial_precios.parquet (mediana por mes) y datos/indice_precios.csv
  python precios.py prueba

Fuente: github.com/mauforonda/precios, doi 10.5281/zenodo.25583114, licencia CC BY 4.0. Hay que citarla al publicar.

Índice: de un mes al siguiente se comparan solo los productos que están en los dos, con el promedio geométrico de sus
cambios, y los meses se encadenan. Todos los productos pesan igual; el INE pesa según lo que gasta la gente. No es la misma canasta.
"""
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

AQUI = Path(__file__).parent
DATOS = AQUI / "datos"
FUENTE = AQUI.parents[1] / "mauforonda" / "precios" / "data"
IPC = AQUI.parents[1] / "mauforonda" / "indicadores_economicos" / "inflacion" / "datos" / "ine_ipc_divisiones.csv"
ALIMENTOS = ["Abarrotes", "Bebidas", "Lácteos", "Lácteos y Derivados", "Carnes", "Frutas y Verduras", "Congelados", "Fiambres", "Panadería"]


def meses():
    c = duckdb.connect()
    c.execute(f"""create view t as
        select 'hipermaxi' tienda, id_producto::varchar id, fecha::date fecha, precio, oferta
            from read_csv('{FUENTE}/hipermaxi/*/20*.csv', union_by_name=true)
        union all by name select split_part(filename, '/', -3) tienda, id_producto::varchar id, fecha::date fecha, precio
            from read_csv(['{FUENTE}/fidalga/precios/20*.csv', '{FUENTE}/farmacorp/precios/20*.csv', '{FUENTE}/multicenter/precios/20*.csv',
                           '{FUENTE}/icnorte/precios/20*.csv'], union_by_name=true, filename=true)""")
    c.execute("""create table m as select tienda, id, strftime(fecha, '%Y-%m') mes, median(precio) precio, avg(oferta) oferta,
        max(fecha) ultimo from t where precio > 0 group by all""")
    p = " union all ".join(f"select '{t}' tienda, id_producto::varchar id, producto nombre, categoria from read_csv('{FUENTE}/{t}/productos.csv')"
                           for t in ("hipermaxi", "fidalga", "farmacorp", "multicenter", "icnorte"))
    return c.execute(f"select m.*, p.nombre, p.categoria from m left join ({p}) p using (tienda, id) order by tienda, id, mes").df()


def indice(d):
    """d: id, mes, precio. Devuelve mes -> índice encadenado, 100 en el primer mes.

    Un producto que falta un tiempo y vuelve cuenta como sin cambio mientras falta, y con todo su cambio el mes en que vuelve."""
    p = d.pivot_table(index="mes", columns="id", values="precio")
    cambio = np.log(p.ffill().where(p.bfill().notna())).diff()
    cambio = cambio.where(cambio.abs() < np.log(3))       # saltos de más de 3 veces: otro tamaño o error de carga
    r = 100 * np.exp(cambio.mean(axis=1).fillna(0).cumsum())
    return pd.DataFrame(dict(indice=r, productos=cambio.notna().sum(axis=1)))


def main():
    d = meses()
    d.to_parquet(DATOS / "historial_precios.parquet", index=False)
    h = d[(d["tienda"] == "hipermaxi") & (d["mes"] >= "2024-08")]       # julio de 2024 tiene solo cuatro días
    print(h.drop_duplicates("id")["categoria"].value_counts().head(25).to_dict())
    partes = [indice(h[h["categoria"].isin(ALIMENTOS)]).assign(serie="Hipermaxi, alimentos y bebidas")]
    for cat, g in h.groupby("categoria"):
        if g["id"].nunique() >= 150:
            partes.append(indice(g).assign(serie=cat))
    i = pd.read_csv(IPC)
    i = i[i["division"] == "Alimentos y bebidas no alcohólicas"].assign(mes=lambda x: x["fecha"].str[:7]).query("mes >= '2024-08'").set_index("mes")
    oficial = i["mensual"].where(i.index > "2024-08", 0)
    partes.append(pd.DataFrame(dict(indice=100 * (1 + oficial / 100).cumprod(), productos=0)).assign(serie="INE, alimentos y bebidas"))
    pd.concat(partes).round(2).rename_axis("mes").to_csv(DATOS / "indice_precios.csv")
    f = pd.concat(partes).reset_index(names="mes").pivot(index="mes", columns="serie", values="indice")
    print(f.iloc[::3].round(1).T.to_string(), "\n", f.iloc[-1].round(1).to_string())
    print(d.groupby("tienda").agg(productos=("id", "nunique"), desde=("mes", "min"), hasta=("mes", "max")).to_string())


def prueba():
    d = pd.DataFrame([("a", "1", 10), ("a", "2", 20), ("b", "1", 10), ("b", "2", 5), ("c", "2", 8), ("c", "3", 8)], columns=["id", "mes", "precio"])
    r = indice(d)["indice"].round(4).tolist()
    assert r == [100, 100, 100]          # uno se duplica y otro baja a la mitad; el nuevo no mueve el índice
    # si un producto falta un mes y vuelve más caro, el alza no se pierde
    r = indice(pd.DataFrame([("a", "1", 10), ("a", "3", 20), ("b", "1", 10), ("b", "2", 10), ("b", "3", 10)], columns=["id", "mes", "precio"]))["indice"].round(1).tolist()
    assert r == [100, 100, 141.4], r
    # y si todos suben 10% por mes, faltar un mes no cambia el índice
    r = indice(pd.DataFrame([("a", "1", 10), ("a", "3", 12.1), ("b", "1", 10), ("b", "2", 11), ("b", "3", 12.1)], columns=["id", "mes", "precio"]))["indice"].round(1).tolist()
    assert r[-1] == 121, r
    # un salto de cinco veces es otro tamaño, no un alza
    r = indice(pd.DataFrame([("a", "1", 10), ("a", "2", 50), ("b", "1", 10), ("b", "2", 11)], columns=["id", "mes", "precio"]))["indice"].round(1).tolist()
    assert r == [100, 110], r
    print("prueba: bien")


if __name__ == "__main__":
    prueba() if sys.argv[1:] == ["prueba"] else main()
