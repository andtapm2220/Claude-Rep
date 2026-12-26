"""Pasa todo lo leído a cuatro libros de Excel, en `libros/`.

    python excel.py             # los cuatro
    python excel.py productos   # uno: productos, precios, importaciones o empresas
    python excel.py prueba      # abre los libros hechos y compara con los datos

Una tabla por hoja, con encabezado en la primera fila, para filtrar o hacer dinámicas sin tocar nada.
El color del encabezado dice qué es cada columna: azul leído, verde cálculo, naranja supuesto.
"""
import json
import re
import sys
from pathlib import Path

import duckdb
import pandas as pd
import xlsxwriter
from xlsxwriter.utility import xl_col_to_name as letra

import buscador
import fichas
from catalogo import NO_TIENDA
from ventas import confiable

AQUI = Path(__file__).parent
DATOS, LIBROS = AQUI / "datos", AQUI / "libros"
COLOR = {"L": "#1F4E79", "C": "#2E6B3E", "S": "#B45309"}
FORMATO = {"": {}, "n": {"num_format": "#,##0"}, "d": {"num_format": "#,##0.00"}, "%": {"num_format": "0%"},
           "f": {"num_format": "dd/mm/yyyy"}, "fh": {"num_format": "dd/mm/yyyy hh:mm"}, "u": {"font_color": "#0563C1", "underline": 1}}
CADENAS = ["hipermaxi", "fidalga", "farmacorp", "amarket.com.bo", "compro.bo", "multicenter"]
ORDEN = ["Subió el precio", "Bajó el precio", "Bajó el stock", "Se agotó", "Volvió a haber", "Subió el stock", "Producto nuevo", "Ya no está"]
RUBROS_MAPA = {"fashion and apparel store": "Ropa y moda", "hardware home and garden store": "Ferretería, hogar y jardín",
    "food and beverage store": "Alimentos y bebidas", "shopping": "Comercio en general", "electronics store": "Electrónica",
    "vehicle parts store": "Repuestos de vehículos", "pharmacy and drug store": "Farmacia", "books music and video store": "Libros, música y video",
    "personal care and beauty store": "Belleza y cuidado personal", "flowers and gifts store": "Flores y regalos",
    "arts crafts and hobby store": "Arte y manualidades", "sporting goods store": "Deportes", "auto dealer": "Venta de autos",
    "shopping mall": "Centro comercial", "specialty store": "Tienda especializada", "vehicle dealer": "Venta de vehículos",
    "toys and games store": "Juguetes", "warehouse club store": "Mayorista", "animal and pet store": "Mascotas",
    "convenience store": "Tienda de barrio", "musical instrument and pro audio s…": "Instrumentos y audio", "second hand store": "Segunda mano",
    "farmers market": "Mercado campesino", "department store": "Tienda por departamentos", "office supply store": "Artículos de oficina",
    "superstore": "Hipermercado", "discount store": "Tienda de descuento", "market": "Mercado"}


class Libro:
    def __init__(self, nombre):
        LIBROS.mkdir(exist_ok=True)
        self.ruta = LIBROS / nombre
        self.w = xlsxwriter.Workbook(self.ruta, {"strings_to_urls": False, "strings_to_formulas": False, "strings_to_numbers": False, "nan_inf_to_errors": False})
        self.w.formats[0].set_font_name("Arial")
        self.w.formats[0].set_font_size(10)
        self.f = {k: self.w.add_format({"font_name": "Arial", "font_size": 10, **v}) for k, v in FORMATO.items()}
        self.cab = {k: self.w.add_format({"font_name": "Arial", "font_size": 10, "bold": True, "font_color": "white", "bg_color": c,
                                          "text_wrap": True, "valign": "vcenter", "border": 1, "border_color": "white"}) for k, c in COLOR.items()}
        self.inicio, self.hojas = self.w.add_worksheet("Inicio"), []

    def hoja(self, nombre, para, columnas, filas, fijas=1):
        """columnas: (título, ancho, formato, L/C/S). En una fila, '=…' es fórmula con {r} por número de fila, como (fórmula, valor)."""
        h, n = self.w.add_worksheet(nombre), 0
        h.set_row(0, 44)
        for c, (titulo, ancho, f, tipo) in enumerate(columnas):
            h.set_column(c, c, ancho, self.f[f])
            h.write_string(0, c, titulo, self.cab[tipo])
        formatos = [self.f[x[2]] for x in columnas]
        for n, fila in enumerate(filas, 1):
            for c, v in enumerate(fila):
                if v is None or v is pd.NA or v is pd.NaT or v != v or v == "":
                    continue
                if isinstance(v, tuple):
                    h.write_formula(n, c, v[0].replace("{r}", str(n + 1)), formatos[c], "" if v[1] is None or v[1] != v[1] else v[1])
                elif isinstance(v, str):
                    h.write_string(n, c, v[:32000], formatos[c])
                elif hasattr(v, "year"):
                    h.write_datetime(n, c, pd.Timestamp(v).to_pydatetime(), formatos[c])
                else:
                    h.write_number(n, c, float(v), formatos[c])
        h.freeze_panes(1, fijas)
        h.autofilter(0, 0, max(n, 1), len(columnas) - 1)
        self.hojas.append((nombre, para, n))

    def cerrar(self, titulo, notas, dolar=None):
        h, a = self.inicio, lambda **k: self.w.add_format({"font_name": "Arial", "font_size": 10, "valign": "top", **k})
        h.hide_gridlines(2)
        h.set_column(0, 0, 26), h.set_column(1, 1, 88), h.set_column(2, 2, 12)
        h.write(0, 0, titulo, a(bold=True, font_size=16))
        h.write(1, 0, "Para buscar: abre una hoja, toca la flecha del encabezado y escribe en el cuadro de búsqueda.", a())
        for c, t in enumerate(("Hoja", "Qué tiene", "Filas")):
            h.write(3, c, t, self.cab["L"])
        for i, (n, para, filas) in enumerate(self.hojas, 4):
            h.write_url(i, 0, f"internal:'{n}'!A1", a(font_color="#0563C1", underline=1), n)
            h.write(i, 1, para, a(text_wrap=True))
            h.write_formula(i, 2, f"=COUNTA('{n}'!A:A)-1", a(num_format="#,##0"), filas)
        i = 5 + len(self.hojas)
        if dolar:
            h.write(i, 0, "Dólar paralelo, venta (Bs)", a(bold=True)), h.write(i, 1, dolar[0], a(num_format="0.00", align="left", font_color="#0000FF"))
            h.write(i + 1, 1, f"Leído el {dolar[1]}. Solo convierte los precios que la tienda publica en dólares; si lo cambias, se recalculan.", a())
            self.w.define_name("dolar", f"=Inicio!$B${i + 1}")
            i += 3
        h.write(i, 0, "Color del encabezado", a(bold=True))
        for k, t in (("L", "Leído: está así en la fuente"), ("C", "Cálculo: sale de datos leídos"), ("S", "Supuesto: es una estimación, no un conteo")):
            h.write(i, 1, t, self.cab[k])
            i += 1
        i += 1
        h.write(i, 0, "Ten en cuenta", a(bold=True))
        for t in notas:
            h.write(i, 1, t, a(text_wrap=True))
            i += 1
        self.w.close()
        print(f"{self.ruta.name}: {self.ruta.stat().st_size / 1e6:.1f} MB; " + ", ".join(f"{n} {x:,}" for n, _, x in self.hojas), flush=True)


def enlace(u):
    """HYPERLINK y no enlace de celda: Excel solo admite 65.530 de esos por hoja, y 255 letras en la fórmula."""
    u = str(u) if isinstance(u, str) else ""
    if not re.match(r"https?://", u):
        return None
    return u if len(u) > 250 or '"' in u else (f'=HYPERLINK("{u}","Abrir")', "Abrir")


def fecha(x):
    """Fecha de verdad, o el texto tal cual si la fuente la escribió mal ('8//9/2026')."""
    x = str(x or "").strip()
    f = pd.to_datetime(x[:10], format="%Y-%m-%d" if re.match(r"\d{4}-", x) else "%d/%m/%Y", errors="coerce")
    return f if f is not pd.NaT and 2000 <= f.year <= 2050 else x


def categoria(x):
    return " > ".join(y for y in str(x).split("/") if y) if isinstance(x, str) and x.startswith("/") else x


def cambio(ahora, antes, va, vb):
    return f'=IF(AND(N({antes})>0,N({ahora})>0),{ahora}/{antes}-1,"")', va / vb - 1 if va and vb and va > 0 and vb > 0 else None


# --- Libro 1: productos ---

def cambios(validas):
    """Un renglón por cada cosa que cambió entre dos lecturas propias."""
    archivos = [str(f) for f in DATOS.glob("*/2*T*.parquet") if f.parent.name != "ranking"]
    d = duckdb.execute("""with e as (select split_part(filename, '/', -2) tienda, * from read_parquet($1, union_by_name=true, filename=true))
        select tienda, id, nombre, url, evento, precio, stock, disponible, momento, lag(precio) over w pa, lag(stock) over w sa,
            lag(disponible) over w da, lag(momento) over w ma, min(momento) over (partition by tienda) primera
        from e window w as (partition by tienda, id order by momento)""", [archivos]).df()
    d = d[d["tienda"].isin(validas)]
    buenas = {t for t, g in d.groupby("tienda") if confiable(g["stock"].dropna())}
    b = pd.read_csv(DATOS / "corridas.csv")
    enteras = b.groupby("tienda").agg(c=("completo", "min"), p=("plataforma", lambda x: "generico" in set(x)))
    enteras = set(enteras[enteras["c"].astype(bool) & ~enteras["p"]].index)       # sin lecturas a medias: ahí faltar no es irse
    filas = []
    for r in d[d["momento"] > d["primera"]].itertuples():
        def pon(que, a, b):
            filas.append([r.tienda, r.nombre, que, a, b, r.ma, r.momento, r.url])
        if r.evento == "cambio":
            if r.pa > 0 and r.precio > 0 and r.pa != r.precio and not (r.tienda == "bgamer.pro" and not (r.disponible is True and r.da is True)):
                pon("Subió el precio" if r.precio > r.pa else "Bajó el precio", r.pa, r.precio)
            if r.tienda in buenas and r.stock == r.stock and r.sa == r.sa and r.stock != r.sa:
                pon("Bajó el stock" if r.stock < r.sa else "Subió el stock", r.sa, r.stock)
            if r.disponible is not pd.NA and r.da is not pd.NA and r.disponible != r.da:
                pon("Volvió a haber" if r.disponible else "Se agotó", None, None)
        elif r.tienda in enteras and r.evento in ("alta", "baja"):
            pon("Producto nuevo" if r.evento == "alta" else "Ya no está", None, None)
    return pd.DataFrame(filas, columns="tienda nombre que antes ahora leido_antes leido url".split()).sort_values(["que", "tienda", "nombre"], key=lambda s: s.map(ORDEN.index) if s.name == "que" else s)


def tiendas(d, cam):
    b = pd.read_csv(DATOS / "corridas.csv")
    u = b.sort_values("momento").groupby("tienda").agg(plataforma=("plataforma", "last"), leidos=("productos", "max"), lecturas=("momento", "size"),
        solicitudes=("solicitudes", "sum"), segundos=("segundos", "sum"), ultima=("momento", "last"), nota=("nota", "last"))
    c = d.groupby("tienda").agg(limpios=("id", "size"), precio=("precio", "count"), mediano=("bs", "median"), stock=("stock", "count"), piso=("piso", "sum"))
    u = u.join(c).join(cam.groupby("tienda").size().rename("cambios")).join(pd.read_csv(AQUI / "tiendas.csv").set_index("tienda")["url"]).reset_index()

    def estado(r):
        if r.leidos > 0:
            return "Muestra, no vende en línea" if r.tienda in NO_TIENDA else "Leída"
        if re.search(r"\b40[135]\b|Bloqueado", str(r.nota)):
            return "No deja consultar"
        return "No abrió" if "Error" in str(r.nota) else "Sin productos a la vista"
    u["estado"] = [estado(r) for r in u.itertuples()]
    return u.sort_values(["estado", "limpios"], ascending=[True, False], key=lambda s: s if s.name != "estado" else s.ne("Leída"))


def productos():
    d, dolar, fecha = buscador.cargar()
    d["rubro_n"] = [buscador.RUBROS[int(r)][0] if r == r and r is not None and r >= 0 else "" for r in d["rubro"]]
    con = d[d["bs"].notna() & d["disponible"].ne(False)]
    g = con.groupby("grupo").agg(n=("empresa", "nunique"), minimo=("bs", "min"), maximo=("bs", "max"))
    d = d.join(g, on="grupo")
    d["n"] = d["n"].fillna(1)
    L = Libro("1_Productos.xlsx")

    orden = d.sort_values(["n", "grupo", "bs"], ascending=[False, True, True])
    L.hoja("Productos", "Todo lo que se leyó en las tiendas, una fila por producto y tienda. Primero lo que está en más tiendas.",
        [("Producto", 58, "", "L"), ("Tienda", 22, "", "L"), ("Precio", 11, "d", "L"), ("Moneda", 9, "", "L"), ("Precio en Bs", 11, "d", "C"), ("Precio antes de la rebaja", 11, "d", "L"),
         ("¿Hay?", 8, "", "L"), ("Stock a la vista", 9, "n", "L"), ("Vendidos, mínimo", 10, "n", "C"), ("Vendidos, estimado", 10, "n", "S"),
         ("Tiendas que lo tienen", 10, "n", "C"), ("Precio más bajo entre tiendas", 12, "d", "C"), ("Marca", 18, "", "L"), ("Rubro", 22, "", "C"), ("Categoría de la tienda", 26, "", "L"),
         ("Código de barras", 15, "", "L"), ("Leído", 12, "f", "L"), ("Página", 9, "u", "L"), ("Nº de producto", 10, "", "C")],
        ([r.nombre, r.tienda, r.precio, {"BOB": "Bs"}.get(r.moneda, r.moneda) if r.precio == r.precio else None, ("=ROUND(C{r}*dolar,2)", round(r.bs, 2)) if r.moneda == "USD" and r.precio == r.precio else r.bs,
          r.precio_lista if r.precio_lista > r.precio else None, None if r.disponible is pd.NA else "Sí" if r.disponible else "Agotado", r.stock, r.piso, r.central,
          r.n, r.minimo if r.n > 1 else None, r.marca, r.rubro_n, categoria(r.categoria), r.ean, r.momento.normalize(), enlace(r.url), r.grupo] for r in orden.itertuples()))

    x = con[con["grupo"].isin(g[g["n"] > 1].index)].sort_values("bs")
    nombre = x.drop_duplicates("grupo").set_index("grupo")
    ultimo = x.drop_duplicates("grupo", keep="last").set_index("grupo")
    por = {t: y.groupby("grupo")["bs"].min() for t, y in x[x["tienda"].isin(CADENAS)].groupby("tienda")}
    m = g[g["n"] > 1].assign(p=lambda t: t["maximo"] / t["minimo"]).sort_values(["n", "p"], ascending=False)
    L.hoja("Comparar precios", "El mismo producto en 2 o más tiendas: dónde está más barato, dónde más caro y cuánto cambia. Solo lo que hay a la venta.",
        [("Producto", 58, "", "L"), ("Tiendas", 9, "n", "C"), ("Precio más bajo (Bs)", 11, "d", "C"), ("Dónde", 22, "", "L"), ("Precio más alto (Bs)", 11, "d", "C"), ("Dónde", 22, "", "L"),
         ("Diferencia (Bs)", 11, "d", "C"), ("Diferencia", 10, "%", "C"), *[(t.removesuffix(".com.bo").removesuffix(".bo").title() + " (Bs)", 11, "d", "L") for t in CADENAS],
         ("Rubro", 22, "", "C"), ("Página del más barato", 11, "u", "L"), ("Nº de producto", 10, "", "C")],
        ([nombre.nombre[k], r.n, r.minimo, nombre.tienda[k], r.maximo, ultimo.tienda[k], ("=E{r}-C{r}", r.maximo - r.minimo), ("=E{r}/C{r}-1", r.p - 1),
          *[por[t].get(k) if t in por else None for t in CADENAS], nombre.rubro_n[k], enlace(nombre.url[k]), k] for k, r in zip(m.index, m.itertuples())))

    v = pd.read_parquet(DATOS / "ventas_por_producto.parquet").assign(id=lambda t: t["id"].astype(str))
    v = v[v["piso"] > 0].drop_duplicates(["tienda", "id"]).merge(d[["tienda", "id", "bs", "url"]], on=["tienda", "id"], how="left")
    real = pd.read_csv(DATOS / "contador_bgamer.pro.csv").assign(id=lambda t: t["id"].astype(str), tienda="bgamer.pro")[["tienda", "id", "real"]]
    v = v.merge(real, on=["tienda", "id"], how="left").sort_values(["puesto", "piso", "tienda"], ascending=[True, False, True])
    L.hoja("Más vendidos", "Unidades vendidas desde que abrió cada tienda, deducidas del orden de su catálogo. Primero el número 1 de cada tienda.",
        [("Producto", 58, "", "L"), ("Tienda", 24, "", "L"), ("Puesto en su tienda", 10, "n", "L"), ("Vendidos, mínimo", 11, "n", "C"), ("Vendidos, estimado", 11, "n", "S"),
         ("Vendidos según la tienda", 12, "n", "L"), ("Precio en Bs", 11, "d", "L"), ("Categoría de la tienda", 30, "", "L"), ("Página", 9, "u", "L")],
        ([r.nombre, r.tienda, r.puesto, r.piso, r.central, r.real, r.bs, categoria(r.categoria), enlace(r.url)] for r in v.itertuples()))

    cam = cambios(set(d["tienda"]))
    L.hoja("Cambios", "Lo que cambió entre dos lecturas nuestras: precios, stock, agotados, nuevos y retirados. Crece con cada lectura.",
        [("Producto", 58, "", "L"), ("Tienda", 22, "", "L"), ("Qué cambió", 17, "", "C"), ("Antes", 11, "d", "L"), ("Ahora", 11, "d", "L"), ("Diferencia", 11, "d", "C"), ("Diferencia %", 11, "%", "C"),
         ("Lectura anterior", 17, "fh", "L"), ("Última lectura (UTC)", 17, "fh", "L"), ("Página", 9, "u", "L")],
        ([r.nombre, r.tienda, r.que, r.antes, r.ahora, ("=E{r}-D{r}", r.ahora - r.antes) if r.antes == r.antes else None, ("=E{r}/D{r}-1", r.ahora / r.antes - 1) if r.antes == r.antes and r.antes else None,
          r.leido_antes, r.leido, enlace(r.url)] for r in cam.itertuples()))

    u = tiendas(d, cam)
    L.hoja("Tiendas", "Los sitios que visitó el programa: qué se sacó de cada uno, cuántas consultas costó y cuáles no se pudieron leer.",
        [("Tienda", 28, "", "L"), ("Resultado", 26, "", "C"), ("Productos leídos", 11, "n", "L"), ("Productos en la hoja", 11, "n", "C"), ("Con precio", 10, "n", "C"), ("Precio mediano (Bs)", 11, "d", "C"),
         ("Con stock a la vista", 10, "n", "C"), ("Vendidos, mínimo", 11, "n", "C"), ("Cambios detectados", 11, "n", "C"), ("Lecturas", 9, "n", "L"), ("Consultas hechas", 10, "n", "L"),
         ("Minutos", 9, "n", "L"), ("Sistema", 14, "", "L"), ("Última lectura (UTC)", 17, "fh", "L"), ("Sitio", 9, "u", "L")],
        ([r.tienda, r.estado, r.leidos, r.limpios, r.precio, r.mediano, r.stock if r.stock else None, r.piso if r.piso else None, r.cambios, r.lecturas, r.solicitudes, r.segundos / 60,
          "" if r.plataforma == "generico" and not r.leidos else {"generico": "página por página"}.get(r.plataforma, r.plataforma), pd.Timestamp(r.ultima), enlace(r.url)] for r in u.itertuples()))
    L.cerrar("Productos en tiendas de Bolivia", [
        f"El programa visitó {len(u)} sitios con {int(u['solicitudes'].sum()):,} consultas entre el 25 y el 26 de diciembre de 2026.".replace(",", "."),
        "Hipermaxi no lo leímos nosotros: sale del archivo diario de Mauricio Foronda (github.com/mauforonda/precios, CC BY 4.0). El resto se leyó en la página de cada tienda.",
        "Unir el mismo producto entre tiendas es automático y a veces falla: en dos muestras revisadas a mano, 99 de 105 estaban bien. Si la diferencia de precio es enorme, abre las páginas: puede ser otra variante.",
        "'Vendidos, mínimo' no es el total: es lo menos que pudo venderse. Se comprobó en una sola tienda, bgamer.pro, que sí publica su contador.",
        "Farmacorp y Amarket tienen casi el mismo catálogo y los mismos precios.",
        "No está lo que se vende en mercados, ferias ni tiendas sin página."], (dolar, str(fecha)[:10]))


# --- Libro 2: precios mes a mes ---

def precios():
    m = duckdb.execute(f"""select tienda, id, mes, precio, nombre, categoria from '{DATOS}/historial_precios.parquet'
        qualify max(mes) over (partition by tienda, id) >= '2026-11' and count(*) over (partition by tienda, id) >= 6""").df()
    info = m.sort_values("mes").groupby(["tienda", "id"]).agg(nombre=("nombre", "last"), categoria=("categoria", "last"))
    L = Libro("2_Precios_mes_a_mes.xlsx")
    for t, titulo in (("hipermaxi", "Hipermaxi"), ("farmacorp", "Farmacorp"), ("multicenter", "Multicenter"), ("fidalga", "Fidalga")):
        p = m[m["tienda"] == t].pivot(index="id", columns="mes", values="precio")
        p = p.loc[info.loc[t].loc[p.index].sort_values(["categoria", "nombre"], key=lambda s: s.str.lower()).index]
        ms, base = list(p.columns), 5
        ult, col = ms[-1], {x: letra(base + i) for i, x in enumerate(ms)}
        ano, seis = f"{int(ult[:4]) - 1}{ult[4:]}", (pd.Period(ult) - 6).strftime("%Y-%m")

        def filas():
            for k, f in p.iterrows():
                x = info.loc[(t, k)]
                yield [x["nombre"], categoria(x["categoria"]), *[(cambio(f"{col[ult]}{{r}}", f"{col[a]}{{r}}", f[ult], f[a])) for a in (seis, ano)],
                       cambio(f"{col[ult]}{{r}}", f"{col[ms[0]]}{{r}}", f[ult], f[ms[0]]), *f]
        L.hoja(titulo, f"{len(p):,} productos, precio en bolivianos de cada mes desde {ms[0]}.".replace(",", "."),
            [("Producto", 52, "", "L"), ("Sección", 22, "", "L"), ("Cambio en 6 meses", 10, "%", "C"), ("Cambio en un año", 10, "%", "C"), (f"Cambio desde {ms[0]}", 11, "%", "C"),
             *[(x, 9, "d", "C") for x in ms]], filas())
    L.cerrar("Precios mes a mes", ["Fuente: archivo diario de Mauricio Foronda (github.com/mauforonda/precios, doi 10.5281/zenodo.25583114, CC BY 4.0). Hay que citarlo si se publica.",
        "Cada celda es la mediana de los precios diarios del mes. En Hipermaxi junta La Paz, Cochabamba y Santa Cruz.",
        "Solo productos con 6 meses o más de historia y que seguían a la venta en noviembre o diciembre de 2026.", "Celda vacía: ese mes no se vio el producto."])


# --- Libro 3: importaciones ---

def mensual(L, nombre, para, d, columnas, unidad):
    """d: índice con las columnas de texto, una columna por mes. Suma 12 meses y compara con los 12 anteriores."""
    ms = list(d.columns)
    n, k = len(ms), len(columnas)
    a, b = (letra(k + 3 + n - 12), letra(k + 3 + n - 1)), (letra(k + 3 + n - 24), letra(k + 3 + n - 13))
    s, v = d.iloc[:, -12:].sum(axis=1), d.iloc[:, -24:-12].sum(axis=1)
    d = d.loc[s.sort_values(ascending=False).index]
    L.hoja(nombre, para, [*columnas, (f"12 meses hasta {ms[-1]} ({unidad})", 15, "n", "C"), (f"12 meses anteriores ({unidad})", 15, "n", "C"), ("Cambio", 10, "%", "C"),
                          *[(m, 12, "n", "L") for m in ms]],
        ([*(i if isinstance(i, tuple) else (i,)), (f"=SUM({a[0]}{{r}}:{a[1]}{{r}})", s[i]), (f"=SUM({b[0]}{{r}}:{b[1]}{{r}})", v[i]),
          cambio(f"{letra(k)}{{r}}", f"{letra(k + 1)}{{r}}", s[i], v[i]), *[x if x else None for x in f]] for i, f in zip(d.index, d.itertuples(index=False))), k)


def importaciones():
    c, L = duckdb.connect(), Libro("3_Importaciones.xlsx")
    c.execute(f"""create table ine as select lpad(cast(nandina as varchar), 10, '0') cod, desnan, despai, kilos, fro usd, format('{{}}-{{:02d}}', gestion, mes) mes
        from read_parquet('{DATOS}/importaciones/ine_*.parquet')""")
    rub, _ = buscador.importaciones()
    r = pd.DataFrame({(x["n"], x["c"]): dict(x["m"]) for x in rub}).T.sort_index(axis=1)
    mensual(L, "Por rubro", "58 rubros de consumo, valor importado cada mes. El rubro agrupa códigos de aduana elegidos por nosotros.", r,
            [("Rubro", 30, "", "S"), ("Códigos de aduana", 24, "", "S")], "USD")
    p = c.execute("""pivot (select cod, any_value(desnan) over (partition by cod) n, mes, usd from ine) on mes using sum(usd) group by cod, n""").df().set_index(["n", "cod"])
    mensual(L, "Por producto y mes", "Los códigos de aduana de 10 dígitos, valor importado cada mes.", p[sorted(p.columns)],
            [("Producto según la aduana", 58, "", "L"), ("Código", 13, "", "L")], "USD")
    q = c.execute("""with f as (select strftime(max(mes || '-01')::date - interval 11 month, '%Y-%m') a, strftime(max(mes || '-01')::date - interval 23 month, '%Y-%m') b from ine)
        select any_value(desnan) n, cod, despai, sum(usd) filter (where mes >= a) u, sum(kilos) filter (where mes >= a) kg, sum(usd) filter (where mes >= b and mes < a) v
        from ine, f group by cod, despai having u > 0 or v > 0 order by u desc nulls last""").df()
    L.hoja("Por producto y país", "De qué país vino cada producto en los últimos 12 meses, con kilos y dólares por kilo.",
        [("Producto según la aduana", 58, "", "L"), ("Código", 13, "", "L"), ("País de origen", 24, "", "L"), ("12 meses hasta oct 2026 (USD)", 15, "n", "C"), ("Kilos", 14, "n", "C"), ("USD por kilo", 11, "d", "C"),
         ("12 meses anteriores (USD)", 15, "n", "C"), ("Cambio", 10, "%", "C")],
        ([x.n, x.cod, x.despai.title(), x.u, x.kg, ('=IF(N(E{r})>0,D{r}/E{r},"")', x.u / x.kg) if x.kg and x.kg > 0 and x.u == x.u else None, x.v, cambio("D{r}", "G{r}", x.u, x.v)] for x in q.itertuples()), 1)
    y = c.execute(f"""select * from (pivot (select left(cod, 4) partida, gestion, usd, first(desnan) over (partition by left(cod, 4) order by total desc) n from (
            select lpad(cast(nandina as varchar), 10, '0') cod, gestion, any_value(desnan) desnan, sum(fro) usd, sum(sum(fro)) over (partition by lpad(cast(nandina as varchar), 10, '0')) total
            from read_parquet(['{DATOS}/mercado/ine_20*.parquet', '{DATOS}/importaciones/ine_*.parquet'], union_by_name=true) group by 1, 2)) on gestion using sum(usd) group by partida, n)""").df()
    anios = sorted(x for x in y.columns if x.isdigit())
    y = y.sort_values(anios[-2], ascending=False)
    ini, fin = letra(4), letra(4 + len(anios) - 2)
    L.hoja("Por año desde 2004", "Valor importado cada año, por partida de 4 dígitos. Sirve para ver historia larga.",
        [("Producto principal de la partida", 58, "", "C"), ("Partida", 10, "", "L"), (f"{anios[-2]} contra {anios[-3]}", 11, "%", "C"), (f"{anios[-2]} contra {anios[0]}", 11, "%", "C"),
         *[(a if a != anios[-1] else f"{a} (enero a octubre)", 15, "n", "L") for a in anios]],
        ([x["n"], x["partida"], cambio(f"{fin}{{r}}", f"{letra(4 + len(anios) - 3)}{{r}}", x[anios[-2]], x[anios[-3]]), cambio(f"{fin}{{r}}", f"{ini}{{r}}", x[anios[-2]], x[anios[0]]), *[x[a] for a in anios]] for _, x in y.iterrows()), 2)

    nom = fichas.nandina_nombres()
    e = pd.read_parquet(DATOS / "importadores" / "peru_bolivia.parquet")
    e = e[(e["fecha"] >= "2026") & ~e["exportador"].fillna("").map(fichas.parece_persona) & ~e["exportador"].fillna("").str.contains("PERSONA NATURAL|UNIPERSONAL", case=False)]
    e = e.assign(producto=[nom.get(x[:8]) or nom.get(x[:6]) or "" for x in e["nandina"].astype(str)], dia=pd.to_datetime(e["fecha"], format="%Y%m%d", errors="coerce")).sort_values("fob", ascending=False)
    L.hoja("Embarques desde Perú", "Qué empresa peruana mandó qué a Bolivia, embarque por embarque. La aduana no publica al comprador boliviano.",
        [("Empresa que exporta", 42, "", "L"), ("Producto según la aduana", 58, "", "L"), ("Código", 13, "", "L"), ("Fecha", 12, "f", "L"), ("Valor FOB (USD)", 14, "d", "L"), ("Kilos", 12, "d", "L"), ("USD por kilo", 11, "d", "C")],
        ([x.exportador, x.producto, x.nandina, x.dia, x.fob, x.kilos, ('=IF(N(F{r})>0,E{r}/F{r},"")', x.fob / x.kilos) if x.kilos > 0 else None] for x in e.itertuples()))
    g = pd.read_parquet(DATOS / "importadores" / "paraguay_2026_NOVIEMBRE.parquet").sort_values("fob", ascending=False)
    L.hoja("Embarques desde Paraguay", "Lo que salió de Paraguay a Bolivia en noviembre de 2026, con la marca cuando figura.",
        [("Producto según la aduana", 58, "", "L"), ("Marca", 24, "", "L"), ("Código", 13, "", "L"), ("País de origen", 24, "", "L"), ("Vía", 14, "", "L"), ("Valor FOB (USD)", 14, "d", "L"), ("Kilos", 12, "d", "L")],
        ([nom.get(str(x.nandina)[:8]) or nom.get(str(x.nandina)[:6]) or "", x.marca, str(x.nandina), str(x.origen or "").split(" - ")[-1].title(), str(x.via or "").capitalize(), x.fob, x.kilos] for x in g.itertuples()))
    h = c.execute(f"""pivot (select lpad(cast(item_sa as varchar), 8, '0') cod, format('{{}}-{{:02d}}', gestion, mes) mes, fob from read_parquet('{DATOS}/importaciones/chile_*.parquet')) on mes using sum(fob) group by cod""").df()
    h.insert(0, "n", [nom.get(x[:6]) or "" for x in h["cod"]])
    h = h.set_index(["n", "cod"])
    mensual(L, "Desde Chile", "Lo que Chile declara haber mandado a Bolivia, por código y mes, sin mercadería en tránsito.", h[sorted(h.columns)],
            [("Producto (nombre en la aduana boliviana, 6 dígitos)", 58, "", "C"), ("Código chileno", 13, "", "L")], "USD FOB")
    L.cerrar("Importaciones de Bolivia", [
        "Las hojas 'Por…' salen de la base de importaciones del INE, valor CIF en frontera. Enero de 2024 a octubre de 2026; por año, desde 2004.",
        "No sumes las hojas de Perú, Paraguay y Chile a las del INE: son la misma mercadería vista desde el otro lado.",
        "Perú deja en línea solo las últimas semanas (casi todo es de septiembre a diciembre de 2026), por eso no es el año completo.",
        "Que cada rubro corresponda a esos códigos de aduana es un supuesto nuestro.", "No está lo que entra sin declarar."])


# --- Libro 4: empresas ---

def monto(t):
    """'Bs 254,5 millones' -> 254500000. Ya viene redondeado."""
    x = re.search(r"(-?)\s*([\d.]+(?:,\d+)?)\s*(mil millones|millones|millón|mil)?", str(t or ""))
    return None if not x else (-1 if x[1] or "-" in str(t) else 1) * float(x[2].replace(".", "").replace(",", ".")) * {"mil millones": 1e9, "millones": 1e6, "millón": 1e6, "mil": 1e3}.get(x[3], 1)


def empresas():
    L = Libro("4_Empresas.xlsx")
    f = pd.read_parquet(DATOS / "fichas_empresas.parquet").sort_values("peso", ascending=False)
    n = pd.read_parquet(DATOS / "catalogo.parquet").groupby("tienda").size()
    n.index = [re.sub(r"\.(com|bo|net|org|shop).*$", "", t) for t in n.index]
    n = n[~n.index.duplicated()]

    def filas():
        for r in f.itertuples():
            h = {x["t"]: x["v"] for x in json.loads(r.hechos)}
            red = lambda k: enlace("https://" + str(h[k]).split("; ")[0]) if h.get(k) else None
            sitio = r.sitio if isinstance(r.sitio, str) else ""
            yield [r.empresa, {"BO": "Bolivia", "PE": "Perú"}[r.pais], "; ".join(RUBROS_MAPA.get(x, x) for x in str(h.get("Rubro", "")).split("; ") if x), str(h.get("Municipios", h.get("Departamentos", ""))).replace("Nuestra Señora De La Paz", "La Paz"),
                   monto(h.get("Locales visibles en el mapa")), n.get(re.sub(r"\.(com|bo|net|org|shop).*$", "", sitio)) if sitio else None,
                   monto(h.get("Ingresos operacionales (acumulado de su gestión)")), monto(h.get("Utilidad neta (acumulado de su gestión)")), monto(h.get("Activos")),
                   monto(h.get("Ventas a Bolivia (FOB)")), str(h.get("Producto principal 1", "")).rsplit(": USD", 1)[0], monto(h.get("Importación de medicamentos estimada (sin validar)")),
                   monto(h.get("Registros sanitarios aprobados")), monto(h.get("Marcas solicitadas")), monto(h.get("Anuncios de empleo leídos")), h.get("Operador autorizado por la Aduana"),
                   enlace("https://" + sitio) if sitio else None, red("Facebook"), red("Instagram"), red("Tiktok"), "; ".join(r.fuentes)]
    L.hoja("Empresas", "Una fila por empresa con todo lo que se encontró de ella. Primero las que tienen más información.",
        [("Empresa", 44, "", "L"), ("País", 9, "", "L"), ("Rubro", 28, "", "L"), ("Municipio o departamento", 28, "", "L"), ("Locales en el mapa", 9, "n", "L"), ("Productos en su tienda en línea", 11, "n", "C"),
         ("Ingresos de la gestión (Bs)", 15, "n", "L"), ("Utilidad de la gestión (Bs)", 15, "n", "L"), ("Activos (Bs)", 15, "n", "L"), ("Ventas a Bolivia desde Perú (USD)", 14, "n", "C"), ("Lo que más vende a Bolivia", 44, "", "C"),
         ("Importación de medicamentos (USD)", 14, "n", "S"), ("Registros sanitarios", 10, "n", "L"), ("Marcas solicitadas", 10, "n", "L"), ("Anuncios de empleo", 10, "n", "L"), ("Operador autorizado por la Aduana", 28, "", "L"),
         ("Sitio", 8, "u", "L"), ("Facebook", 9, "u", "L"), ("Instagram", 9, "u", "L"), ("TikTok", 8, "u", "L"), ("Fuentes", 44, "", "L")], filas())
    a = pd.read_parquet(DATOS / "empresas" / "asfi_emisores.parquet")
    a["cuenta"] = a["cuenta"].str.strip()
    a = a.pivot_table(index=["empresa", "cuenta"], columns="corte", values="bs", aggfunc="last", sort=False)
    a = a[sorted(a.columns)]
    L.hoja("Balances", "Cuentas de las empresas que reportan a la ASFI, en bolivianos, por fecha de corte.",
        [("Empresa", 44, "", "L"), ("Cuenta", 50, "", "L"), *[(str(x), 17, "n", "L") for x in a.columns]], ([*i, *v] for i, v in zip(a.index, a.itertuples(index=False))), 2)
    g = pd.read_parquet(DATOS / "registros" / "agemed_precios.parquet").sort_values("comercial")
    num = lambda s: pd.to_numeric(s, errors="coerce")
    L.hoja("Medicamentos y precios", "Medicamentos con precio máximo fijado por AGEMED: quién los trae, de qué país y a cuánto. Lista de 2022.",
        [("Medicamento", 40, "", "L"), ("Genérico", 36, "", "L"), ("Forma", 26, "", "L"), ("Presentación", 34, "", "L"), ("Empresa", 40, "", "L"), ("País de origen", 18, "", "L"),
         ("Precio máximo del importador (Bs)", 13, "d", "L"), ("Precio máximo en farmacia (Bs)", 13, "d", "L")],
        ([r.comercial, r.generico, r.forma, r.presentacion, r.empresa, str(r.pais or "").title(), x, y] for r, x, y in zip(g.itertuples(), num(g["precio_max_importador_bs"]), num(g["precio_max_farmacia_bs"]))))
    g = pd.read_parquet(DATOS / "registros" / "agemed_registros.parquet")
    g = g.assign(f=g["fecha"].map(fecha)).assign(o=lambda t: pd.to_datetime(t["f"], errors="coerce")).sort_values("o", ascending=False)
    persona = lambda s: s.fillna("").map(lambda x: "" if fichas.parece_persona(x) or re.search("PERSONA NATURAL|UNIPERSONAL", x, re.I) else x)
    L.hoja("Registros sanitarios", "Permisos que aprobó AGEMED para vender medicamentos y cosméticos: adelanta lo que va a entrar.",
        [("Empresa", 44, "", "L"), ("Tipo", 16, "", "L"), ("Registro", 20, "", "L"), ("Trámite", 28, "", "L"), ("Fecha", 13, "f", "L"), ("Estado", 14, "", "L"), ("Documento", 11, "u", "L")],
        ([e, r.tipo, r.registro, r.tramite, r.f, r.estado, enlace(r.url)] for e, r in zip(persona(g["empresa"]), g.itertuples())))
    g = pd.read_parquet(DATOS / "registros" / "att_homologados.parquet").sort_values(["tipo", "marca", "modelo"])
    L.hoja("Equipos homologados", "Celulares, routers y otros equipos que la ATT autorizó para Bolivia, con marca y modelo.",
        [("Modelo", 34, "", "L"), ("Marca", 24, "", "L"), ("Tipo", 34, "", "L"), ("Vence", 13, "f", "L"), ("Condición", 14, "", "L"), ("Resolución", 11, "u", "L")],
        ([str(r.modelo or ""), str(r.marca or ""), str(r.tipo or ""), fecha(r.vence), r.condicion, enlace(r.url_resolucion)] for r in g.itertuples()))
    g = pd.read_parquet(DATOS / "empresas" / "senapi_marcas.parquet").sort_values(["fecha_gaceta", "marca"], ascending=[False, True])
    L.hoja("Marcas nuevas", "Marcas que se pidió registrar en Bolivia (SENAPI). No se muestra el titular cuando es una persona.",
        [("Marca", 34, "", "L"), ("Titular", 48, "", "L"), ("País", 8, "", "L"), ("Clase", 8, "", "L"), ("Tipo", 18, "", "L"), ("Fecha de solicitud", 13, "f", "L"), ("Gaceta", 11, "u", "L")],
        ([str(r.marca), t, r.pais, str(r.clase_niza), r.genero, fecha(r.fecha_solicitud), enlace(r.url)] for t, r in zip(persona(g["titular"]), g.itertuples())))
    g = pd.read_parquet(DATOS / "senales" / "empleo.parquet").sort_values("fecha", ascending=False)
    L.hoja("Quién contrata", "Anuncios de trabajo leídos en Trabajito: señal de qué empresa crece y en qué ciudad.",
        [("Empresa", 40, "", "L"), ("Cargo", 48, "", "L"), ("Ciudad", 20, "", "L"), ("Rubro", 28, "", "L"), ("Fecha", 13, "f", "L"), ("Anuncio", 10, "u", "L")],
        ([e, r.cargo, r.ciudad, r.rubro, fecha(r.fecha), enlace(r.url)] for e, r in zip(persona(g["empresa"]), g.itertuples())))
    g = pd.read_csv(DATOS / "universo" / "estimacion_municipios.csv").sort_values("personas", ascending=False)
    L.hoja("Comercios por municipio", "Cuántos negocios se ven en el mapa y cuántos habría en realidad, contando los que no están en internet.",
        [("Municipio", 32, "", "L"), ("Departamento", 16, "", "L"), ("Personas (censo)", 12, "n", "L"), ("Comercios en el mapa", 12, "n", "L"), ("Negocios, mínimo", 12, "n", "S"), ("Negocios, estimado", 12, "n", "S"),
         ("Negocios, máximo", 12, "n", "S"), ("Parte que se ve en el mapa", 12, "%", "C")],
        ([r.municipio.replace("Nuestra Señora De La Paz", "La Paz"), r.departamento, r.personas, r.visibles, r.negocios_bajo, r.negocios_central, r.negocios_alto,
          ('=IF(N(F{r})>0,D{r}/F{r},"")', r.visibles / r.negocios_central if r.negocios_central else None)] for r in g.itertuples()))
    L.cerrar("Empresas", ["Registros públicos (ASFI, AGEMED, ATT, SENAPI, Aduana, SUNAT de Perú), mapas (Overture, diciembre de 2026) y tiendas en línea.",
        "Los montos de la hoja Empresas vienen redondeados y son lo acumulado de su gestión; el detalle está en Balances.",
        "Solo las empresas que reportan a la ASFI publican ventas. De las demás no hay cifra, y no la inventamos.",
        "No se muestran nombres de personas naturales; el filtro es automático y puede dejar pasar alguno.", "Locales en el mapa: los que alguien cargó en internet, no todos los que existen."])


def prueba():
    from openpyxl import load_workbook
    assert monto("Bs 254,5 millones") == 254.5e6 and monto("USD 1.234") == 1234 and monto("Bs -3,2 millones") == -3.2e6 and monto(None) is None
    assert fecha("27/07/2026").month == 7 and fecha("2026-12-26").day == 26 and fecha("8//9/2026") == "8//9/2026" and fecha("27/07/0226") == "27/07/0226"
    assert enlace("https://a.bo/x")[1] == "Abrir" and enlace("nan") is None and enlace("https://a.bo/" + "x" * 300).startswith("https")
    cuentas = dict(catalogo=("1_Productos.xlsx", "Productos", len(pd.read_parquet(DATOS / "catalogo.parquet", columns=["id"]))),
                   fichas=("4_Empresas.xlsx", "Empresas", len(pd.read_parquet(DATOS / "fichas_empresas.parquet", columns=["pais"]))))
    for libro, hoja, n in cuentas.values():
        w = load_workbook(LIBROS / libro, read_only=True)
        assert w[hoja].max_row == n + 1, (hoja, w[hoja].max_row, n)
    w = load_workbook(LIBROS / "3_Importaciones.xlsx", read_only=True, data_only=True)
    total = sum(f[0] or 0 for f in w["Por producto y mes"].iter_rows(min_row=2, min_col=3, max_col=3, values_only=True))
    ine = duckdb.sql(f"select sum(fro) from '{DATOS}/importaciones/ine_*.parquet' where gestion * 100 + mes between 202511 and 202610").fetchall()[0][0]
    assert abs(total / ine - 1) < 1e-6, (total, ine)
    print("prueba: bien")


if __name__ == "__main__":
    hacer = dict(productos=productos, precios=precios, importaciones=importaciones, empresas=empresas, prueba=prueba)
    for x in sys.argv[1:] or ["productos", "precios", "importaciones", "empresas"]:
        hacer[x]()
