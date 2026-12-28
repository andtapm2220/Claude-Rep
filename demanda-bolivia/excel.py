"""Pasa todo lo leído a dieciocho libros de Excel, en `libros/`.

    python excel.py             # los dieciocho
    python excel.py productos   # uno: productos, precios, importaciones, empresas, digicorp, marcas, proveedores, transporte, uyustus, eloysalmon, tiktok, cruce, vehiculos, canales, contrabando, cadena, ranking o busquedas
    python excel.py prueba      # abre los libros hechos y compara con los datos

Una tabla por hoja, con encabezado en la primera fila, para filtrar o hacer dinámicas sin tocar nada.
El color del encabezado dice qué es cada columna: azul leído, verde cálculo, naranja supuesto.
"""
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import duckdb
import pandas as pd
import xlsxwriter
from xlsxwriter.utility import xl_col_to_name as letra

import buscador
import canales
import cruce
import fichas
import marcas
import tiktok
import transporte
import uyustus
from catalogo import NO_TIENDA
from ventas import confiable

AQUI = Path(__file__).parent
DATOS, LIBROS = AQUI / "datos", AQUI / "libros"
COLOR = {"L": "#1F4E79", "C": "#2E6B3E", "S": "#B45309"}
FORMATO = {"": {}, "n": {"num_format": "#,##0"}, "d": {"num_format": "#,##0.00"}, "%": {"num_format": "0%"}, "g": {"num_format": "0.00000"},
           "f": {"num_format": "dd/mm/yyyy"}, "fh": {"num_format": "dd/mm/yyyy hh:mm"}, "u": {"font_color": "#0563C1", "underline": 1}, "e": {"font_color": "#0000FF", "num_format": "#,##0.##"}}
CRUZADO = ("'También aparece en', 'Seguidores en TikTok', 'Marcas que trae' y 'Proveedores de afuera' vienen de los otros libros. Las empresas se unen por página web, red social o nombre propio igual; "
           "faltan las de nombre muy común. Vacío quiere decir que no la encontramos, no que no exista. Si una empresa sale en varias filas, esos datos se repiten: no los sumes.")
_c = pd.read_csv(DATOS / "corridas.csv", usecols=["momento"])["momento"]
LECTURA = f"{_c.min()[8:10]}-{_c.min()[5:7]}-{_c.min()[:4]} y el {_c.max()[8:10]}-{_c.max()[5:7]}-{_c.max()[:4]}"       # primera y última lectura de las tiendas
HISTORIA = str(pd.Period(duckdb.sql(f"select max(mes) from '{DATOS}/historial_precios.parquet'").fetchall()[0][0]) - 1)      # el último mes completo de los precios diarios
_c = pd.Period(duckdb.sql(f"select max(strftime(make_date(gestion, mes, 1), '%Y-%m')) from '{DATOS}/importaciones/ine_*.parquet'").fetchall()[0][0])
ADUANA = (str(_c - 11), str(_c))      # los últimos 12 meses que publicó el INE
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
        self.inicio, self.hojas, self.cruza = self.w.add_worksheet("Inicio"), [], False

    def hoja(self, nombre, para, columnas, filas, fijas=1):
        """columnas: (título, ancho, formato, L/C/S). En una fila, '=…' es fórmula con {r} por número de fila, como (fórmula, valor)."""
        h, n, llenas = self.w.add_worksheet(nombre), 0, [0] * len(columnas)
        h.set_row(0, 44)
        for c, (titulo, ancho, f, tipo) in enumerate(columnas):
            h.set_column(c, c, ancho, self.f[f])
            h.write_string(0, c, titulo, self.cab[tipo])
        formatos = [self.f[x[2]] for x in columnas]
        self.cruza |= any(x in cruce.OTRAS.values() for x in columnas)
        for n, fila in enumerate(filas, 1):
            for c, v in enumerate(fila):
                if v is None or v is pd.NA or v is pd.NaT or v != v or v == "":
                    continue
                llenas[c] += 1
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
        self.hojas.append((nombre, para, n, next((letra(c) for c, x in enumerate(llenas) if x == n), None)))

    def cerrar(self, titulo, notas, dolar=None):
        h, a = self.inicio, lambda **k: self.w.add_format({"font_name": "Arial", "font_size": 10, "valign": "top", **k})
        h.hide_gridlines(2)
        h.set_column(0, 0, 26), h.set_column(1, 1, 88), h.set_column(2, 2, 12)
        h.write(0, 0, titulo, a(bold=True, font_size=16))
        h.write(1, 0, "Para buscar: abre una hoja, toca la flecha del encabezado y escribe en el cuadro de búsqueda.", a())
        for c, t in enumerate(("Hoja", "Qué tiene", "Filas")):
            h.write(3, c, t, self.cab["L"])
        for i, (n, para, filas, llena) in enumerate(self.hojas, 4):
            h.write_url(i, 0, f"internal:'{n}'!A1", a(font_color="#0563C1", underline=1), n)
            h.write(i, 1, para, a(text_wrap=True))
            if llena:
                h.write_formula(i, 2, f"=COUNTA('{n}'!{llena}:{llena})-1", a(num_format="#,##0"), filas)
            else:
                h.write_number(i, 2, filas, a(num_format="#,##0"))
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
        for t in notas + [CRUZADO] * self.cruza:
            h.write(i, 1, t, a(text_wrap=True))
            i += 1
        self.w.close()
        print(f"{self.ruta.name}: {self.ruta.stat().st_size / 1e6:.1f} MB; " + ", ".join(f"{n} {x:,}" for n, _, x, _ in self.hojas), flush=True)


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
    s = b[b["plataforma"].notna()].sort_values("momento")
    s = s[s["plataforma"] == s.groupby("tienda")["plataforma"].transform("last")].groupby("tienda")["momento"].min()
    d["desde"] = pd.to_datetime(d["tienda"].map(s))          # primera lectura con la receta actual: antes de eso, la diferencia puede ser del programa
    filas = []
    for r in d[(d["momento"] > d["primera"]) & ~(d["momento"].dt.floor("s") <= d["desde"])].itertuples():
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
    con = d[d["bs"].notna() & d["disponible"].ne(False).fillna(True)]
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
         ("Minutos", 9, "n", "L"), ("Sistema", 14, "", "L"), ("Última lectura (UTC)", 17, "fh", "L"), ("Sitio", 9, "u", "L"), *(cruce.OTRAS[k] for k in ("en", "seguidores", "trae"))],
        ([r.tienda, r.estado, r.leidos, r.limpios, r.precio, r.mediano, r.stock if r.stock else None, r.piso if r.piso else None, r.cambios, r.lecturas, r.solicitudes, r.segundos / 60,
          "" if r.plataforma == "generico" and not r.leidos else {"generico": "página por página"}.get(r.plataforma, r.plataforma), pd.Timestamp(r.ultima), enlace(r.url), *cruce.otras(cruce.buscar(nombre=r.tienda, web=r.url), ["Tienda en línea"], "en", "seguidores", "trae")] for r in u.itertuples()))
    L.cerrar("Productos en tiendas de Bolivia", [
        f"El programa visitó {len(u)} sitios con {int(u['solicitudes'].sum()):,} consultas entre el {LECTURA}.".replace(",", "."),
        "Hipermaxi no lo leímos nosotros: sale del archivo diario de Mauricio Foronda (github.com/mauforonda/precios, CC BY 4.0). El resto se leyó en la página de cada tienda.",
        "Unir el mismo producto entre tiendas es automático y a veces falla: en una muestra de 100 revisada a ojo, 96 estaban bien, 1 mal y 3 no se pudo saber. No se unen precios que difieren más de 3 veces, salvo que coincida el código de barras: casi siempre eran una tinta con su impresora o un paquete con la unidad.",
        "'Vendidos, mínimo' no es el total: es lo menos que pudo venderse. Se comprobó en una sola tienda, bgamer.pro, que sí publica su contador. No están las tiendas cuyo orden de más vendidos no se distingue de uno al azar.",
        "'Vendidos, estimado' supone cómo se reparten las ventas entre productos, y eso no se sabe. En bgamer.pro quedó 4% por encima de lo real. En tiendas inventadas donde unos pocos productos venden muchísimo se quedó corto entre 9% y 28%, según la forma.",
        "Farmacorp y Amarket tienen casi el mismo catálogo y los mismos precios.",
        "No está lo que se vende en mercados, ferias ni tiendas sin página."], (dolar, str(fecha)[:10]))


# --- Libro 2: precios mes a mes ---

def precios():
    m = duckdb.execute(f"""select tienda, id, mes, precio, nombre, categoria from '{DATOS}/historial_precios.parquet'
        qualify max(mes) over (partition by tienda, id) >= '{HISTORIA}' and count(*) over (partition by tienda, id) >= 6""").df()
    info = m.sort_values("mes").groupby(["tienda", "id"]).agg(nombre=("nombre", "last"), categoria=("categoria", "last"))
    # el mismo producto hoy en otra tienda: se une por número de producto o, si la tienda cambió la numeración, por nombre igual
    d, dolar, dia = buscador.cargar()
    d = d[d["bs"].notna() & d["disponible"].ne(False).fillna(True)].sort_values("bs")
    bajo = {}
    for r in d[d.groupby("grupo")["empresa"].transform("nunique") > 1].itertuples():
        x = bajo.setdefault(r.grupo, [])
        if len(x) < 2 and r.empresa not in {y[1] for y in x}:
            x.append((r.bs, r.empresa))
    de = d[d["tienda"].isin(CADENAS)]
    por_id = {(a, str(b)): g for a, b, g in zip(de["tienda"], de["id"], de["grupo"])}
    por_nombre = {(a, buscador.normal(b)): g for a, b, g in zip(de["tienda"], de["nombre"], de["grupo"])}

    def otra(t, k, n):
        g = por_id.get((t, str(k))) if t == "hipermaxi" else None       # las otras cadenas numeran distinto en su página y en el historial
        g = g if g is not None else por_nombre.get((t, buscador.normal(n)))
        return next(((p, e) for p, e in bajo.get(g, ()) if e.split(".")[0] != t), (None, None))
    L = Libro("2_Precios_mes_a_mes.xlsx")
    for t, titulo in (("hipermaxi", "Hipermaxi"), ("farmacorp", "Farmacorp"), ("multicenter", "Multicenter"), ("fidalga", "Fidalga")):
        p = m[m["tienda"] == t].pivot(index="id", columns="mes", values="precio")
        p = p.loc[info.loc[t].loc[p.index].sort_values(["categoria", "nombre"], key=lambda s: s.str.lower()).index]
        ms, base = list(p.columns), 7
        ult, col = ms[-1], {x: letra(base + i) for i, x in enumerate(ms)}
        ano, seis = f"{int(ult[:4]) - 1}{ult[4:]}", (pd.Period(ult) - 6).strftime("%Y-%m")

        def filas():
            for k, f in p.iterrows():
                x = info.loc[(t, k)]
                yield [x["nombre"], categoria(x["categoria"]), *[(cambio(f"{col[ult]}{{r}}", f"{col[a]}{{r}}", f[ult], f[a])) for a in (seis, ano)],
                       cambio(f"{col[ult]}{{r}}", f"{col[ms[0]]}{{r}}", f[ult], f[ms[0]]), *otra(t, k, x["nombre"]), *f]
        L.hoja(titulo, f"{len(p):,} productos, precio en bolivianos de cada mes desde {ms[0]}.".replace(",", "."),
            [("Producto", 52, "", "L"), ("Sección", 22, "", "L"), ("Cambio en 6 meses", 10, "%", "C"), ("Cambio en un año", 10, "%", "C"), (f"Cambio desde {ms[0]}", 11, "%", "C"), ("Hoy en otra tienda, el más bajo (Bs)", 12, "d", "C"), ("Dónde", 20, "", "L"),
             *[(x, 9, "d", "C") for x in ms]], filas())
    L.cerrar("Precios mes a mes", ["Fuente: archivo diario de Mauricio Foronda (github.com/mauforonda/precios, doi 10.5281/zenodo.25583114, CC BY 4.0). Hay que citarlo si se publica.",
        "Cada celda es la mediana de los precios diarios del mes. En Hipermaxi junta La Paz, Cochabamba y Santa Cruz.",
        f"Solo productos con 6 meses o más de historia y que seguían a la venta desde {HISTORIA}.", "Celda vacía: ese mes no se vio el producto.",
        f"'Hoy en otra tienda' sale del libro 1: el mismo producto a la venta en otra tienda leída entre el {LECTURA}. La unión es automática y a veces falla. Vacío: no se encontró en otra."])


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
    import vehiculos
    a = vehiculos.aduana().query("gestion >= 2024")
    a = a.assign(m=[f"{g}-{m:02d}" for g, m in zip(a["gestion"], a["mes"])]).pivot_table(index="grupo", columns="m", values="usd", aggfunc="sum", fill_value=0)
    codigos = {g: c for g, c, _ in vehiculos.GRUPOS}
    a.index = pd.MultiIndex.from_tuples([(g, codigos[g]) for g in a.index])
    r = pd.concat([r.drop(index="Motocicletas"), a.reindex(columns=r.columns, fill_value=0)])
    mensual(L, "Por rubro", f"{len(r)} rubros de consumo, valor importado cada mes. El rubro agrupa códigos de aduana elegidos por nosotros.", r,
            [("Rubro", 30, "", "S"), ("Códigos de aduana", 24, "", "S")], "USD")
    p = c.execute("""pivot (select cod, any_value(desnan) over (partition by cod) n, mes, usd from ine) on mes using sum(usd) group by cod, n""").df().set_index(["n", "cod"])
    mensual(L, "Por producto y mes", "Los códigos de aduana de 10 dígitos, valor importado cada mes.", p[sorted(p.columns)],
            [("Producto según la aduana", 58, "", "L"), ("Código", 13, "", "L")], "USD")
    q = c.execute("""with f as (select strftime(max(mes || '-01')::date - interval 11 month, '%Y-%m') a, strftime(max(mes || '-01')::date - interval 23 month, '%Y-%m') b from ine)
        select any_value(desnan) n, cod, despai, sum(usd) filter (where mes >= a) u, sum(kilos) filter (where mes >= a) kg, sum(usd) filter (where mes >= b and mes < a) v
        from ine, f group by cod, despai having u > 0 or v > 0 order by u desc nulls last""").df()
    L.hoja("Por producto y país", "De qué país vino cada producto en los últimos 12 meses, con kilos y dólares por kilo.",
        [("Producto según la aduana", 58, "", "L"), ("Código", 13, "", "L"), ("País de origen", 24, "", "L"), (f"12 meses hasta {ADUANA[1]} (USD)", 15, "n", "C"), ("Kilos", 14, "n", "C"), ("USD por kilo", 11, "d", "C"),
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
         *[(a if a != anios[-1] else f"{a} (hasta el mes {ADUANA[1][5:]})", 15, "n", "L") for a in anios]],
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

def dos(x):
    """A dos cifras: un número que sale de un supuesto no se da con cinco."""
    return x if x is None or x != x or not x else float(f"{x:.2g}")


def monto(t):
    """'Bs 254,5 millones' -> 254500000. Ya viene redondeado."""
    x = re.search(r"(-?)\s*([\d.]+(?:,\d+)?)\s*(mil millones|millones|millón|mil)?", str(t or ""))
    return None if not x else (-1 if x[1] or "-" in str(t) else 1) * float(x[2].replace(".", "").replace(",", ".")) * {"mil millones": 1e9, "millones": 1e6, "millón": 1e6, "mil": 1e3}.get(x[3], 1)


def empresas():
    L = Libro("4_Empresas.xlsx")
    f = pd.read_parquet(DATOS / "fichas_empresas.parquet")
    f["otra"] = [cruce.buscar(ficha=c) if p == "BO" else None for c, p in zip(f["clave"], f["pais"])]
    mas = lambda r: [x for y in r["fuentes"] if y != "Registros y aduana" for x in (r["local"] if y == "Local a la calle" else [y]) if x != "Mapa"] if r else []
    f["peso"] += [10 * len(mas(r)) for r in f["otra"]]
    f = f.sort_values("peso", ascending=False)
    resto = sorted((r for _, r in cruce.grupos() if not r["ficha"]), key=lambda r: (-r["n"], -(r["productos"] or 0), -(r["seguidores"] or 0), r["empresa"]))
    n = pd.read_parquet(DATOS / "catalogo.parquet").groupby("tienda").size()
    n.index = [re.sub(r"\.(com|bo|net|org|shop).*$", "", t) for t in n.index]
    n = n[~n.index.duplicated()]

    tk = lambda r: enlace(f"https://www.tiktok.com/@{r['cuenta']}") if r and r["cuenta"] else None

    def filas():
        for r in f.itertuples():
            h = {x["t"]: x["v"] for x in json.loads(r.hechos)}
            red = lambda k: enlace("https://" + str(h[k]).split("; ")[0]) if h.get(k) else None
            sitio = r.sitio if isinstance(r.sitio, str) else ""
            yield [r.empresa, {"BO": "Bolivia", "PE": "Perú"}[r.pais], "; ".join(RUBROS_MAPA.get(x, x) for x in str(h.get("Rubro", "")).split("; ") if x) or (r.otra or {}).get("area"), str(h.get("Municipios", h.get("Departamentos", "")) or (r.otra or {}).get("ciudad") or "").replace("Nuestra Señora De La Paz", "La Paz"),
                   monto(h.get("Locales visibles en el mapa")), (r.otra or {}).get("productos") or (n.get(re.sub(r"\.(com|bo|net|org|shop).*$", "", sitio)) if sitio else None),
                   monto(h.get("Ingresos operacionales (acumulado de su gestión)")), monto(h.get("Utilidad neta (acumulado de su gestión)")), monto(h.get("Activos")),
                   monto(h.get("Ventas a Bolivia (FOB)")), str(h.get("Producto principal 1", "")).rsplit(": USD", 1)[0], monto(h.get("Importación de medicamentos estimada (sin validar)")),
                   monto(h.get("Registros sanitarios aprobados")), monto(h.get("Marcas solicitadas")), monto(h.get("Anuncios de empleo leídos")), h.get("Operador autorizado por la Aduana"),
                   enlace("https://" + sitio) if sitio else None, red("Facebook"), red("Instagram"), red("Tiktok") or tk(r.otra), "; ".join([*r.fuentes, *mas(r.otra)]), *cruce.otras(r.otra, [], "seguidores", "trae", "proveedores")]
        # las que no figuran en registros ni en el mapa: solo se las vio en la calle, en redes o en su página
        for r in resto:
            red = lambda k: next((enlace("https://www." + x.replace("/", ".com/", 1)) for x in r["redes"] if x.startswith(k)), None)
            yield [r["empresa"], "Bolivia", r["rubro"] or r["area"], str(r["ciudad"] or "").replace(" / ", "; "), None, r["productos"], *[None] * 10, enlace("https://" + r["sitio"]) if r["sitio"] else None,
                   red("facebook"), red("instagram"), tk(r), "; ".join(mas(r)), *cruce.otras(r, [], "seguidores", "trae", "proveedores")]
    L.hoja("Empresas", "Una fila por empresa con todo lo que se encontró de ella. Primero las que tienen más información.",
        [("Empresa", 44, "", "L"), ("País", 9, "", "L"), ("Rubro", 28, "", "L"), ("Municipio o departamento", 28, "", "L"), ("Locales en el mapa", 9, "n", "L"), ("Productos en su tienda en línea", 11, "n", "C"),
         ("Ingresos de la gestión (Bs)", 15, "n", "L"), ("Utilidad de la gestión (Bs)", 15, "n", "L"), ("Activos (Bs)", 15, "n", "L"), ("Ventas a Bolivia desde Perú (USD)", 14, "n", "C"), ("Lo que más vende a Bolivia", 44, "", "C"),
         ("Importación de medicamentos (USD)", 14, "n", "S"), ("Registros sanitarios", 10, "n", "L"), ("Marcas solicitadas", 10, "n", "L"), ("Anuncios de empleo", 10, "n", "L"), ("Operador autorizado por la Aduana", 28, "", "L"),
         ("Sitio", 8, "u", "L"), ("Facebook", 9, "u", "L"), ("Instagram", 9, "u", "L"), ("TikTok", 8, "u", "L"), ("Fuentes", 44, "", "L"), *(cruce.OTRAS[k] for k in ("seguidores", "trae", "proveedores"))], filas())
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
        ([r.municipio.replace("Nuestra Señora De La Paz", "La Paz"), r.departamento, r.personas, r.visibles, dos(r.negocios_bajo), dos(r.negocios_central), dos(r.negocios_alto),
          ('=IF(N(F{r})>0,D{r}/F{r},"")', r.visibles / dos(r.negocios_central) if dos(r.negocios_central) else None)] for r in g.itertuples()))
    L.cerrar("Empresas", ["Registros públicos (ASFI, AGEMED, ATT, SENAPI, Aduana, SUNAT de Perú), mapas (Overture, diciembre de 2026) y tiendas en línea.",
        "Los montos de la hoja Empresas vienen redondeados y son lo acumulado de su gestión; el detalle está en Balances.",
        "Solo las empresas que reportan a la ASFI publican ventas. De las demás no hay cifra, y no la inventamos.",
        "No se muestran nombres de personas naturales; el filtro es automático y puede dejar pasar alguno.", "Locales en el mapa: los que alguien cargó en internet, no todos los que existen.",
        "'Negocios' por municipio no es un conteo ni tiene margen de error: es la gente que trabaja en comercio según el censo, dividida entre 1,7 personas por negocio (2,5 en el mínimo y 1,3 en el máximo), que es un supuesto nuestro. Va redondeado a dos cifras.",
        "El censo cuenta a la gente donde vive, no donde tiene el negocio. Por eso El Alto sale con más negocios que La Paz: muchos de sus vecinos venden en La Paz. Conviene mirar las dos juntas.",
        "Las que solo se vieron en TikTok, en la Uyustus, en la Eloy Salmón, en su página o en un directorio van después de las que figuran en registros o en el mapa."])


# --- Libro 5: Digicorp y competencia ---

# Leído en la página de cada uno el 26-12-2026. Sin catálogo legible: por qué, y qué dice vender.
SIN_CATALOGO = [
    ("innovabolivia.com", "Innova Technology", "Cochabamba", "Muestra 118 fichas sin precio", "Hikvision, Dahua, ZKTeco, DSC, TP-Link, Yealink"),
    ("hardsoftware.com.bo", "HardSoftware", "Cochabamba", "Solo describe rubros, sin catálogo", "Hikvision, Dahua, ZKTeco, Paradox, MikroTik, Ubiquiti, Garen, Kocom, Yealink"),
    ("asrseguridad.com.bo", "ASR Seguridad", "", "Muestra 33 productos sin precio", "Garnet, Paradox, Bosch, Hikvision, ZKTeco"),
    ("sisprobol.com", "SISPROBOL", "La Paz", "Página institucional, sin catálogo", "DSC, Bosch, Hikvision, TP-Link, Ubiquiti"),
    ("megasis.com.bo", "Megasis", "", "Todos los precios figuran en cero", "Dahua"),
    ("inova.com.bo", "Expert Inova Networks", "La Paz", "Página suspendida", "MikroTik, Ubiquiti, Hikvision, Grandstream, TrendNet"),
    ("digitalstore.com.bo", "Digital Store IPv6", "", "Responde 503, no abre", "MikroTik"),
    ("jebtecnologia.com", "JEB Tecnología", "", "La página no muestra productos al programa", "Fibra óptica, cableado, TP-Link"),
]
# Prospecto Bonos DATEC III (ASFI, enero de 2026). El mismo documento trae dos repartos distintos; la fuente de ambos es la propia Datec.
MAYORISTAS = [("Datec", .28, .29), ("DMC", .16, .21), ("Dima", None, .17), ("Alpha Systems", .13, .14), ("Otros", .16, .09)]
PROSPECTO = "https://asfi.gob.bo/sites/default/files/2026-01/BONOS%20DATEC%20III.pdf"
# en el mapa la empresa figura con un dominio y su catálogo se leyó en otro
OTRO_DOMINIO = {"getdistribuidor.com": "dahuabolivia.com"}
ESPEJOS_DIGICORP = ["dahuabolivia.com", "arstore.com.bo"]
RUBROS_DIGICORP = ["Cámaras de seguridad", "Redes e internet", "Alarmas y detectores", "UPS, inversores y fuentes", "Laptops y tabletas", "Discos y memorias", "Monitores",
                   "Teclados y mouse", "Parlantes", "Audífonos", "Herramientas de mano", "Herramientas eléctricas"]


def digicorp():
    d, dolar, dia = buscador.cargar()
    d = marcas.asignar(d)
    yo = d[d["tienda"] == "digicorp.com.bo"]
    par = marcas.cruzar(d)
    par = par.join(d[["tienda", "empresa", "bs", "disponible", "url"]], on="otro")
    suyas = yo["mk"].value_counts()
    suyas = set(suyas[suyas >= 3].index)
    L = Libro("5_Digicorp_y_competencia.xlsx")

    otras = d[d["tienda"] != "digicorp.com.bo"]
    c = otras.groupby("empresa").agg(productos=("id", "size"), precio=("bs", "count"), mediano=("bs", "median"))
    comun = otras[otras["mk"].isin(suyas)]
    c = c.join(comun.groupby("empresa").agg(comunes=("id", "size"), marcas=("mk", "nunique"))).join(par.groupby("empresa")["base"].nunique().rename("iguales")).fillna({"comunes": 0, "marcas": 0, "iguales": 0})
    lista = comun.groupby("empresa")["mk"].agg(lambda s: ", ".join(x.upper() for x in s.value_counts().index[:8]))
    c = c[(c["iguales"] >= 5) | (c["comunes"] >= 20) & (c["comunes"] / c["productos"] > .1)].sort_values(["iguales", "comunes"], ascending=False)
    sitio = pd.read_csv(AQUI / "tiendas.csv").set_index("tienda")["url"]
    url = d.drop_duplicates("empresa").set_index("empresa")["tienda"].map(sitio)
    con = par[par["bs"].notna() & par["disponible"].ne(False).fillna(True)].sort_values("bs")
    cols = [e for e in par["empresa"].value_counts().index if e in set(con["empresa"])][:6]
    p = con.groupby("base").agg(n=("empresa", "nunique"), minimo=("bs", "min"), mediana=("bs", "median"), maximo=("bs", "max"), donde=("empresa", "first"), url=("url", "first"))
    con = con.assign(rel=con["bs"] / con.groupby("base")["bs"].transform("median") - 1)
    caro = con[con.groupby("base")["empresa"].transform("nunique") >= 3].groupby("empresa")["rel"].agg(["median", "size"])
    caro = caro[caro["size"] >= 15]["median"]
    por = {e: g.groupby("base")["bs"].min() for e, g in con[con["empresa"].isin(cols)].groupby("empresa")}
    L.hoja("Competidores", "Quién vende lo mismo que Digicorp: cuántos productos son idénticos (mismo código) y cuántas marcas comparten.",
        [("Empresa", 30, "", "L"), ("Productos leídos", 11, "n", "L"), ("Con precio", 10, "n", "L"), ("Precio mediano (Bs)", 11, "d", "C"), ("Productos idénticos a los de Digicorp", 13, "n", "C"),
         ("Parte del catálogo de Digicorp que vende", 14, "%", "C"), ("Su precio contra el del medio, mismo producto", 14, "%", "C"), ("Productos de las mismas marcas", 12, "n", "C"), ("Marcas en común", 10, "n", "C"), ("Principales marcas en común", 60, "", "C"), ("Ciudad", 14, "", "L"), ("Nota", 44, "", "L"), ("Sitio", 9, "u", "L"), *(cruce.OTRAS[k] for k in ("en", "seguidores", "trae"))],
        [f + cruce.otras(cruce.buscar(nombre=f[0], web=f[0]), ["Tienda en línea"], "en", "seguidores", "trae") for f in [["digicorp.com.bo", len(yo), 0, None, None, None, None, None, yo["mk"].nunique(), ", ".join(x.upper() for x in yo["mk"].value_counts().index[:8]), "La Paz, Cochabamba, Santa Cruz", "Mayorista: el precio y el stock solo se ven con cuenta de cliente", enlace("https://digicorp.com.bo")],
         *[[e, r.productos, r.precio, r.mediano, r.iguales, r.iguales / len(yo), caro.get(e), r.comunes, r.marcas, lista.get(e), None, None, enlace(url.get(e))] for e, r in zip(c.index, c.itertuples())],
         *[[s, None, None, None, None, None, None, None, None, m, ciudad or None, f"{n}. {por}", enlace("https://" + s)] for s, n, ciudad, por, m in SIN_CATALOGO]]])

    # dos tiendas publican si hay o no casi todo el catálogo de Digicorp: cuando coinciden, es la mejor pista de su stock
    hay = par[par["empresa"].isin(ESPEJOS_DIGICORP)].dropna(subset=["disponible"]).groupby(["base", "empresa"])["disponible"].max().unstack().reindex(columns=ESPEJOS_DIGICORP)
    ambos = hay.dropna()
    coincide = float((ambos.iloc[:, 0] == ambos.iloc[:, 1]).mean())
    sino = {True: "Sí", False: "No"}

    def stock(i):
        v = [sino.get(hay.at[i, e]) if i in hay.index else None for e in ESPEJOS_DIGICORP]
        return v + ["Probable que haya" if v == ["Sí", "Sí"] else "Probable agotado" if v == ["No", "No"] else "No coinciden" if all(v) else None]
    x = yo.join(p.drop(columns="url")).sort_values(["n", "mediana"], ascending=False)
    L.hoja("Productos y precios", "Todo el catálogo de Digicorp, con el precio al que otras tiendas venden ese mismo código. Filtra por marca o rubro.",
        [("Producto", 62, "", "L"), ("Código", 22, "", "L"), ("Marca", 16, "", "L"), ("Categoría en Digicorp", 26, "", "L"), ("Tiendas que lo venden", 10, "n", "C"), ("Precio más bajo (Bs)", 11, "d", "C"), ("Dónde", 24, "", "L"),
         ("Precio del medio (Bs)", 11, "d", "C"), ("Precio más alto (Bs)", 11, "d", "C"), ("Diferencia", 10, "%", "C"), *[(e.split(".")[0].title() + " (Bs)", 13, "d", "L") for e in cols], ("Página del más barato", 10, "u", "L"), ("En Digicorp", 10, "u", "L"), ("¿Hay en Dahua Bolivia?", 10, "", "L"), ("¿Hay en AR Store?", 10, "", "L"), ("Stock probable en Digicorp", 18, "", "S")],
        ([r.nombre, r.sku, (r.mk or "").upper() if isinstance(r.mk, str) else None, r.categoria, r.n, r.minimo, r.donde, r.mediana, r.maximo, ("=I{r}/F{r}-1", r.maximo / r.minimo - 1) if r.n > 1 else None,
          *[por[e].get(i) for e in cols], enlace(r.url_), enlace(r.url), *stock(i)] for i, r in zip(x.index, yo.join(p.rename(columns={"url": "url_"})).loc[x.index].itertuples())))

    cols = ["digicorp.com.bo", *c.index[:14]]
    m = d[d["empresa"].isin(cols) & d["mk"].isin(suyas)].groupby(["mk", "empresa"]).size().unstack(fill_value=0).reindex(columns=cols, fill_value=0)
    m = m.sort_values("digicorp.com.bo", ascending=False)
    L.hoja("Por marca", "Cuántos productos de cada marca de Digicorp tiene cada competidor. Vacío: ninguno a la vista.",
        [("Marca", 24, "", "L"), ("País de la marca", 16, "", "S"), ("Digicorp", 11, "n", "C"), ("Competidores que la venden", 12, "n", "C"), *[(e, 14, "n", "C") for e in cols[1:]]],
        ([k.upper(), marcas.ORIGEN.get(k), r["digicorp.com.bo"], int((r[cols[1:]] > 0).sum()), *[v or None for v in r[cols[1:]]]] for k, r in m.iterrows()), 1)

    k = yo.assign(cat=yo["categoria"].fillna("Sin categoría a la vista")).join(p[["mediana"]]).groupby("cat").agg(n=("id", "size"), marcas=("mk", "nunique"), vistos=("mediana", "count"), mediana=("mediana", "median")).sort_values("n", ascending=False)
    top = yo.assign(cat=yo["categoria"].fillna("Sin categoría a la vista")).groupby("cat")["mk"].agg(lambda s: ", ".join(x.upper() for x in s.value_counts().index[:5]))
    L.hoja("Por categoría", "Las categorías de Digicorp: cuántos productos y marcas tiene en cada una y cuántos de ellos tienen precio en otra tienda.",
        [("Categoría", 34, "", "L"), ("Productos", 11, "n", "C"), ("Parte del catálogo", 10, "%", "C"), ("Marcas", 9, "n", "C"), ("Con precio en otra tienda", 12, "n", "C"), ("Precio del medio (Bs)", 12, "d", "C"), ("Principales marcas", 60, "", "C")],
        ([i, r.n, r.n / len(yo), r.marcas, r.vistos, r.mediana, top[i]] for i, r in zip(k.index, k.itertuples())))

    rub, _ = buscador.importaciones()
    r = pd.DataFrame({(z["n"], z["c"]): dict(z["m"]) for z in rub if z["n"] in RUBROS_DIGICORP}).T.sort_index(axis=1)
    mensual(L, "Importación de sus rubros", "Cuánto importa todo el país, cada mes, de lo que vende Digicorp. No dice cuánto trajo Digicorp: el INE no publica al importador.", r,
            [("Rubro", 30, "", "S"), ("Códigos de aduana", 32, "", "S")], "USD")
    L.hoja("Mayoristas de tecnología", "Reparto del mercado mayorista de computación según Datec. No nombra a Digicorp.",
        [("Empresa", 24, "", "L"), ("Parte del mercado, página 50", 14, "%", "L"), ("Parte del mercado, informe de riesgo", 14, "%", "L"), ("Documento", 11, "u", "L")],
        ([n, a, b, enlace(PROSPECTO)] for n, a, b in MAYORISTAS))
    k = pd.read_csv(AQUI / "competidores.csv", dtype=str).fillna("")
    de = d.drop_duplicates("tienda").set_index("tienda")["empresa"]
    emp = k["dominio"].map(lambda x: de.get(OTRO_DOMINIO.get(x, x)))
    k = k.assign(n=emp.map(d["empresa"].value_counts()), pr=emp.map(d.groupby("empresa")["bs"].count()), ig=emp.map(par.groupby("empresa")["base"].nunique()),
                 t=k["tipo"].map({x: i for i, x in enumerate(("mayorista", "importador", "tienda", "integrador", "marca con oficina", "sin comprobar"))}))
    k = k.sort_values(["t", "ig", "n", "empresa"], ascending=[True, False, False, True])
    L.hoja("Mapa de empresas parecidas", "Todas las empresas bolivianas que encontré en seguridad, computación, redes, energía y electrónica, tengan o no catálogo.",
        [("Empresa", 40, "", "L"), ("Tipo", 15, "", "C"), ("Áreas", 40, "", "C"), ("Ciudades", 30, "", "L"), ("Marcas que muestra", 50, "", "L"), ("Marcas que representa, y quién lo dice", 50, "", "L"), ("¿Tiene catálogo en su página?", 12, "", "L"), ("¿Muestra precios?", 11, "", "L"),
         ("Productos leídos", 10, "n", "L"), ("Con precio", 10, "n", "L"), ("Idénticos a los de Digicorp", 11, "n", "C"), ("De dónde sale", 24, "", "C"), ("Lo que dice la fuente", 70, "", "L"), ("Sitio", 9, "u", "L"), ("Fuente", 9, "u", "L"), *(cruce.OTRAS[k] for k in ("en", "seguidores", "proveedores"))],
        ([r.empresa, r.tipo.capitalize(), r.areas, r.ciudades, r.marcas, r.representa, r.catalogo.capitalize(), r.precio.capitalize(), r.n, r.pr, r.ig, r.comprobado.capitalize(), r.prueba, enlace("https://" + r.dominio) if r.dominio else None, enlace(r.url_prueba) if r.url_prueba.startswith("http") else None, *cruce.otras(cruce.buscar(nombre=r.empresa, web=r.dominio), ["Tecnología y seguridad"], "en", "seguidores", "proveedores")] for r in k.itertuples()))
    x = pd.read_csv(AQUI / "competidores_fichas.csv", dtype=str).fillna("")
    L.hoja("Fichas de los grandes", "Digicorp, Datec, DMC, Dima, Alpha y otros: sucursales, marcas, tamaño, licitaciones y seguidores, con su enlace.",
        [("Empresa", 26, "", "L"), ("Tema", 30, "", "L"), ("Dato", 110, "", "L"), ("Fecha del dato", 14, "", "L"), ("Fuente", 9, "u", "L")],
        ([r.empresa, r.tema.replace("_", " ").capitalize(), r.dato, r.fecha_dato, enlace(r.url)] for r in x.itertuples()), 2)
    x = pd.read_csv(AQUI / "mayoristas_exterior.csv", dtype=str).fillna("")
    L.hoja("Mayoristas parecidos afuera", "Empresas como Digicorp en otros países, y si dejan ver precio y stock. Sirven para comparar precios de origen.",
        [("Empresa", 26, "", "L"), ("País", 22, "", "L"), ("Rubro", 44, "", "L"), ("¿Publica precio?", 44, "", "L"), ("¿Publica stock?", 44, "", "L"), ("Sitio", 9, "u", "L")],
        ([r.empresa, r.pais, r.rubro, r.publica_precio, r.publica_stock, enlace(r.url)] for r in x.itertuples()))
    L.cerrar("Digicorp y su competencia", [
        "Digicorp es mayorista: no publica precios ni stock. Los precios de este libro son de otras tiendas que venden el mismo código, no los de Digicorp.",
        f"De los productos que muestra Digicorp ({len(yo):,}) hay {int(p['n'].count()):,} con precio en al menos otra tienda.".replace(",", "."),
        "'Idéntico' es el mismo código de fabricante y la misma marca. Si dos tiendas escriben el código distinto, no se detecta: el número real es algo mayor.",
        "Competidor es toda tienda leída con 5 productos idénticos, o con 20 de las mismas marcas que pesen más del 10% de su catálogo. Varias de ellas pueden ser clientes de Digicorp que revenden: no hay dato público que lo diga.",
        "'Su precio contra el del medio' compara a cada tienda en los productos que venden al menos 3 y exige 15 de esos productos. Negativo: vende más barato que el resto.",
        f"En {int((p['maximo'] > 4 * p['minimo']).sum())} productos el precio más alto pasa de 4 veces el más bajo: suele ser paquete contra unidad o metro contra rollo. Míralos antes de usarlos.",
        "Las tiendas del final de la hoja Competidores tienen página, pero sin catálogo o sin precios legibles.",
        f"'Stock probable en Digicorp' es una deducción. Dahua Bolivia y AR Store coinciden en si hay o no hay en el {coincide:.0%} de {len(ambos)} productos, como si siguieran al mismo proveedor. Digicorp no lo publica.",
        f"El mapa trae {len(k)} empresas. {int(k['comprobado'].eq('solo buscador o directorio').sum())} salen solo de un buscador o directorio: pueden haber cerrado o cambiado. El tipo es criterio mío según lo que la empresa dice de sí misma.",
        "dahuabolivia.com y getdistribuidor.com son la misma empresa, GET S.R.L.: lo dicen sus propias páginas. No hay fuente que las una con Digicorp ni que diga de quién es la marca DIMAX.",
        "El reparto de mayoristas lo declara Datec sobre sí misma y sus rivales; el mismo prospecto trae dos cifras distintas y se muestran las dos. En la segunda columna, 'Otros' es la suma que falta para 100%.",
        "No hay ventas de Digicorp: no emite valores en la ASFI y no publica balances."], (dolar, str(dia)[:10]))


# --- Libro 6: marcas ---

# Rubros que en Bolivia llegan casi enteros de afuera: solo ahí tiene sentido repartir la importación entre marcas
IMPORTADOS = set(RUBROS_DIGICORP) - {"Redes e internet", "UPS, inversores y fuentes"} | {"Celulares", "Consolas de videojuegos", "Televisores", "Impresoras", "Calculadoras", "Refrigeradores", "Lavadoras y secadoras", "Licuadoras y batidoras",
                                     "Aire acondicionado", "Relojes", "Lentes", "Perfumes", "Maquillaje y cremas", "Bicicletas", "Bombas de agua", "Cocinas y hornos", "Lapiceros, lápices y marcadores", "Juguetes"}
MIN_TIENDAS = 4


def libro_marcas():
    d, dolar, dia = buscador.cargar()
    d = marcas.asignar(d)
    d["rubro_n"] = d["rubro"].map(lambda r: buscador.RUBROS[int(r)][0], na_action="ignore")
    m = d[d["mk"].notna()]
    rub, _ = buscador.importaciones()
    valor = {z["n"]: z["a"] for z in rub}
    s = marcas.presencia(d.assign(rubro=d["rubro_n"]))
    s = s[s["rubro"].isin(IMPORTADOS) & (s["tiendas"] >= MIN_TIENDAS) & (s["mk"].map(marcas.ORIGEN) != "Bolivia")]
    s["usd"] = s["parte"] * s["rubro"].map(valor)
    att = pd.read_parquet(DATOS / "registros" / "att_homologados.parquet")
    att = att[att["condicion"] == "Vigente"]["marca"].fillna("").map(marcas.normal).map(lambda x: marcas.ALIAS.get(x, x)).value_counts()
    g = m.groupby("mk").agg(n=("id", "size"), tiendas=("empresa", "nunique"), minimo=("bs", "min"), mediana=("bs", "median"), maximo=("bs", "max"), piso=("piso", "sum"), pais=("pais", "first"))
    g["venta"] = (m["piso"] * m["bs"])[m["disponible"].ne(False).fillna(True)].groupby(m["mk"]).sum()       # lo agotado queda con precios viejos o inflados
    g["rubro"] = m[m["rubro_n"].notna()].groupby("mk")["rubro_n"].agg(lambda x: x.value_counts().index[0])
    g["donde"] = m.groupby("mk")["empresa"].agg(lambda x: ", ".join(x.value_counts().index[:4]))
    g = g.join(s.groupby("mk")["usd"].sum()).join(att.rename("att"))
    g["usd"] = g["usd"].where(g["rubro"].isin(s["rubro"]))           # si su rubro principal no se estima, la suma del resto engaña
    g = g[(g["n"] >= 3) | (g["tiendas"] > 1)].sort_values(["tiendas", "n"], ascending=False)
    tk = pd.read_excel(LIBROS / "11_TikTok.xlsx", sheet_name="Marcas", keep_default_na=False, na_values=[""]).set_index("Marca")
    trae, afuera = cruce.quien_trae()
    llave = {i: cruce.llave_marca(i) for i in g.index}
    L = Libro("6_Marcas.xlsx")
    L.hoja("Marcas", "Una fila por marca: de dónde es, en cuántas tiendas está, a qué precios y cuánto se importaría. Filtra 'Tipo' por Importada.",
        [("Marca", 26, "", "L"), ("Tipo", 13, "", "S"), ("País de la marca", 16, "", "S"), ("Tiendas que la venden", 10, "n", "C"), ("Productos a la vista", 10, "n", "C"), ("Rubro principal", 26, "", "C"),
         ("Precio más bajo (Bs)", 11, "d", "C"), ("Precio del medio (Bs)", 11, "d", "C"), ("Precio más alto (Bs)", 11, "d", "C"), ("Vendidos, mínimo", 11, "n", "C"), ("Vendidos, mínimo, a precio de hoy (Bs)", 13, "n", "S"),
         ("Importación estimada, 12 meses (USD)", 15, "n", "S"), ("Equipos con permiso vigente de la ATT", 13, "n", "L"), ("Dónde hay más", 60, "", "C"),
         ("Tiendas que la muestran en TikTok", 11, "n", "C"), ("Vistas de su video del medio", 11, "n", "C"), ("Quién dice traerla o representarla", 50, "", "L"), ("Proveedor de afuera", 44, "", "L")],
        ([i.upper(), None if pd.isna(r.pais) else "Boliviana" if r.pais == "Bolivia" else "Importada", r.pais, r.tiendas, r.n, r.rubro, r.minimo, r.mediana, r.maximo, r.piso or None, r.venta or None, r.usd, r.att, r.donde,
          tk["Tiendas que la muestran"].get(i.upper()), tk["Vistas del video del medio"].get(i.upper()), cruce.corta(sorted(trae.get(llave[i], ())), 8), cruce.corta(sorted(afuera.get(llave[i], ())), 8)]
         for i, r in zip(g.index, g.itertuples())))
    s = s[s["mk"].isin(g.index)]
    s = s[s["parte"] >= .005].sort_values(["rubro", "parte"], ascending=[True, False])
    pr = d[d["bs"].notna()].groupby(["rubro_n", "mk"])["bs"].agg(["median", "size"])
    L.hoja("Marcas por rubro", "Qué marcas pesan más en cada rubro importado y, con ese peso, cuánto se importaría de cada una.",
        [("Rubro", 30, "", "C"), ("Marca", 26, "", "L"), ("País de la marca", 16, "", "S"), ("Peso en las tiendas", 11, "%", "C"), ("Tiendas comparadas", 11, "n", "C"), ("Importación del rubro, 12 meses (USD)", 16, "n", "L"),
         ("Importación estimada de la marca (USD)", 16, "n", "S"), ("Precio del medio (Bs)", 12, "d", "C"), ("Productos con precio", 11, "n", "C")],
        ([r.rubro, r.mk.upper(), marcas.ORIGEN.get(r.mk), r.parte, r.tiendas, valor[r.rubro], ("=D{r}*F{r}", r.usd), *(pr.loc[(r.rubro, r.mk)] if (r.rubro, r.mk) in pr.index else (None, None))] for r in s.itertuples()), 2)
    t = m.groupby(["mk", "empresa"]).agg(n=("id", "size"), minimo=("bs", "min"), mediana=("bs", "median"), piso=("piso", "sum"), pais=("pais", "first")).reset_index()
    t = t[t["mk"].isin(g.index)].assign(o=lambda z: z["mk"].map({k: i for i, k in enumerate(g.index)})).sort_values(["o", "n"], ascending=[True, False])
    L.hoja("Marca en cada tienda", "Qué tienda vende cada marca, con cuántos productos y a qué precio.",
        [("Marca", 26, "", "L"), ("Tienda", 28, "", "L"), ("País de la marca", 16, "", "S"), ("Productos", 10, "n", "C"), ("Precio más bajo (Bs)", 11, "d", "C"), ("Precio del medio (Bs)", 11, "d", "C"), ("Vendidos, mínimo", 11, "n", "C")],
        ([r.mk.upper(), r.empresa, r.pais, r.n, r.minimo, r.mediana, r.piso or None] for r in t.itertuples()), 2)
    q = m[m["pais"].notna()].groupby("pais").agg(marcas=("mk", "nunique"), n=("id", "size"), tiendas=("empresa", "nunique"), mediana=("bs", "median"))
    q["top"] = m[m["pais"].notna()].groupby("pais")["mk"].agg(lambda x: ", ".join(y.upper() for y in x.value_counts().index[:8]))
    q = q.sort_values("n", ascending=False)
    L.hoja("Por país", "De qué país son las marcas que se ven en las tiendas bolivianas.",
        [("País de la marca", 18, "", "S"), ("Marcas", 9, "n", "C"), ("Productos", 10, "n", "C"), ("Parte de los productos con país", 12, "%", "C"), ("Tiendas", 9, "n", "C"), ("Precio del medio (Bs)", 12, "d", "C"), ("Principales marcas", 80, "", "C")],
        ([i, r.marcas, r.n, r.n / q["n"].sum(), r.tiendas, r.mediana, r.top] for i, r in zip(q.index, q.itertuples())))
    L.cerrar("Marcas en Bolivia", [
        f"{m['pais'].notna().sum():,} de {len(d):,} productos tienen una marca con país asignado y {len(m):,} tienen marca reconocida. Al resto la tienda no le pone marca o no la conocemos.".replace(",", "."),
        "El país es el de la marca, no el de fabricación: un Samsung puede venir de Vietnam. Está puesto a mano por nosotros en unas 800 marcas; donde está vacío, no lo sabemos.",
        "La importación por marca es una estimación nuestra, no un dato: el INE no publica la marca. Reparte lo que importó el país en cada rubro según el peso de la marca en las tiendas leídas. Sirve para ordenar marcas, no como cifra exacta.",
        "Medimos esa idea en 17 tiendas donde hay ventas mínimas: el peso de la marca en el catálogo calza con 75% del reparto de unidades y repartir por igual, con 55%. En bolivianos son 70% y 50%. No mide lo que se vende en ferias ni lo que entra sin declarar.",
        f"Solo se estima en rubros que llegan casi todos de afuera y con {MIN_TIENDAS} tiendas o más. Quedan fuera redes e inversores, porque ahí pesan los equipos de telefónicas y plantas solares. Una marca con importación vacía no es una marca que no se importa: su rubro principal no se puede estimar.",
        "'A precio de hoy' multiplica lo vendido desde que abrió la tienda por el precio actual, sin contar lo agotado. No es lo que facturó: los precios cambiaron mucho.",
        "'Vendidos, mínimo' existe solo en las tiendas donde se pudo deducir: compara marcas dentro de esas tiendas, no en todo el país.",
        "Las tiendas de Dismac no están: su sitio rechaza a los programas."], (dolar, str(dia)[:10]))


# --- Libro 7: proveedores del exterior ---

def proveedores():
    """proveedores.csv: vínculos leídos en páginas públicas, cada uno con su texto y su enlace. Perú sale de su aduana."""
    p = cruce.proveedores().fillna("")
    L = Libro("7_Proveedores.xlsx")
    nombre = {"embarque": "Embarque: proveedor y comprador", "proveedor en prospecto": "Lo declara la empresa ante la ASFI", "representante declarado": "Dice representar la marca",
              "marca en embarque": "Embarque: solo la marca", "cliente nombrado": "Cliente nombrado"}
    ofrecen = p[p["empresa_boliviana"] == ""].sort_values(["fuente", "rubro", "proveedor"], ascending=[False, True, True])
    p = p[p["empresa_boliviana"] != ""].sort_values(["empresa_boliviana", "proveedor"])
    p["tipo_vinculo"] = p["tipo_vinculo"].map(nombre)
    con = p
    L.hoja("Quién le vende a quién", "Un proveedor del exterior y la empresa boliviana a la que le vende, con la frase que lo prueba y su enlace.",
        [("Empresa boliviana", 32, "", "L"), ("Proveedor del exterior", 36, "", "L"), ("País", 16, "", "L"), ("¿País puesto por nosotros?", 12, "", "S"), ("Ciudad", 16, "", "L"), ("Rubro", 26, "", "C"), ("Marca", 20, "", "L"), ("Cómo se sabe", 32, "", "C"),
         ("Parte o monto que figura", 24, "", "L"), ("Fecha del dato", 14, "", "L"), ("Frase que lo prueba", 80, "", "L"), ("Página", 9, "u", "L"), ("Fuente", 24, "", "L")],
        ([r.empresa_boliviana, r.proveedor, r.pais_proveedor, r.pais_supuesto, r.ciudad_proveedor, r.rubro, r.marca, r.tipo_vinculo, r.cantidad_o_valor, r.fecha_dato, r.prueba, enlace(r.url), r.fuente] for r in con.itertuples()), 2)
    lista = lambda s: ", ".join(dict.fromkeys(x for x in s if x))
    g = con.groupby("empresa_boliviana").agg(n=("proveedor", "nunique"), paises=("pais_proveedor", lista), rubros=("rubro", lista), prov=("proveedor", lista), marcas=("marca", lista)).sort_values("n", ascending=False)
    L.hoja("Por empresa boliviana", "Cuántos proveedores del exterior le encontramos a cada empresa y cuáles.",
        [("Empresa boliviana", 34, "", "L"), ("Proveedores encontrados", 13, "n", "C"), ("Países", 34, "", "C"), ("Rubros", 40, "", "C"), ("Proveedores", 80, "", "C"), ("Marcas", 50, "", "C"), *(cruce.OTRAS[k] for k in ("en", "productos", "seguidores"))],
        ([i, r.n, r.paises, r.rubros, r.prov, r.marcas, *cruce.otras(cruce.buscar(nombre=i), ["Proveedor de afuera"], "en", "productos", "seguidores")] for i, r in zip(g.index, g.itertuples())))
    g = p.groupby(["proveedor", "pais_proveedor"]).agg(ciudad=("ciudad_proveedor", lista), n=("empresa_boliviana", lambda s: s[s != ""].nunique()), bo=("empresa_boliviana", lista), rubros=("rubro", lista), marcas=("marca", lista), como=("tipo_vinculo", lista), url=("url", "first")).reset_index().sort_values(["n", "proveedor"], ascending=[False, True])
    L.hoja("Por proveedor", "Los proveedores del exterior, con sus clientes bolivianos conocidos.",
        [("Proveedor", 38, "", "L"), ("País", 16, "", "L"), ("Ciudad", 18, "", "L"), ("Clientes bolivianos nombrados", 12, "n", "C"), ("Cuáles", 60, "", "C"), ("Rubros", 40, "", "C"), ("Marcas", 36, "", "C"), ("Cómo se sabe", 30, "", "C"), ("Página", 9, "u", "L")],
        ([r.proveedor, r.pais_proveedor, r.ciudad, r.n, r.bo, r.rubros, r.marcas, r.como, enlace(r.url)] for r in g.itertuples()))

    L.hoja("Se ofrecen a Bolivia", "Fabricantes chinos que mencionan a Bolivia en su web o en sus anuncios. No dicen a quién le venden: sirve para buscar proveedor, no como prueba de venta.",
        [("Proveedor", 44, "", "L"), ("País", 10, "", "L"), ("Rubro", 24, "", "C"), ("Qué dice", 110, "", "L"), ("Página", 9, "u", "L"), ("Fuente", 30, "", "L")],
        ([r.proveedor, r.pais_proveedor, r.rubro, r.prueba, enlace(r.url), r.fuente] for r in ofrecen.itertuples()))

    nom = fichas.nandina_nombres()
    e = pd.read_parquet(DATOS / "importadores" / "peru_bolivia.parquet")
    e = e[(e["fecha"] >= "2026") & ~e["exportador"].fillna("").map(fichas.parece_persona) & ~e["exportador"].fillna("").str.contains("PERSONA NATURAL|UNIPERSONAL|SIN NOMBRE", case=False)]
    e = e.assign(prod=[nom.get(x[:8]) or nom.get(x[:6]) or "" for x in e["nandina"].astype(str)], dia=pd.to_datetime(e["fecha"], format="%Y%m%d", errors="coerce"), dec=e["aduana"].astype(str) + e["declaracion"].astype(str))
    mejor = e.groupby(["exportador", "prod"])["fob"].sum().sort_values(ascending=False).reset_index().groupby("exportador")["prod"].agg(lambda s: "; ".join(x[:60] for x in s.iloc[:3] if x))
    v = pd.read_parquet(DATOS / "importadores" / "vinculos.parquet")
    v = v[(v["pais"] == "PERU") & v["evidencia"].str.startswith("producto registrado")].groupby("exportador")["empresa_bolivia"].agg(lista)
    g = e.groupby("exportador").agg(fob=("fob", "sum"), kilos=("kilos", "sum"), n=("dec", "nunique"), cod=("nandina", "nunique"), a=("dia", "min"), z=("dia", "max")).sort_values("fob", ascending=False)
    L.hoja("Proveedores peruanos", "Empresas de Perú que le mandaron mercadería a Bolivia, según la aduana peruana. No publica al comprador.",
        [("Empresa peruana", 44, "", "L"), ("Valor FOB (USD)", 15, "n", "C"), ("Parte del total", 10, "%", "C"), ("Kilos", 14, "n", "C"), ("Embarques", 11, "n", "C"), ("Productos distintos", 11, "n", "C"), ("Primero", 12, "f", "C"), ("Último", 12, "f", "C"), ("Qué manda más", 90, "", "C"), ("Empresa boliviana probable", 34, "", "S")],
        ([i, r.fob, r.fob / g["fob"].sum(), r.kilos, r.n, r.cod, r.a, r.z, mejor.get(i), v.get(i)] for i, r in zip(g.index, g.itertuples())))

    rub, _ = buscador.importaciones()
    filas = [[x["n"], pais, ("=D{r}*" + str(x["a"]), x["a"] * parte / 100), parte / 100] for x in rub for pais, parte in x["p"]]
    L.hoja("De dónde viene cada rubro", "Los 5 países de origen más grandes de cada rubro en los últimos 12 meses, según el INE.",
        [("Rubro", 32, "", "S"), ("País de origen", 26, "", "L"), (f"12 meses hasta {ADUANA[1]} (USD)", 16, "n", "C"), ("Parte del rubro", 11, "%", "C")], filas)
    x = pd.read_csv(AQUI / "proveedores_fuentes.csv", dtype=str).fillna("")
    L.hoja("Fuentes probadas", "Dónde se buscó y qué respondió cada sitio.", [("Fuente", 34, "", "L"), ("Resultado", 90, "", "L"), ("Página", 9, "u", "L")], ([r.fuente, r.resultado, enlace(r.url)] for r in x.itertuples()))
    pct = con["cantidad_o_valor"].str.contains(r"\d").sum()
    L.cerrar("Proveedores del exterior de empresas bolivianas", [
        f"{len(con)} vínculos entre {con['proveedor'].nunique()} proveedores o marcas y {con['empresa_boliviana'].nunique()} empresas bolivianas; {pct} traen un porcentaje, monto o cantidad. Cada uno lleva la frase y el enlace para comprobarlo.",
        "No es la lista completa ni un ranking del país: ninguna fuente gratuita publica todos los embarques a Bolivia con el nombre del comprador. Son los que se pudieron probar.",
        "'Embarque: solo la marca' son importaciones de julio de 2018: figuran el importador, la marca y el país de origen, pero no quién vendió. Pudo comprarle a un intermediario. Son pocas líneas por importador, no el total.",
        "'Dice representar la marca' no dice cuánto compra ni si compra directo de fábrica.",
        "'Lo declara la empresa ante la ASFI' viene de los prospectos de bonos. Mira la fecha del dato: algunos tienen años. En las filas de EMIPA son proveedores potenciales.",
        "'Se ofrecen a Bolivia' son anuncios y noticias del propio fabricante; nadie los comprueba. La mayoría viene de Made-in-China. En Alibaba no se hallaron fichas que nombren a Bolivia.",
        "Perú: su aduana deja en línea solo las últimas semanas (casi todo de septiembre a diciembre de 2026). La empresa boliviana probable sale de cruzar el medicamento con el registro de la AGEMED.",
        "El rubro de cada vínculo lo pusimos nosotros. No se muestran nombres de personas naturales."])


def transportadoras():
    """Dónde y cuánto se mueve la gente y la carga. transporte.py lee a las empresas; los índices son del INE."""
    L = Libro("8_Transporte.xlsx")
    s, o = (pd.read_parquet(DATOS / "transporte" / f"{x}.parquet") for x in ("salidas", "sucursales"))
    s["empresa"] = s["empresa"].replace("Trans Copacabana 1 MEM", "Trans Copacabana MEM")
    # la página de la empresa manda sobre Tickets Bolivia: así no se cuenta dos veces la misma salida
    propias = set(s.loc[s["fuente"] == "Página de la empresa", "empresa"])
    s = s[(s["fuente"] == "Página de la empresa") | ~s["empresa"].isin(propias)]
    s = s.drop_duplicates(["empresa", "origen", "destino", "salida"])
    lista = lambda x: ", ".join(sorted(set(x)))
    g = s.groupby(["origen", "destino", "nacional"]).agg(n=("salida", "size"), e=("empresa", "nunique"), cuales=("empresa", lista)).reset_index().sort_values("n", ascending=False)
    L.hoja("Por ruta", "Cuántas salidas de bus publican las empresas en cada ruta. Más salidas es más movimiento, no pasajeros contados.",
        [("Desde", 22, "", "L"), ("Hasta", 22, "", "L"), ("¿Dentro de Bolivia?", 12, "", "C"), ("Salidas publicadas", 12, "n", "C"), ("Empresas", 11, "n", "C"), ("Cuáles", 90, "", "C")],
        ([r.origen, r.destino, "Sí" if r.nacional else "No", r.n, r.e, r.cuales] for r in g.itertuples()), 2)
    g = s.groupby("empresa").agg(n=("salida", "size"), r=("destino", lambda d: len(set(zip(s.loc[d.index, "origen"], d)))), c=("origen", lista)).sort_values("n", ascending=False)
    suc = o.groupby("empresa").size()
    L.hoja("Por empresa", "Tamaño de cada empresa según las salidas y rutas que publica.",
        [("Empresa", 34, "", "L"), ("Salidas publicadas", 12, "n", "C"), ("Rutas", 10, "n", "C"), ("Oficinas leídas", 11, "n", "C"), ("Ciudades de salida", 90, "", "C")],
        ([i, r.n, r.r, suc.get(i), r.c] for i, r in zip(g.index, g.itertuples())))
    L.hoja("Horarios", "Cada salida, con su hora y su página.",
        [("Empresa", 34, "", "L"), ("Desde", 22, "", "L"), ("Hasta", 22, "", "L"), ("Hora", 9, "", "L"), ("Fuente", 22, "", "L"), ("Página", 9, "u", "L")],
        ([r.empresa, r.origen, r.destino, r.salida, r.fuente, enlace(r.url)] for r in s.sort_values(["origen", "destino", "salida"]).itertuples()))
    L.hoja("Oficinas de carga", "Dónde recibe y entrega cada una de las dos Trans Copacabana. Una oficina de barrio señala dónde hay movimiento de encomiendas.",
        [("Empresa", 26, "", "L"), ("Ciudad", 16, "", "L"), ("Oficina", 44, "", "L"), ("Dirección", 70, "", "L"), ("Servicio", 50, "", "L"), ("Página", 9, "u", "L")],
        ([r.empresa, r.ciudad, r.oficina, r.direccion, r.servicio, enlace(r.url)] for r in o.itertuples()))
    c = transporte.serie_ine("qRTzTTllH55drGl", ["pas_s", "pas_l", "car_s", "car_l"])
    k = duckdb.sql(f"""select format('{{}}-{{:02d}}', gestion, mes) p, sum(kilos) / 1000 t from read_parquet('{DATOS}/importaciones/ine_*.parquet')
        where desmed = 'CARRETERA' and not lpad(cast(nandina as varchar), 10, '0') like '27%' group by 1""").df().set_index("p")["t"]
    L.hoja("Carretera por mes", "Índices del INE de carga y pasajeros por carretera (2017 = 100), al lado de las toneladas importadas por carretera.",
        [("Mes", 10, "", "L"), ("Carga: salidas", 12, "d", "L"), ("Carga: llegadas", 12, "d", "L"), ("Pasajeros: salidas", 12, "d", "L"), ("Pasajeros: llegadas", 12, "d", "L"), ("Importado por carretera, sin combustibles (toneladas)", 20, "n", "C")],
        ([i, r.car_s, r.car_l, r.pas_s, r.pas_l, k.get(i)] for i, r in zip(c.index, c.itertuples())))
    rutas = ["Capitales fuera del eje", "Ciudades menores", "La Paz, Cochabamba y Santa Cruz", "Total nacional", "Llega del exterior", "Sale al exterior"]
    a, b = transporte.serie_ine("XilRYdNRylKW9fb", rutas), transporte.serie_ine("rVvBMz0OW6yyVtH", rutas)
    L.hoja("Avión por mes", "Kilos de carga y pasajeros por avión, por grupo de rutas, según el INE.",
        [("Mes", 10, "", "L"), *[(f"Carga (kg): {x}", 16, "n", "L") for x in rutas], *[(f"Pasajeros: {x}", 16, "n", "L") for x in rutas]],
        ([i, *a.loc[i], *(b.loc[i] if i in b.index else [])] for i in a.index))
    L.hoja("Terminales", "Pasajeros por terminal de buses de enero a noviembre de 2021 (lo último que hallamos por ciudad) y la caída de septiembre de 2026, según la ATT.",
        [("Terminal", 18, "", "L"), ("Pasajeros", 14, "n", "L"), ("Parte del total", 11, "%", "C"), ("Página", 9, "u", "L"),
         ("Salidas en sept 2026, según la ATT", 18, "", "L"), ("Alza de tarifas en sept 2026", 16, "", "L"), ("Nota", 9, "u", "L")],
        ([i, n, (f"=B{{r}}/SUM(B$2:B${len(transporte.TERMINALES) + 1})", n / sum(transporte.TERMINALES.values())), enlace(transporte.ATT),
          *transporte.SEPTIEMBRE.get(i, ("", "")), enlace(transporte.DIARIO) if i in transporte.SEPTIEMBRE else None] for i, n in transporte.TERMINALES.items()))
    v = duckdb.sql(f"select fila, columna, valor from '{DATOS}/ine/celdas/w8kgTAQaj0mkXrz.parquet'").df().pivot(index="fila", columns="columna", values="valor")
    anios, dep, filas = [str(x)[:4] for x in v.iloc[3, 1:]], "", []
    for r in v.iloc[4:].itertuples(index=False):
        n = str(r[0]).strip()
        if pd.isna(r[1]) or n == "TOTAL":
            continue
        if n in ("Particular", "Público", "Oficial"):
            filas.append([dep, n, *map(float, r[1:])])
        else:
            dep = n
    L.hoja("Vehículos", "Vehículos registrados por departamento y tipo de servicio, cada año. 'Público' es el que cobra por llevar gente o carga.",
        [("Departamento", 16, "", "L"), ("Servicio", 12, "", "L"), *[(x, 11, "n", "L") for x in anios]], filas, 2)
    leido = pd.to_datetime(s["leido"].max())
    L.cerrar("Transporte y encomiendas en Bolivia", [
        f"{len(s)} salidas de {s['empresa'].nunique()} empresas, leídas el {leido:%d-%m-%Y} en Tickets Bolivia y en la página de Trans Copacabana S.A. No están todas las flotas ni todas sus salidas.",
        f"Es una muestra: desde La Paz hay {(s['origen'] == 'La Paz').sum()} salidas y su terminal despacha entre 350 y 400 buses en un día normal. Pesan más las rutas turísticas. 25 páginas de rutas dieron error.",
        "Algunas flotas están escritas de dos formas (Trans Emperador, Línea Emperador); no las unimos.",
        "Ninguna empresa publica cuántas encomiendas lleva, qué contienen ni sus tarifas por kilo.",
        "El rastreo de encomiendas existe, pero pide el número de guía de cada cliente. No lo recorrimos: es información de los clientes.",
        "'Carga: llegadas' no sirve para medir importaciones: de 2024 a 2026 baja mientras las toneladas importadas suben.",
        "En mayo y junio de 2026 los pasajeros caen casi 90%: coincide con los bloqueos. No lo leas como menos demanda.",
        "Los pasajeros por carretera del INE no son confiables en 2026: en septiembre casi no cambian, cuando la ATT reportó caídas de 30% a 50% en las terminales por el fin de la subvención al diésel."])




def zona(z, libro, titulo, todas, feria, notas):
    """Las tiendas de una zona comercial. uyustus.py las junta y ubica."""
    uyustus.usar(z)
    L = Libro(libro)
    t = pd.read_parquet(DATOS / z / "tiendas.parquet")
    t = t[~t["cerrado"]]
    cat = pd.read_parquet(DATOS / "catalogo.parquet", columns=["tienda", "id", "precio"]).groupby("tienda").agg(n=("id", "size"), p=("precio", "count"))
    corto = lambda s: re.sub(r"[^a-z0-9]", "", s)
    base = {re.sub(r"(bolivia|bo|store|srl|shop)$", "", corto(x.removeprefix("www.").split(".")[0])): x for x in cat.index}
    dom = t["web"].fillna("").str.extract(r"//(?:www\.|shop\.)?([^/?#]+)")[0]
    nom = t["nombre"].map(lambda x: corto(uyustus.llave(x))).map(lambda x: base.get(x) if len(x) > 3 else None)
    t["sitio"] = dom.where(dom.isin(cat.index)).fillna(nom)
    t["com"] = ~t["rubro"].isin(uyustus.NO_TIENDA)
    t = t.sort_values(["com", "lugar", "calle", "rubro", "nombre"], ascending=[False, False, False, True, True])
    si = lambda x: "Sí" if x else "No"
    L.hoja("Tiendas", "Cada negocio visto, con su rubro, calle, galería y enlaces. Filtra por calle, rubro o galería.",
        [("Negocio", 44, "", "L"), ("Rubro", 30, "", "C"), ("Calle", 14, "", "C"), ("Dónde", 15, "", "C"), ("Galería", 20, "", "L"), ("Dirección que publica", 54, "", "L"), ("¿Dice que importa o vende por mayor?", 13, "", "C"), ("¿Es tienda?", 9, "", "C"),
         ("¿En Google Maps?", 9, "", "L"), ("¿En Facebook?", 10, "", "L"), ("Nota en Google", 9, "d", "L"), ("Google Maps", 9, "u", "L"), ("Facebook", 9, "u", "L"), ("Otra fuente", 9, "u", "L"), ("Página propia", 9, "u", "L"), ("Productos leídos en su página", 11, "n", "L"), ("Fuentes", 34, "", "L"), ("Latitud", 11, "g", "L"), ("Longitud", 11, "g", "L"), ("¿En Google o Facebook con ubicación?", 12, "", "L"), ("¿En directorios o redes, leído a mano?", 12, "", "L"), *(cruce.OTRAS[k] for k in ("en", "seguidores"))],
        ([r.nombre, r.rubro, r.calle, r.lugar, r.galeria, r.direccion, si(r.importa), si(r.com), si("Google" in r.fuentes), si("Facebook" in r.fuentes), r.nota, enlace(r.google), enlace(r.facebook), enlace(r.otra), enlace(r.web), cat["n"].get(r.sitio), r.fuentes, r.lat, r.lon, si(r.mapas), si(r.mano), *cruce.otras(cruce.buscar(nombre=r.nombre, web=r.web, facebook=r.facebook), [{"uyustus": "Uyustus", "eloysalmon": "Eloy Salmón"}[z]], "en", "seguidores")] for r in t.itertuples()))

    fin = len(t) + 1
    col = lambda c: f"Tiendas!${c}$2:${c}${fin}"
    calles = list(uyustus.CALLES)
    s = t[t["com"]]
    por, ref = ("calle", "C") if len(calles) > 1 else ("lugar", "D")      # con una sola calle, lo útil es separar lo que está a la vuelta
    cols = calles if len(calles) > 1 else ["Sobre la calle", "A la vuelta"]
    T = letra(len(cols) + 1)   # columna del total
    x = s.pivot_table(index="rubro", columns=por, values="nombre", aggfunc="count", fill_value=0).reindex(columns=cols, fill_value=0)
    x = x.loc[x.sum(axis=1).sort_values(ascending=False).index]
    L.hoja("Por rubro y calle", "Qué se vende en cada calle: cuántas tiendas de cada rubro, contando las de a la vuelta.",
        [("Rubro", 34, "", "C"), *[(c, 14, "n", "C") for c in cols], ("Total", 10, "n", "C"), ("Dicen que importan o venden por mayor", 14, "n", "C"), ("Parte del total", 10, "%", "C")],
        ([r, *[(f'=COUNTIFS({col("B")},$A{{r}},{col(ref)},{letra(i)}$1,{col("H")},"Sí")', int(x.loc[r, c])) for i, c in enumerate(cols, 1)], (f"=SUM(B{{r}}:{letra(len(cols))}{{r}})", int(x.loc[r].sum())),
          (f'=COUNTIFS({col("B")},$A{{r}},{col("G")},"Sí",{col("H")},"Sí")', int((s["rubro"].eq(r) & s["importa"]).sum())), (f"={T}{{r}}/SUM({T}$2:{T}${len(x) + 1})", x.loc[r].sum() / len(s))] for r in x.index))

    g = t[t["rubro"].eq(uyustus.GALERIA)]
    G = {}

    def de_galeria(nombre, r=None):
        k = uyustus.llave_galeria(nombre)
        k = next((x for x in G if uyustus.misma_galeria(x, k)), k)
        return G.setdefault(k, dict(nombre=nombre if r else "Galería " + nombre if not re.search("(?i)plaza|market|mall|center|v[ií]a", nombre) else nombre, calle=None, dir=None, url=None, t=[]))
    for r in sorted(g.itertuples(), key=lambda r: len(r.nombre)):
        q = de_galeria(r.nombre, r)
        q.update(calle=q["calle"] or r.calle, dir=q["dir"] or r.direccion, url=q["url"] or r.google or r.facebook or r.otra)
    for r in sorted(t[t["galeria"].notna() & ~t["rubro"].eq(uyustus.GALERIA)].itertuples(), key=lambda r: len(r.galeria)):
        q = de_galeria(r.galeria)
        q["calle"] = q["calle"] or r.calle
        q["t"].append((r.nombre, r.rubro))
    filas = sorted((q for k, q in G.items() if k), key=lambda q: (-len(q["t"]), q["nombre"]))
    L.hoja("Galerías", "Las galerías y centros comerciales, y qué tiendas dicen estar adentro. La mayoría de las tiendas no dice en qué galería está.",
        [("Galería", 40, "", "L"), ("Calle", 14, "", "C"), ("Dirección", 50, "", "L"), ("Tiendas que dicen estar ahí", 12, "n", "C"), ("Rubros", 50, "", "C"), ("Cuáles", 90, "", "L"), ("Enlace", 9, "u", "L")],
        ([q["nombre"], q["calle"], q["dir"], len(q["t"]), ", ".join(pd.Series([b for _, b in q["t"]], dtype=object).value_counts().index[:3]), ", ".join(sorted(a for a, _ in q["t"])), enlace(q["url"])] for q in filas))

    zonas = [(f"{c}, sobre la calle", c, "Sobre la calle") for c in calles] + [(f"{todas}, sobre la calle", "*", "Sobre la calle")] * (len(calles) > 1) + [(f"{todas}, con las cuadras de a la vuelta", "*", "*")]
    E = []
    listas = [("Google contra Facebook: tiende a quedarse corta", "I", "J", lambda y: (y["fuentes"].str.contains("Google"), y["fuentes"].str.contains("Facebook"))),
              ("Google y Facebook contra directorios: tiende a pasarse", "T", "U", lambda y: (y["mapas"], y["mano"]))]
    for (n, c, l), (como, A, B, partir) in ((q, k) for k in listas for q in zonas):
        y = s[(s["calle"].eq(c) | (c == "*")) & (s["lugar"].eq(l) | (l == "*"))]
        a, b = partir(y)
        if (a & b).sum() < 7 or A == "T" and l == "*":      # pocas repetidas: no sirve. Y los directorios se buscaron por el nombre de la calle, no por las vecinas
            continue
        base = f'{col("H")},"Sí",{col("C")},$B{{r}},{col("D")},$C{{r}}'
        e, lo, hi = uyustus.faltan(a.sum(), b.sum(), (a & b).sum())
        si = lambda f, v: (f'=IF((F{{r}}+1)*(G{{r}}+1)/(H{{r}}+1)-1<E{{r}},"No alcanza",{f})', v if e >= len(y) else "No alcanza")       # da menos de las que ya se ven
        E.append([n, c, l, como, (f"=COUNTIFS({base})", len(y)), (f'=COUNTIFS({base},{col(A)},"Sí")', int(a.sum())), (f'=COUNTIFS({base},{col(B)},"Sí")', int(b.sum())), (f'=COUNTIFS({base},{col(A)},"Sí",{col(B)},"Sí")', int((a & b).sum())),
                  si("(F{r}+1)*(G{r}+1)/(H{r}+1)-1", e), si("MAX(E{r},I{r}-1.96*L{r})", max(len(y), e - (hi - e))), si("I{r}+1.96*L{r}", hi), ("=SQRT((F{r}+1)*(G{r}+1)*(F{r}-H{r})*(G{r}-H{r})/((H{r}+1)^2*(H{r}+2)))", (hi - e) / 1.96)])
    L.hoja("Cuántas faltan", "Dos estimaciones de cuántas tiendas hay de verdad, según cuánto se repiten entre una lista y otra. Son una orientación, no un tope ni un piso.",
        [("Zona", 40, "", "L"), ("Calle", 14, "", "L"), ("Dónde", 15, "", "L"), ("Qué listas se comparan", 48, "", "L"), ("Tiendas vistas", 10, "n", "C"), ("En la primera lista", 10, "n", "C"), ("En la segunda lista", 10, "n", "C"), ("En las dos", 10, "n", "C"), ("Estimadas en total", 11, "n", "S"), ("Desde", 9, "n", "S"), ("Hasta", 9, "n", "S"), ("Error de la estimación", 11, "d", "S")], E)

    q = pd.read_csv(AQUI / f"{z}_precios.csv", dtype=str).fillna("")
    L.hoja("Precios en TikTok" if z == "uyustus" else "Precios en redes", "Precios sueltos que las tiendas de la zona anuncian en redes. Casi todos sin fecha.",
        [("Negocio", 30, "", "L"), ("Producto", 44, "", "L"), ("Marca", 14, "", "L"), ("Precio (Bs)", 11, "d", "L"), ("Unidad", 10, "", "L"), ("Lo que dice", 70, "", "L"), ("Página", 9, "u", "L")],
        ([r.negocio, r.producto, r.marca, float(r.precio_bs), r.unidad, r.prueba, enlace(r.url)] for r in q.itertuples()))
    q = pd.read_csv(AQUI / f"{z}_contexto.csv", dtype=str).fillna("")
    L.hoja(*feria,
        [("Tema", 24, "", "L"), ("Dato", 74, "", "L"), ("Cifra", 34, "", "L"), ("Lugar al que se refiere", 40, "", "L"), ("Fecha del dato", 16, "", "L"), ("Fuente", 9, "u", "L")],
        ([r.tema.capitalize(), r.dato, r.cifra, r.lugar, r.fecha_dato, enlace(r.url)] for r in q.itertuples()))
    L.cerrar(titulo, [
        "Hay {:,} negocios a la vista: {:,} son tiendas".format(len(t), len(s)).replace(",", ".") + " y el resto comida, salud y servicios. Es lo que figura en internet, no un conteo en la calle.",
        *notas,
        "'Cuántas faltan' trae dos cálculos. Google contra Facebook tiende a quedarse corto, porque ambos ven casi las mismas tiendas y no las del fondo de las galerías. Contra los directorios tiende a pasarse, porque algunos son viejos y listan tiendas que ya cerraron.",
        "Esos cálculos suponen que las listas no dependen una de otra y que reconocimos todas las repetidas, y ninguna de las dos cosas está comprobada. Si se nos pasó 1 de cada 10 repetidas, lo estimado baja cerca de 10%. 'No alcanza' quiere decir que el cálculo da menos tiendas de las que ya se ven: no sirve ahí.",
        "El rubro sale del nombre y de la categoría que puso Google o Facebook. Algunas tiendas pueden haber cerrado o mudado: ninguna fuente dice cuándo se revisó.",
        "Una tienda se cuenta una vez aunque esté en varias fuentes, si el nombre es casi igual y está cerca. Dos sucursales cercanas con el mismo nombre pueden quedar como una.",
        "No se guardaron teléfonos ni correos. Fuentes: Google Maps, Overture (páginas de Facebook), OpenStreetMap, directorios y buscador, diciembre de 2026."])


def zona_uyustus():
    zona("uyustus", "9_Uyustus.xlsx", "Uyustus, Calatayud y Buenos Aires", "Las tres",
         ("Tamaño de la feria", "Lo que dicen estudios y prensa: puestos, comerciantes, días de feria, incendios y movimiento."), [
        "La Buenos Aires se toma desde la Uyustus hasta la Max Paredes. 'Sobre la calle' es hasta 40 metros o cuando la dirección lo dice; 'A la vuelta', hasta 120 metros.",
        "No entran los puestos de la feria sin página ni ficha: un estudio citado en 'Tamaño de la feria' habla de 700 puestos y unos 6.000 comerciantes en el mercado Huyustus, con datos de 2007."])


def zona_eloysalmon():
    zona("eloysalmon", "10_Eloy_Salmon.xlsx", "Calle Eloy Salmón", "Eloy Salmón",
         ("Qué se sabe de la calle", "Lo que dicen estudios, prensa y marcas sobre la Eloy Salmón."), [
        "Se toma la calle entera, unos 460 metros. 'Sobre la calle' es hasta 40 metros o cuando la dirección lo dice; 'A la vuelta', hasta 120 metros.",
        "Para comparar: la asociación de comerciantes tenía fichas de 650 comercios de la calle y sus alrededores en 2015, y un estudio de 2018 habla de 800 comerciantes afiliados. Los enlaces están en 'Qué se sabe de la calle'."])


def libro_tiktok():
    """Qué muestran las tiendas en TikTok y qué se mira más. tiktok.py lee las cuentas."""
    L = Libro("11_TikTok.xlsx")
    c = pd.DataFrame(tiktok.leer("cuentas.jsonl")).sort_values("momento", kind="stable")
    primero = c.dropna(subset=["seguidores"]).groupby("cuenta").agg(antes=("seguidores", "first"), veces=("momento", lambda m: m.str[:10].nunique()))
    c = c.drop_duplicates("cuenta", keep="last").merge(pd.read_csv(AQUI / "tiktok_cuentas.csv", keep_default_na=False), on="cuenta").join(primero, on="cuenta")
    c = c[c["seguidores"].notna()]
    d = tiktok.tabla()
    d = d[d["cuenta"].isin(c["cuenta"])].merge(c[["cuenta", "empresa", "ciudad", "rubro"]], on="cuenta").sort_values("vistas", ascending=False)
    # modelos que se nombran sin la marca, y marcas que aquí son otra cosa (un barrio, una tienda, un ramo de flores)
    linea = {"galaxy": "samsung", "iphone": "apple", "ipad": "apple", "macbook": "apple", "imac": "apple", "airpods": "apple", "redmi": "xiaomi", "poco": "xiaomi"}
    aparte = re.compile(r"\b(?:rosita|hipermaxi|ramo|cotoca|san juan)\b")
    texto = [aparte.sub(" ", re.sub(r"\b(?:galaxy|iphone|ipad|macbook|imac|airpods|redmi|poco (?=[xfmc] ?\d))", lambda m: linea[m[0].strip()] + " ", tiktok.normal(t + " " + e))) for t, e in zip(d["texto"], d["encima"])]
    d["marca"] = [marcas.ALIAS.get(m, m) for m in map(marcas.en_nombre, texto)]
    # en las cuentas de motos y autos valen también las marcas de vehículos, que en otra tienda serían palabras corrientes
    ve = {marcas.normal(x): p for m, p in pd.read_csv(AQUI / "vehiculos_marcas.csv", dtype=str)[["marca", "pais_marca"]].itertuples(index=False) for x in re.split(r"[/(),]", m) if len(x.strip()) > 1 and x.strip() not in ("UM", "TED", "Sure", "MLA Automotors", "multimarca desde EEUU", "mini autos", "motos", "comerciales")}
    de_ve = re.compile(r"\b(" + "|".join(sorted(ve, key=len, reverse=True)) + r")\b")
    d["marca"] = [m[1] if re.match(r"auto|moto|.*motos$", r) and (m := de_ve.search(t)) else x for x, t, r in zip(d["marca"], texto, d["rubro"])]
    pais = lambda k: marcas.ORIGEN.get(k) or re.sub(r" \(.*", "", str(ve.get(k) or "")) or None
    d["mes"] = d["fecha"].dt.strftime("%Y-%m")
    d["tipo"] = d["producto"].fillna("Sin producto claro")
    d["reac"] = d[["megusta", "comentarios", "compartidos", "guardados"]].sum(axis=1, min_count=4)
    # muchas vistas y casi ninguna reacción es lo que deja la publicidad pagada
    d["anuncio"] = d["anuncio"].eq(True)       # lo dice TikTok en la ficha del video
    d["pagado"] = (d["vistas_f"] >= 20000) & (d["reac"] / d["vistas_f"] < .01) | d["anuncio"]
    una = lambda s: re.sub(r"\s+", " ", str(s)).strip()
    fin = len(d) + 1
    col = lambda x: f"Videos!${x}$2:${x}${fin}"
    crece = lambda r: r.vistas - r.primera if r.lecturas > 1 and r.momento[:10] != r.desde[:10] else None

    d["gmil"], d["cmil"] = (1000 * d[k] / d["vistas_f"].where(d["vistas_f"] >= 200) for k in ("guardados", "compartidos"))
    tipos = d[d["producto"].notna()].groupby("producto").agg(n=("id", "size"), t=("cuenta", "nunique"), v=("vistas", "sum"), med=("vistas", "median"), g=("gmil", "median"), c=("cmil", "median"), pag=("pagado", "sum"))
    mejor = d[~d["pagado"]].drop_duplicates("producto").set_index("producto")
    tipos["pocos"] = tipos["n"] < 15
    tipos = tipos.sort_values(["pocos", "med"], ascending=[True, False])
    L.hoja("Qué se mira", "Por tipo de producto, del que más se mira al que menos, según el video del medio. Los tipos con menos de 15 videos van al final. Empieza por aquí.",
        [("Tipo de producto", 34, "", "C"), ("Vistas del video del medio", 12, "n", "C"), ("Videos", 9, "n", "C"), ("Tiendas que lo muestran", 11, "n", "C"), ("Vistas sumadas", 14, "n", "C"), ("Guardados por mil vistas, video del medio", 13, "d", "C"), ("Compartidos por mil vistas, video del medio", 13, "d", "C"),
         ("Videos que son o parecen publicidad pagada", 12, "n", "S"), ("El más visto, sin publicidad", 70, "", "L"), ("De", 26, "", "L"), ("Vistas", 11, "n", "L"), ("Ver", 8, "u", "L")],
        ([k, r.med, (f'=COUNTIFS({col("A")},$A{{r}})', r.n), r.t, (f'=SUMIFS({col("G")},{col("A")},$A{{r}})', r.v), r.g, r.c, (f'=COUNTIFS({col("A")},$A{{r}},{col("Q")},"?*")', int(r.pag)),
          una(mejor.at[k, "texto"])[:300], mejor.at[k, "empresa"], mejor.at[k, "vistas"], enlace(f"https://www.tiktok.com/@{mejor.at[k, 'cuenta']}/video/{mejor.at[k, 'id']}")] for k, r in zip(tipos.index, tipos.itertuples())))

    L.hoja("Videos", "Cada video leído, del más visto al menos visto. Filtra por tipo, tienda, ciudad, marca o mes.",
        [("Tipo de producto", 30, "", "C"), ("Lo que dice", 70, "", "L"), ("Marca", 14, "", "C"), ("Tienda", 28, "", "L"), ("Ciudad", 16, "", "L"), ("Publicado", 11, "f", "L"), ("Vistas", 11, "n", "L"), ("Contra lo normal de la tienda (1 = igual)", 13, "d", "C"), ("Vistas ganadas desde la primera lectura", 13, "n", "C"),
         ("Me gusta", 10, "n", "L"), ("Comentarios", 11, "n", "L"), ("Compartidos", 11, "n", "L"), ("Guardados", 10, "n", "L"), ("Precio que dice (Bs)", 11, "d", "L"), ("Otros precios que dice", 20, "", "L"), ("Escrito sobre el video", 50, "", "L"), ("¿Publicidad pagada?", 12, "", "S"), ("Mes", 9, "", "L"), ("Cuenta", 24, "", "L"), ("Ver", 8, "u", "L")],
        ([r.tipo, una(r.texto), r.marca.upper() if isinstance(r.marca, str) else None, r.empresa, r.ciudad, r.fecha.normalize(), r.vistas, r.contra, crece(r), r.megusta, r.comentarios, r.compartidos, r.guardados,
          r.precios[0] if r.precios else None, ", ".join(f"{p:g}" for p in r.precios[1:8]), una(r.encima), "Sí, según TikTok" if r.anuncio else "Puede ser" if r.pagado else None, r.mes, "@" + r.cuenta, enlace(f"https://www.tiktok.com/@{r.cuenta}/video/{r.id}")] for r in d.itertuples()), fijas=2)

    q = d[d["precios"].map(len) > 0].sort_values(["producto", "vistas"], ascending=[True, False])
    L.hoja("Precios", "Los videos que dicen el precio, en el texto o escrito encima. Muchas de estas tiendas no publican precios en ningún otro lado.",
        [("Tipo de producto", 30, "", "C"), ("Lo que dice", 70, "", "L"), ("Escrito sobre el video", 60, "", "L"), ("Precio (Bs)", 11, "d", "L"), ("Otros precios que dice", 20, "", "L"), ("Marca", 14, "", "C"), ("Tienda", 28, "", "L"), ("Ciudad", 16, "", "L"), ("Publicado", 11, "f", "L"), ("Vistas", 11, "n", "L"), ("Ver", 8, "u", "L")],
        ([r.tipo, una(r.texto), una(r.encima), r.precios[0], ", ".join(f"{p:g}" for p in r.precios[1:8]), r.marca.upper() if isinstance(r.marca, str) else None, r.empresa, r.ciudad, r.fecha.normalize(), r.vistas, enlace(f"https://www.tiktok.com/@{r.cuenta}/video/{r.id}")] for r in q.itertuples()))

    m = d[d["marca"].notna()].groupby("marca").agg(n=("id", "size"), t=("cuenta", "nunique"), v=("vistas", "sum"), med=("vistas", "median"), p=("producto", lambda x: ", ".join(x.dropna().value_counts().index[:3])), e=("empresa", lambda x: ", ".join(x.value_counts().index[:5]))).sort_values(["t", "v"], ascending=False)
    L.hoja("Marcas", "Qué marcas muestran las tiendas, y cuántas vistas juntan. La marca se busca en el texto.",
        [("Marca", 22, "", "C"), ("País de la marca", 16, "", "S"), ("Videos", 9, "n", "C"), ("Tiendas que la muestran", 11, "n", "C"), ("Vistas sumadas", 14, "n", "C"), ("Vistas del video del medio", 12, "n", "C"), ("Tipos de producto", 60, "", "C"), ("Tiendas", 70, "", "L")],
        ([k.upper(), pais(k), (f'=COUNTIFS({col("C")},$A{{r}})', r.n), r.t, (f'=SUMIFS({col("G")},{col("C")},$A{{r}})', r.v), r.med, r.p, r.e] for k, r in zip(m.index, m.itertuples())))

    x = d.groupby("cuenta").agg(n=("id", "size"), med=("vistas", "median"), tot=("vistas", "sum"), ult=("fecha", "max"), tipo=("producto", lambda x: ", ".join(x.dropna().value_counts().index[:3])), total=("videos_cuenta", "max"))
    c = c.join(x, on="cuenta").sort_values("seguidores", ascending=False)
    L.hoja("Tiendas", "Las cuentas leídas: seguidores, vistas y cuándo publicaron por última vez.",
        [("Tienda", 34, "", "L"), ("Cuenta", 26, "", "L"), ("Ciudad", 26, "", "L"), ("Seguidores", 12, "n", "L"), ("Seguidores ganados desde la primera lectura", 14, "n", "C"), ("Me gusta en total", 12, "n", "L"), ("Videos publicados", 11, "n", "L"), ("Videos leídos", 9, "n", "C"), ("Vistas del video del medio", 12, "n", "C"),
         ("Último video", 11, "f", "L"), ("Qué muestra más", 60, "", "C"), ("De dónde salió la cuenta", 34, "", "L"), ("Ver", 8, "u", "L"), *(cruce.OTRAS[k] for k in ("en", "productos", "trae"))],
        ([r.empresa, "@" + r.cuenta, r.ciudad, r.seguidores, r.seguidores - r.antes if r.veces > 1 else None, r.megusta, r.total, r.n, r.med, r.ult.normalize() if pd.notna(r.ult) else None, r.tipo, r.de_donde, enlace(f"https://www.tiktok.com/@{r.cuenta}"), *cruce.otras(cruce.buscar(cuenta=r.cuenta), ["TikTok"], "en", "productos", "trae")] for r in c.itertuples()))
    dia = (pd.to_datetime(c["momento"]).max() - pd.Timedelta(hours=4)).strftime("%d/%m/%Y")
    L.cerrar("TikTok: qué muestran las tiendas y qué se mira", [
        f"Son {len(c)} cuentas y {len(d):,} videos, leídos el {dia}. TikTok entrega entre 9 y 13 videos por cuenta: los que la tienda fijó arriba y los más recientes, no todos.".replace(",", ".", 1) if len(d) > 999 else f"Son {len(c)} cuentas y {len(d)} videos, leídos el {dia}. TikTok entrega entre 9 y 13 videos por cuenta: los que la tienda fijó arriba y los más recientes, no todos.",
        "Vistas no son ventas. Muestran qué llama la atención, y pueden venir de otros países, de publicidad pagada o de un video de humor. Por eso 'Qué se mira' se ordena por el video del medio y no por la suma. Guardar un video se parece más a querer comprar que solo verlo.",
        "'Contra lo normal de la tienda' compara el video con el del medio de esa misma tienda: 3 quiere decir tres veces más vistas que lo habitual ahí. Sirve para comparar tiendas grandes con chicas.",
        f"'Publicidad pagada': en {int(d['anuncio'].sum())} videos lo dice TikTok. En otros {int((d['pagado'] & ~d['anuncio']).sum())} es sospecha nuestra: 20.000 vistas o más y menos de 10 reacciones por cada mil, cuando lo normal en estas tiendas es entre 17 y 55. Esa regla sola encuentra la mitad de los que TikTok marca.",
        "El tipo de producto y la marca se buscan en el texto; en una muestra de 80 acertó en unos 70. Donde el texto no nombra el producto, queda 'Sin producto claro': suelen ser ubicaciones, saludos y sorteos.",
        "Diciembre pesa mucho por ser lo más reciente: hay juguetes y Navidad de más. Para ver qué sube y qué baja hay que repetir la lectura; las columnas 'ganados' se llenan desde la segunda.",
        f"Me gusta, comentarios, compartidos, guardados y texto escrito encima están en {int(d['vistas_f'].notna().sum())} de los {len(d)} videos: se leen de a uno, empezando por los más vistos de cada tienda.",
        "Las cuentas salieron de los enlaces en las páginas de las tiendas y del buscador. Se quitaron a mano las que publican desde otro país y no son de una tienda de aquí.",
        "No se guardaron teléfonos, comentarios ni nombres de personas etiquetadas."])


# --- Libro 12: todo cruzado ---

def libro_cruce():
    """Junta los otros libros por producto, marca, empresa y departamento. Va al final: lee los libros 4, 6 y 11."""
    d, dolar, dia = buscador.cargar()
    t, fin = cruce.tipos(d)
    m, e, z = cruce.marcas_cruzadas(), cruce.empresas(), cruce.departamentos()
    c = pd.DataFrame(cruce.coinciden(t, m))
    L = Libro("12_Cruce.xlsx")
    q = pd.read_csv(DATOS / "mercado" / "celulares_audifonos.csv").query("producto == 'celular inteligente' and metodo == 'registrado'")
    registrado = q.sort_values("anio")["central"].iat[-1].round(-3)
    fin = f"{fin:%Y-%m}"
    t["cre"] = t["imp"] / t["imp_antes"] - 1
    buenos = t[t["videos"] >= 15]
    mv, mc = buenos["vistas"].median(), t["cre"].median()
    lee = lambda r: "Pocos videos para decir" if r.videos < 15 else f"Se mira {'mucho' if r.vistas >= mv else 'poco'}, la importación crece {'más' if r.cre >= mc else 'menos'} que el resto"
    t["lee"] = [lee(r) for r in t.itertuples()]
    orden = {"Se mira mucho, la importación crece más que el resto": 0, "Se mira mucho, la importación crece menos que el resto": 1, "Se mira poco, la importación crece más que el resto": 2, "Se mira poco, la importación crece menos que el resto": 3}
    t = t.assign(o=t["lee"].map(orden).fillna(4)).sort_values(["o", "vistas"], ascending=[True, False])
    venta = lambda r, v: v if (r.con_venta or 0) >= 3 and (r.piso or 0) >= 20 else None
    L.hoja("Por producto", "Cada tipo de producto con lo que dice la aduana, TikTok, las tiendas en línea y las tiendas de la calle. Empieza por aquí.",
        [("Tipo de producto", 30, "", "C"), ("Lectura", 52, "", "S"), (f"Importación, 12 meses hasta {fin} (USD)", 15, "n", "L"), ("12 meses anteriores (USD)", 15, "n", "L"), ("Cambio", 9, "%", "C"), ("Cambio en kilos", 9, "%", "C"), ("Cambio, últimos 3 meses contra los mismos del año pasado", 13, "%", "C"),
         ("Videos de TikTok", 9, "n", "C"), ("Vistas del video del medio", 11, "n", "C"), ("Guardados por mil vistas", 11, "d", "C"), ("Tiendas que lo muestran en TikTok", 11, "n", "C"), ("Tiendas en línea que lo venden", 11, "n", "C"), ("Productos en línea", 10, "n", "C"), ("Precio del medio en línea (Bs)", 11, "d", "C"),
         ("Cambio de precio en un año, 4 cadenas", 12, "%", "C"), ("Vendidos en línea, mínimo", 11, "n", "C"), ("Vendidos, mínimo, a precio de hoy (Bs)", 12, "n", "S"), ("Tiendas en Uyustus y Eloy Salmón", 11, "n", "C"), ("Proveedores de afuera encontrados", 12, "n", "C"), ("De dónde viene más", 15, "", "L"), ("Parte de ese país", 9, "%", "C"), ("Códigos de aduana", 30, "", "S")],
        ([r.tipo, r.lee, r.imp, r.imp_antes, ("=C{r}/D{r}-1", r.cre), r.kilos / r.kilos_antes - 1, r.tri / r.tri_antes - 1, r.videos, r.vistas, r.guarda, r.tk, r.tiendas, r.productos, r.bs, r.sube, venta(r, r.piso), venta(r, r.venta), r.calle, r.prov, r.pais, r.parte, r.codigos] for r in t.itertuples()))
    junto = lambda x, k=8: ", ".join(sorted(x)[:k]) + (f" y {len(x) - k} más" if len(x) > k else "") if isinstance(x, set) else None
    L.hoja("Por marca", "Cada marca vista en dos fuentes o más, o importada y en 8 tiendas o más: dónde se vende, quién la muestra, quién la trae y de quién viene.",
        [("Marca", 24, "", "L"), ("Fuentes", 9, "n", "C"), ("Tipo", 12, "", "S"), ("País de la marca", 15, "", "S"), ("Rubro principal", 26, "", "C"), ("Tiendas en línea", 9, "n", "C"), ("Productos", 10, "n", "C"), ("Precio del medio (Bs)", 11, "d", "C"), ("Vendidos en línea, mínimo", 11, "n", "C"),
         ("Importación estimada, 12 meses (USD)", 14, "n", "S"), ("Equipos con permiso de la ATT", 11, "n", "L"), ("Tiendas en TikTok", 9, "n", "C"), ("Vistas del video del medio", 11, "n", "C"), ("¿Sabemos quién la trae?", 14, "", "C"), ("Quién dice traerla o representarla", 60, "", "L"), ("Proveedor de afuera", 44, "", "L"), ("Pidió registrar su marca aquí en 2026", 34, "", "L")],
        ([i, r["n"], r["Tipo"], r["País de la marca"], r["Rubro principal"], r["Tiendas que la venden"], r["Productos a la vista"], r["Precio del medio (Bs)"], r["Vendidos, mínimo"], r["Importación estimada, 12 meses (USD)"], r["Equipos con permiso vigente de la ATT"], r["Tiendas que la muestran"], r["Vistas del video del medio"],
          "Sí" if isinstance(r["trae"], set) else "No la encontramos", junto(r["trae"]), junto(r["afuera"]), r["pide"]] for i, r in zip(m.index, m.to_dict("records"))))
    f = pd.read_parquet(DATOS / "fichas_empresas.parquet", columns=["clave", "empresa", "pais"]).query("pais == 'BO'").drop_duplicates("clave").set_index("clave")["empresa"]
    q = pd.read_excel(LIBROS / "4_Empresas.xlsx", sheet_name="Empresas").drop_duplicates("Empresa").set_index("Empresa")
    v = pd.read_excel(LIBROS / "11_TikTok.xlsx", sheet_name="Tiendas").set_index("Cuenta")
    dato = lambda r, k: q[k].get(f.get(r.ficha)) if r.ficha else None
    L.hoja("Por empresa", "Cada empresa que aparece en dos fuentes distintas o más, en una sola fila.",
        [("Empresa", 36, "", "L"), ("Fuentes", 9, "n", "C"), ("En cuáles", 50, "", "C"), ("Productos en línea", 10, "n", "C"), ("Página", 28, "", "L"), ("Cuenta de TikTok", 24, "", "L"), ("Seguidores", 11, "n", "L"), ("Vistas del video del medio", 11, "n", "C"), ("Qué muestra en TikTok", 40, "", "C"), ("Local visto en", 22, "", "L"), ("Rubro de su local", 26, "", "C"), ("Locales en el mapa", 9, "n", "L"),
         ("Ingresos de la gestión (Bs)", 15, "n", "L"), ("Importación de medicamentos (USD)", 14, "n", "S"), ("Registros donde figura", 36, "", "L"), ("Marcas que trae o representa", 44, "", "L"), ("Proveedores de afuera", 50, "", "L"), ("Cómo se unió", 20, "", "C"), ("Nombres que se juntaron", 60, "", "L")],
        ([r.empresa, r.n, ", ".join(r.fuentes), r.productos, r.sitio, "@" + r.cuenta if isinstance(r.cuenta, str) else None, r.seguidores, v["Vistas del video del medio"].get(f"@{r.cuenta}"), v["Qué muestra más"].get(f"@{r.cuenta}"), ", ".join(r.local), r.rubro or None, dato(r, "Locales en el mapa"),
          dato(r, "Ingresos de la gestión (Bs)"), dato(r, "Importación de medicamentos (USD)"), r.registros, cruce.corta(r.trae), cruce.corta(r.proveedores), r.como, " / ".join(r.nombres)] for r in e.itertuples()))
    L.hoja("Por departamento", "Cuánta gente y negocios hay en cada departamento y cuánto de eso alcanzamos a ver.",
        [("Departamento", 16, "", "L"), ("Personas (censo, municipios leídos)", 13, "n", "L"), ("Negocios, estimado", 12, "n", "S"), ("Negocios por mil personas", 11, "d", "C"), ("Comercios en el mapa", 11, "n", "L"), ("Tiendas en línea ubicadas", 11, "n", "C"), ("Tiendas en TikTok", 10, "n", "C"), ("Anuncios de empleo", 10, "n", "C"), ("Salidas de bus publicadas", 11, "n", "C"), ("Celulares que harían falta en 2026, mínimo", 13, "n", "S"), ("Estimado", 12, "n", "S"), ("Máximo", 12, "n", "S"), ("Motos con placa, 2025", 12, "n", "L"), ("Hogares con moto, censo 2024", 11, "%", "C"), ("Adultos en Facebook e Instagram, desde", 14, "n", "L")],
        ([i, r["Personas (censo)"], dos(r["Negocios, estimado"]), ("=C{r}/B{r}*1000", 1000 * dos(r["Negocios, estimado"]) / r["Personas (censo)"]), r["Comercios en el mapa"], r["linea"], r["tiktok"], r["empleo"], r["buses"], r["cel_bajo"], r["cel_central"], r["cel_alto"], r["motos"], r["conmoto"], r["meta"]] for i, r in zip(z.index, z.to_dict("records"))))
    L.hoja("Coinciden o no", "Si una fuente dice que algo va arriba, ¿la otra también? Muestra en cuáles apoyarse y en cuáles no.",
        [("Qué se compara", 20, "", "L"), ("Una fuente", 40, "", "L"), ("La otra", 48, "", "L"), ("Casos", 9, "n", "C"), ("Parecido (1 = igual, 0 = nada)", 13, "d", "C"), ("Probabilidad de verlo por puro azar", 14, "%", "C"), ("Resultado", 24, "", "C")],
        (list(x) for x in c.sort_values([0, 4], ascending=[False, False]).itertuples(index=False)))
    L.cerrar("Todo cruzado: producto, marca, empresa y departamento", [
        "Junta los otros libros. El detalle de cada cifra está en ellos.",
        "'Lectura' compara cada tipo con el del medio: 'se mira mucho' es estar en la mitad de arriba en vistas de TikTok, y 'crece más' es estar en la mitad de arriba en cambio de importación. Es una regla nuestra, no una predicción de ventas.",
        "Vistas no son ventas, y la importación es solo la declarada. Un salto puede ser más compra, más declaración o un embarque grande: por eso está el cambio en kilos al lado.",
        "Mirando todos los tipos a la vez, lo que se ve en TikTok y lo que sube en la aduana coinciden poco. La hoja 'Coinciden o no' dice qué fuentes se dan la razón. No uses una sola para decidir.",
        "Cada fuente clasifica a su manera, así que un tipo no abarca exactamente lo mismo en todas. En consolas, el precio incluye juegos; en relojes, la aduana no cuenta los inteligentes; en cámaras, las tiendas de la calle incluyen electrónica y audio; en motos y autos no hay tiendas en línea que los vendan entre las leídas, y las cuentas de TikTok de autos se eligieron buscando eléctricos. Los proveedores de autos no se pudieron separar por motor: sale el mismo número en los dos.",
        f"'Celulares que harían falta' no es importación: es la gente que usa celular dividida entre los años que dura un equipo, un supuesto nuestro. Lo que la aduana registró como celular inteligente equivale a unas {registrado / 1000:.0f} mil unidades en 2026, repartidas en todo el país.",
        "'Negocios, estimado' sale del censo y de un supuesto de 1,7 personas por negocio, y cuenta a la gente donde vive. No es un conteo.",
        "'A precio de hoy' multiplica lo vendido desde que abrió cada tienda por el precio actual, sin lo agotado. No es lo que facturaron.",
        "El cambio de precio compara el mismo producto en el último mes completo y un año antes. En audio, herramientas y muebles sale casi todo de Multicenter: muestra lo que hizo esa cadena, no el mercado entero.",
        "Las empresas se unen por página web, cuenta de red social o nombre propio igual. Los nombres muy comunes no se unen, así que faltan parejas. 'Nombres que se juntaron' deja revisar cada una.",
        "El mapa y las tiendas de Uyustus y Eloy Salmón salen en parte de la misma fuente. Cuentan como una sola.",
        "'No la encontramos' no quiere decir que nadie traiga la marca. La búsqueda de representantes fue a fondo solo en tecnología y seguridad.",
        "No se pudo comparar el precio de TikTok con el de la tienda en línea: casi ningún video dice el modelo exacto."], (dolar, str(dia)[:10]))


# --- Libro 13: motos y autos eléctricos ---

def libro_vehiculos():
    """Aduana, unidades, vehículos registrados, censo, marcas, precios y videos. vehiculos.py hace las cuentas."""
    import vehiculos as V
    a = V.aduana().assign(m=lambda d: d["gestion"] * 100 + d["mes"])
    grupos = [g for g, _, _ in V.GRUPOS]
    meses = sorted(a["m"].unique())
    tramo = lambda i, j=None: a[a["m"].isin(meses[i:j])].groupby("grupo")[["usd", "kilos"]].sum().reindex(grupos).fillna(0)
    doce, antes, tres, tres_a = tramo(-12), tramo(-24, -12), tramo(-3), tramo(-15, -12)
    k = V.peso()
    k = k[k["unidades"] >= 200].groupby("grupo")["kg"].agg(["min", "max", "last"])
    fin = f"{meses[-1] // 100}-{meses[-1] % 100:02d}"
    L = Libro("13_Motos_y_autos_electricos.xlsx")
    un = lambda kilos, kg: kilos / kg if pd.notna(kg) else None
    n = len(grupos) + 1
    L.hoja("Cuánto entra", "Lo que se importó de cada tipo en un año, cuánto cambió y cuántas unidades serían. Empieza por aquí.",
        [("Tipo", 34, "", "C"), (f"12 meses hasta {fin} (USD)", 15, "n", "L"), ("12 meses anteriores (USD)", 15, "n", "L"), ("Cambio", 9, "%", "C"), ("Cambio en kilos", 9, "%", "C"), ("Últimos 3 meses contra los mismos del año pasado", 13, "%", "C"), ("Kilos, 12 meses", 13, "n", "L"),
         ("Kilos por unidad", 10, "n", "C"), ("Unidades, 12 meses", 12, "n", "S"), ("Unidades, mínimo", 11, "n", "S"), ("Unidades, máximo", 11, "n", "S"), ("Unidades, 12 meses anteriores", 12, "n", "S"), ("Valor en frontera por unidad (USD)", 13, "n", "S"), ("Parte del dinero gastado en importar autos", 13, "%", "C")],
        ([g, d.usd, b.usd, ("=B{r}/C{r}-1", d.usd / b.usd - 1) if b.usd else None, d.kilos / b.kilos - 1 if b.kilos else None, t.usd / ta.usd - 1 if ta.usd else None, d.kilos, w["last"], *([("=G{r}/H{r}", d.kilos / w["last"]), d.kilos / w["max"] * .85, d.kilos / w["min"] * 1.05, b.kilos / w["last"], ("=B{r}/I{r}", d.usd / (d.kilos / w["last"]))] if pd.notna(w["last"]) else [None] * 5),
          (f'=B{{r}}/SUMIF(A$2:A${n},"Autos*",B$2:B${n})', d.usd / doce[doce.index.str.startswith("Autos")]["usd"].sum()) if g.startswith("Autos") else None]
         for g, d, b, t, ta, w in zip(grupos, doce.itertuples(), antes.itertuples(), tres.itertuples(), tres_a.itertuples(), k.reindex(grupos).to_dict("records"))))

    p = a[a["gestion"] >= 2023].pivot_table(index="m", columns="grupo", values="usd", aggfunc="sum").reindex(columns=grupos).fillna(0)
    q = a[a["gestion"] >= 2023].pivot_table(index="m", columns="grupo", values="kilos", aggfunc="sum").reindex(columns=grupos).fillna(0)
    autos = [i for i, g in enumerate(grupos) if g.startswith("Autos")]
    suma = "+".join(f"{letra(1 + i)}{{r}}" for i in autos)
    enchufe = "+".join(f"{letra(1 + i)}{{r}}" for i in autos if "gasolina" not in grupos[i])
    L.hoja("Mes a mes", "Dólares importados cada mes desde 2023, con el gráfico al costado.",
        [("Mes", 10, "", "L"), *[(f"{g} (USD)", 14, "n", "L") for g in grupos], ("Eléctricos e híbridos, parte de los autos", 13, "%", "C"), ("Motos a combustión, unidades", 12, "n", "S"), ("Autos eléctricos, unidades", 12, "n", "S")],
        ([f"{m // 100}-{m % 100:02d}", *r, (f"=({enchufe})/({suma})", sum(r[i] for i in autos if "gasolina" not in grupos[i]) / sum(r[i] for i in autos)), q.at[m, "Motos a combustión"] / k.at["Motos a combustión", "last"], q.at[m, "Autos eléctricos"] / k.at["Autos eléctricos", "last"]] for m, r in zip(p.index, p.values.tolist())))
    h, c = L.w.get_worksheet_by_name("Mes a mes"), L.w.add_chart({"type": "line"})
    for g, color in (("Autos eléctricos", "#257DE0"), ("Autos híbridos enchufables", "#F47230"), ("Autos híbridos sin enchufe", "#00B894")):
        i = 1 + grupos.index(g)
        c.add_series({"name": g, "categories": ["Mes a mes", 1, 0, len(p), 0], "values": ["Mes a mes", 1, i, len(p), i], "line": {"color": color, "width": 2.25}})
    c.set_title({"name": "Autos eléctricos e híbridos importados cada mes, millones de dólares", "name_font": {"size": 12, "name": "Arial"}, "overlay": False})
    c.set_y_axis({"num_format": "0,,", "major_gridlines": {"visible": True, "line": {"color": "#E5E5E5"}}, "line": {"none": True}})
    c.set_x_axis({"num_font": {"rotation": -45, "size": 8}, "interval_unit": 3})
    c.set_legend({"position": "bottom"}), c.set_size({"width": 760, "height": 380})
    h.insert_chart(1, len(grupos) + 5, c)

    o = a[a["m"].isin(meses[-24:])].assign(u=lambda d: d["m"].isin(meses[-12:]))
    o = o.pivot_table(index=["grupo", "pais"], columns="u", values="usd", aggfunc="sum").reindex(columns=[False, True]).fillna(0).join(o[o["u"]].groupby(["grupo", "pais"])["kilos"].sum())
    o["parte"] = o[True] / o.groupby(level=0)[True].transform("sum")
    o = o[o[True] > 0].reset_index().assign(z=lambda d: d["grupo"].map(grupos.index)).sort_values(["z", True], ascending=[True, False])
    L.hoja("De dónde vienen", "País de origen de cada tipo.",
        [("Tipo", 34, "", "C"), ("País de origen", 24, "", "L"), (f"12 meses hasta {fin} (USD)", 15, "n", "L"), ("Parte", 9, "%", "C"), ("12 meses anteriores (USD)", 15, "n", "L"), ("Cambio", 9, "%", "C"), ("Kilos", 12, "n", "L")],
        ([r["grupo"], r["pais"].title(), r[True], r["parte"], r[False], ("=C{r}/E{r}-1", r[True] / r[False] - 1) if r[False] else None, r["kilos"]] for r in o.to_dict("records")), 2)
    o = a[a["m"].isin(meses[-12:])].groupby(["grupo", "aduana"])[["usd", "kilos"]].sum().reset_index()
    o = o[o["usd"] > 0].assign(z=lambda d: d["grupo"].map(grupos.index), parte=lambda d: d["usd"] / d.groupby("grupo")["usd"].transform("sum")).sort_values(["z", "usd"], ascending=[True, False])
    L.hoja("Por dónde entran", "Aduana donde se nacionalizó cada tipo.",
        [("Tipo", 34, "", "C"), ("Aduana", 34, "", "L"), (f"12 meses hasta {fin} (USD)", 15, "n", "L"), ("Parte", 9, "%", "C"), ("Kilos", 12, "n", "L")], ([r.grupo, r.aduana, r.usd, r.parte, r.kilos] for r in o.itertuples()), 2)

    r, hog = V.registrados(), V.hogares()
    m = r[r["clase"] == "moto"].pivot_table(index=["departamento", "municipio"], columns="anio", values="n", aggfunc="sum").reset_index()
    for x in (m, hog):
        x["k"] = x["departamento"] + "|" + x["municipio"].map(buscador.normal)
    dep = m.groupby("departamento")[[2015, 2020, 2024, 2025]].sum().join(hog.groupby("departamento")[["hogares", "con_moto"]].sum()).sort_values(2025, ascending=False)
    L.hoja("Motos por departamento", "Motos con placa contra hogares que dijeron tener moto en el censo.",
        [("Departamento", 18, "", "L"), ("Motos con placa, 2015", 12, "n", "L"), ("2020", 12, "n", "L"), ("2024", 12, "n", "L"), ("2025", 12, "n", "L"), ("Aumento en 2025", 11, "n", "C"), ("Cambio desde 2020", 10, "%", "C"), ("Hogares, censo 2024", 12, "n", "L"), ("Hogares con moto", 12, "n", "L"), ("Parte de los hogares con moto", 11, "%", "C"), ("Motos con placa por hogar con moto, 2024", 13, "d", "C"), ("Hogares con moto que no alcanzan a tener una con placa del departamento", 17, "n", "S")],
        ([i, x[2015], x[2020], x[2024], x[2025], ("=E{r}-D{r}", x[2025] - x[2024]), ("=E{r}/C{r}-1", x[2025] / x[2020] - 1), x["hogares"], x["con_moto"], ("=I{r}/H{r}", x["con_moto"] / x["hogares"]), ("=D{r}/I{r}", x[2024] / x["con_moto"]), ("=MAX(0,I{r}-D{r})", max(0, x["con_moto"] - x[2024]))] for i, x in zip(dep.index, dep.to_dict("records"))))
    total, e = r[r["clase"] == "moto"].groupby("anio")["n"].sum(), a[a["grupo"] == "Motos a combustión"].groupby("gestion")["kilos"].sum()
    kg = float(k.at["Motos a combustión", "last"])
    L.hoja("Motos, entran y con placa", "Motos importadas cada año contra las que se sumaron al registro.",
        [("Año", 8, "", "L"), ("Kilos importados", 14, "n", "L"), ("Motos importadas", 12, "n", "S"), ("Motos con placa al cierre del año", 14, "n", "L"), ("Motos que se sumaron al registro", 14, "n", "C"), ("Sumadas al registro por cada 100 importadas", 14, "n", "S")],
        ([str(y), e[y], (f"=B{{r}}/{kg!r}", e[y] / kg), total[y], total[y] - total[y - 1], ("=E{r}/C{r}*100", (total[y] - total[y - 1]) / (e[y] / kg) * 100)] for y in range(2015, 2026)))
    mm = hog.merge(m.drop(columns=["departamento", "municipio"]), on="k", how="left").sort_values(2025, ascending=False, na_position="last")
    L.hoja("Motos por municipio", "Lo mismo por municipio. Mucha gente saca la placa en otro municipio: sirve para ver dónde se registran y dónde viven.",
        [("Municipio", 30, "", "L"), ("Departamento", 14, "", "L"), ("Motos con placa, 2020", 12, "n", "L"), ("2024", 12, "n", "L"), ("2025", 12, "n", "L"), ("Aumento en 2025", 11, "n", "C"), ("Hogares, censo 2024", 12, "n", "L"), ("Hogares con moto", 12, "n", "L"), ("Parte de los hogares con moto", 11, "%", "C"), ("Motos con placa por hogar con moto, 2024", 13, "d", "C")],
        ([x["municipio"], x["departamento"], x.get(2020), x.get(2024), x.get(2025), ("=E{r}-D{r}", x[2025] - x[2024]) if x[2025] == x[2025] else None, x["hogares"], x["con_moto"], ("=H{r}/G{r}", x["con_moto"] / x["hogares"]), ("=D{r}/H{r}", x[2024] / x["con_moto"]) if x[2024] == x[2024] and x["con_moto"] else None] for x in mm.to_dict("records")))

    b = pd.read_csv(AQUI / "vehiculos_marcas.csv")
    L.hoja("Marcas y quién las trae", "Qué empresa importa, ensambla o representa cada marca, con la frase que lo prueba.",
        [("Qué", 16, "", "L"), ("Marca", 20, "", "L"), ("País de la marca", 16, "", "S"), ("Empresa en Bolivia", 34, "", "L"), ("Ciudad", 20, "", "L"), ("¿Ensambla aquí?", 10, "", "L"), ("Tipo", 14, "", "L"), ("Página", 30, "", "L"), ("Fecha del dato", 12, "", "L"), ("Lo que dice la fuente", 70, "", "L"), ("Ojo", 40, "", "S"), ("Fuente", 9, "u", "L"), *(cruce.OTRAS[k] for k in ("en", "seguidores", "trae"))],
        ([x.que, x.marca, x.pais_marca, x.empresa_boliviana, x.ciudad, x.ensambla_aqui, x.tipo, x.sitio, str(x.fecha_dato) if pd.notna(x.fecha_dato) else None, x.prueba, x.nota, enlace(x.url), *cruce.otras(cruce.buscar(nombre=re.sub(r" \(.*", "", str(x.empresa_boliviana)).split(" / ")[0]), ["Proveedor de afuera"], "en", "seguidores", "trae")] for x in b.itertuples()), 2)
    pr = pd.read_csv(AQUI / "vehiculos_precios.csv")
    _, dolar, dia = buscador.cargar()
    L.hoja("Precios", "Precios publicados en Bolivia, por modelo.",
        [("Qué", 16, "", "L"), ("Marca", 18, "", "L"), ("Modelo", 34, "", "L"), ("Tipo", 18, "", "L"), ("Cilindrada (cc)", 10, "n", "L"), ("Autonomía (km)", 10, "n", "L"), ("Condición", 10, "", "L"), ("Precio publicado", 12, "n", "L"), ("Moneda", 8, "", "L"), ("Precio en Bs", 12, "n", "C"), ("Vendedor", 30, "", "L"), ("Ciudad", 16, "", "L"), ("Fecha del dato", 12, "", "L"), ("Lo que dice la fuente", 60, "", "L"), ("Ojo", 40, "", "S"), ("Fuente", 9, "u", "L")],
        ([x.que, x.marca, x.modelo, x.tipo, x.cilindrada_cc, x.autonomia_km, x.condicion, x.precio, x.moneda, ('=IF(I{r}="USD",H{r}*dolar,H{r})', x.precio * (dolar if x.moneda == "USD" else 1)), x.vendedor, x.ciudad, str(x.fecha_dato) if pd.notna(x.fecha_dato) else None, x.prueba, x.nota, enlace(x.url)] for x in pr.itertuples()), 3)
    v = pd.read_excel(LIBROS / "11_TikTok.xlsx", sheet_name="Videos")
    ru = pd.read_csv(AQUI / "tiktok_cuentas.csv").set_index("cuenta")["rubro"]
    v = v[v["Cuenta"].str.lstrip("@").map(ru).fillna("").str.contains("moto|autos electricos")]
    # menos de 5.000 Bs no es el precio de una moto: es un descuento, una cuota o el modelo
    v["Precio que dice (Bs)"] = v["Precio que dice (Bs)"].where(v["Precio que dice (Bs)"] >= 5000)
    ids = load_enlaces(LIBROS / "11_TikTok.xlsx", "Videos", "Ver")
    L.hoja("Videos de TikTok", "Lo que muestran las tiendas de motos y autos, del más visto al menos visto.",
        [("Tienda", 28, "", "L"), ("Lo que dice", 80, "", "L"), ("Ciudad", 16, "", "L"), ("Publicado", 11, "f", "L"), ("Vistas", 11, "n", "L"), ("Contra lo normal de la tienda (1 = igual)", 13, "d", "C"), ("Guardados", 10, "n", "L"), ("Precio que dice (Bs)", 11, "d", "L"), ("¿Publicidad pagada?", 12, "", "S"), ("Ver", 8, "u", "L")],
        ([x["Tienda"], x["Lo que dice"], x["Ciudad"], x["Publicado"], x["Vistas"], x["Contra lo normal de la tienda (1 = igual)"], x["Guardados"], x["Precio que dice (Bs)"], x["¿Publicidad pagada?"], enlace(ids.get(i))] for i, x in zip(v.index, v.to_dict("records"))))
    f = pd.read_csv(AQUI / "vehiculos_hechos.csv")
    L.hoja("Qué se sabe", "Leyes, impuestos, carga, combustible, ventas y registros, cada uno con su fuente.",
        [("Qué", 16, "", "L"), ("Tema", 30, "", "L"), ("Dato", 70, "", "L"), ("Cifra", 14, "", "L"), ("Unidad", 16, "", "L"), ("Lugar", 18, "", "L"), ("Fecha del dato", 12, "", "L"), ("Lo que dice la fuente", 70, "", "L"), ("Ojo", 40, "", "S"), ("Fuente", 9, "u", "L")],
        ([x.que, x.tema, x.dato, str(x.cifra) if pd.notna(x.cifra) else None, x.unidad, x.lugar, str(x.fecha_dato) if pd.notna(x.fecha_dato) else None, x.prueba, x.nota, enlace(x.url)] for x in f.itertuples()), 2)
    L.cerrar("Motos y autos eléctricos en Bolivia", [
        "Importación: base del INE, valor en frontera, hasta " + fin + ". Es lo declarado: no incluye lo que entra sin papeles.",
        "La aduana publica kilos, no unidades. Las unidades son un cálculo: kilos divididos entre el peso por unidad que declaran los países que venden a Bolivia, según la ONU. El mínimo y el máximo usan el peso más alto y el más bajo entre años, con 5% de margen hacia arriba y 15% hacia abajo. El margen de abajo es más ancho porque el INE no dice si sus kilos incluyen el embalaje, y los de la ONU no lo incluyen. El 15% es supuesto nuestro.",
        "En híbridos sin enchufe, camionetas y motos eléctricas no hay suficientes unidades declaradas para calcularlas, así que quedan vacías donde falta.",
        "Vehículos con placa: INE con datos del registro municipal (RUAT), hasta 2025. No separa eléctricos de gasolina.",
        "'Hogares con moto que no alcanzan' compara el censo de 2024 con las placas del mismo departamento. Puede ser moto sin papeles, pero también placa sacada en otro departamento: no llames contrabando a esa diferencia.",
        "En 'Motos, entran y con placa', las motos importadas usan el mismo peso por moto para todos los años. Las que no se suman pueden estar sin vender, sin placa o reemplazando a otras dadas de baja.",
        "Marcas, precios y hechos se leyeron de páginas públicas, cada uno con su enlace. Son lo que encontramos, no una lista completa.",
        "Autos eléctricos: la prensa publicó USD 15,4 millones para 2025 porque contó una sola partida del arancel. Aquí están las dos, con y sin tracción en las cuatro ruedas.",
        "Vistas de TikTok no son ventas."], (dolar, str(dia)[:10]))


def libro_canales():
    """Por dónde les llega el cliente a los mayoristas y por dónde cierran la venta."""
    s, fu = pd.read_csv(AQUI / "canales_supuestos.csv"), pd.read_csv(AQUI / "canales_fuentes.csv")
    pag, tk, m = canales.tabla(), canales.tiktok_destino(), canales.mayoristas()
    pm, tm = pag[pag["mayorista"]], tk[tk["mayorista"]]
    fi, em, po, co = canales.fijados(), canales.empleos(), pd.read_csv(AQUI / "canales_portadas.csv"), pd.read_csv(AQUI / "canales_comentarios.csv")
    ev = pd.read_csv(AQUI / "canales_evidencia.csv", dtype=str, keep_default_na=False).sort_values("fecha", ascending=False)
    fijas = fi[fi["fijo"]].groupby("cuenta").agg(mayorista=("mayorista", "first"), ubica=("ubica", "any"), llegar=("llegar", "any"))
    pct = lambda x: f"{x:.0%}"
    datos = {k: pct(tm[k].mean()) for k in canales.DESTINO} | {"seguidores": f"{tm['seguidores'].median():,.0f}".replace(",", "."), "pagina_whatsapp": pct(pm["whatsapp"].mean()), "fija": pct(fijas.loc[fijas["mayorista"], "ubica"].mean()),
        "e_calle": (em["puesto"] == "Visita al cliente").sum(), "e_redes": (em["puesto"] == "Redes, chat o página").sum()}
    tipos, redes, n = list(dict.fromkeys(s["tipo"])), ["TikTok", "Facebook", "Instagram"], len(s) + 1
    # reparto entre las tres redes: cinco formas de mirarlo; la del medio es su promedio
    pres, alc, uso = [float(pm[x.lower()].mean()) for x in redes], [10.2, 7.4, 2.6], [.52, .69, .17]
    parte = lambda v: [x / sum(v) for x in v]
    reac, ropa = [.42, .50, .09], [.19, .26, .14]
    lentes = list(zip(parte([a * b for a, b in zip(pres, alc)]), parte([a * b for a, b in zip(pres, uso)]), parte(alc), parte(reac), parte(ropa)))
    red = {x: (min(v), sum(v) / len(v), max(v)) for x, v in zip(redes, lentes)}
    val = {(r.papel, r.canal, r.tipo): (r.bajo / 100, r.medio / 100, r.alto / 100) for r in s.itertuples()}
    L = Libro("14_Canales_de_mayoristas.xlsx")
    filas = []
    for papel in ("Trae al cliente", "Cierra la venta"):
        cs = list(dict.fromkeys(s.loc[s["papel"] == papel, "canal"]))
        for c in [y for x in cs for y in (redes if x == "Redes sociales" else [x])]:
            base, i = ("Redes sociales", redes.index(c) + 2) if c in redes else (c, None)
            por_tipo = [val[papel, base, t][1] * (red[c][1] if i else 1) for t in tipos]
            col = lambda q: f"SUMPRODUCT((Supuestos!$B$2:$B${n}=A{{r}})*(Supuestos!$C$2:$C${n}=\"{base}\")*Supuestos!${q}$2:${q}${n}*Supuestos!$G$2:$G${n})"
            por = lambda q: f"*'Entre redes'!{q}{i}" if i else ""
            filas.append((papel, c, *[("=" + col(q) + por(w), sum(val[papel, base, t][j] for t in tipos) / 3 * (red[c][j] if i else 1)) for j, (q, w) in enumerate((("D", "G"), ("H", "H"), ("F", "I")))],
                          *[(f"=SUMIFS(Supuestos!$H$2:$H${n},Supuestos!$A$2:$A${n},{x}$1,Supuestos!$B$2:$B${n},$A{{r}},Supuestos!$C$2:$C${n},\"{base}\"){por('H')}", v) for x, v in zip("FGH", por_tipo)]))
    filas = sorted(filas, key=lambda f: (f[0] != "Trae al cliente", -f[3][1]))
    L.hoja("Estimación", "SUPUESTO NUESTRO, NO UNA MEDICIÓN. De cada 100 ventas de un mayorista, cuántas empezarían y cuántas se cerrarían en cada canal, con mínimo y máximo.",
           [("Qué hace el canal", 18, "", "S"), ("Canal", 44, "", "S"), ("Mínimo", 10, "%", "S"), ("Estimado", 10, "%", "S"), ("Máximo", 10, "%", "S"), *[(t, 17, "%", "S") for t in tipos]], filas, 2)
    h, corte = L.w.get_worksheet_by_name("Estimación"), sum(f[0] == "Trae al cliente" for f in filas)
    tinta = {"name": "Arial", "size": 10, "color": "#333333"}
    for titulo, a, b, y in (("Quién trae al cliente", 1, corte, 0), ("Dónde se cierra la venta", corte + 1, len(filas), 330)):
        g = L.w.add_chart({"type": "bar"})
        g.add_series({"categories": ["Estimación", a, 1, b, 1], "values": ["Estimación", a, 3, b, 3], "fill": {"color": "#2A78D6"}, "gap": 60, "data_labels": {"value": True, "font": tinta}})
        g.set_title({"name": titulo, "name_font": {**tinta, "size": 12, "bold": True}, "overlay": False})
        g.set_legend({"none": True}), g.set_y_axis({"reverse": True, "num_font": tinta, "line": {"color": "#BBBBBB"}, "major_tick_mark": "none"}), g.set_x_axis({"visible": False, "major_gridlines": {"visible": False}})
        g.set_size({"width": 620, "height": 320})
        h.insert_chart(1, 9, g, {"y_offset": y})
    L.hoja("Supuestos", "Los porcentajes de los que sale la estimación. Cambia mínimo, medio o máximo y todo se recalcula.",
           [("Tipo de mayorista", 32, "", "S"), ("Qué hace el canal", 17, "", "S"), ("Canal", 42, "", "S"), ("Mínimo", 9, "%", "S"), ("Medio", 9, "%", "S"), ("Máximo", 9, "%", "S"), ("Peso del tipo", 9, "%", "S"), ("Medio llevado a 100%", 11, "%", "S"), ("En qué se apoya", 100, "", "S")],
           [(r.tipo, r.papel, r.canal, r.bajo / 100, r.medio / 100, r.alto / 100, (f"=INDEX(Pesos!$B$2:$B$4,MATCH(A{{r}},Pesos!$A$2:$A$4,0))/SUM(Pesos!$B$2:$B$4)", 1 / 3),
             (f"=E{{r}}/SUMIFS($E$2:$E${n},$A$2:$A${n},A{{r}},$B$2:$B${n},B{{r}})", r.medio / 100), r.motivo.format(**datos)) for r in s.itertuples()], 3)
    L.hoja("Pesos", "Cuánto cuenta cada tipo de mayorista en el total. Van iguales porque nadie publica cuánto vende cada uno.",
           [("Tipo de mayorista", 36, "", "S"), ("Peso", 10, "n", "S"), ("Qué vende", 90, "", "S")],
           [(t, 1, x) for t, x in zip(tipos, ("Ropa, juguetes, belleza, bazar, hogar y celulares: la Uyustus, la Eloy Salmón, las importadoras de Santa Cruz", "Alimentos, bebidas, limpieza y farmacia para tiendas de barrio y mercados", "Computación, seguridad, repuestos, herramientas y materiales para talleres, instaladores y empresas"))])
    L.hoja("Entre redes", "Cómo se reparte entre TikTok, Facebook e Instagram lo que traen las redes, visto de cinco formas.",
           [("Red", 12, "", "L"), ("Mayoristas con página que la enlazan", 16, "%", "C"), ("Personas que alcanza en Bolivia (millones)", 16, "d", "L"), ("Gente que dice usarla", 12, "%", "L"),
            ("Presencia por alcance", 12, "%", "C"), ("Presencia por uso", 12, "%", "C"), ("Mínimo", 9, "%", "S"), ("Estimado", 9, "%", "S"), ("Máximo", 9, "%", "S"), ("Solo alcance", 10, "%", "C"),
            ("Reacciones que logran 29 marcas grandes", 14, "%", "L"), ("Solo reacciones", 11, "%", "C"), ("Tiendas de ropa de Sucre que la usan", 14, "%", "L"), ("Solo uso de tiendas", 11, "%", "C")],
           [(x, pres[i], alc[i], uso[i], ("=B{r}*C{r}/SUMPRODUCT($B$2:$B$4,$C$2:$C$4)", v[0]), ("=B{r}*D{r}/SUMPRODUCT($B$2:$B$4,$D$2:$D$4)", v[1]), ("=MIN(E{r},F{r},J{r},L{r},N{r})", min(v)), ("=AVERAGE(E{r},F{r},J{r},L{r},N{r})", sum(v) / len(v)),
             ("=MAX(E{r},F{r},J{r},L{r},N{r})", max(v)), ("=C{r}/SUM($C$2:$C$4)", v[2]), reac[i], ("=K{r}/SUM($K$2:$K$4)", v[3]), ropa[i], ("=M{r}/SUM($M$2:$M$4)", v[4])) for i, (x, v) in enumerate(zip(redes, lentes))])
    # Solo tiendas en línea contra tiendas en línea: las demás páginas de mayoristas entraron por su nombre, y muchas no venden ahí
    vende = pag[pag["sitio"].isin([r["sitio"] for g, r in cruce.grupos() if any(p["fuente"] == "Tienda en línea" for p in g)])]

    def compara(a, b):
        from scipy.stats import fisher_exact
        p = fisher_exact([[a.sum(), len(a) - a.sum()], [b.sum(), len(b) - b.sum()]])[1]
        return a.mean(), b.mean(), len(a), len(b), "No parece" if p < .05 / 19 else "Dudoso" if p < .05 else "Sí, puede ser"       # 19 comparaciones a la vez
    nombres = dict(local="Dirección o sucursal", whatsapp="WhatsApp", facebook="Facebook", instagram="Instagram", tiktok="TikTok", youtube="YouTube", linkedin="LinkedIn", telefono="Teléfono con enlace", carrito="Carrito de compras",
                   anuncios_meta="Código de anuncios de Facebook e Instagram", anuncios_google="Código de anuncios de Google", anuncios_tiktok="Código de anuncios de TikTok")
    destino = dict(local="Dirección del local", contacto="Pide que escriban o llamen", whatsapp="Nombra WhatsApp", envios="Ofrece envíos", vivo="Muestra sus en vivo")
    L.hoja("Qué se ve", "Lo que muestran los mayoristas en su página y en sus videos de TikTok, comparado con las demás tiendas.",
           [("Dónde se miró", 28, "", "L"), ("Qué aparece", 44, "", "L"), ("Mayoristas", 12, "%", "C"), ("Las demás", 12, "%", "C"), ("Mayoristas mirados", 12, "n", "C"), ("Las demás, miradas", 12, "n", "C"), ("¿La diferencia puede ser casualidad?", 30, "", "C")],
           [("Portada de su tienda en línea", t, *compara(vende.loc[vende["mayorista"], k], vende.loc[~vende["mayorista"], k])) for k, t in nombres.items()]
           + [("Videos de TikTok", t, *compara(tm[k], tk.loc[~tk["mayorista"], k])) for k, t in destino.items()]
           + [("Videos que deja fijos arriba", t, *compara(a[k], b[k])) for a, b in [(fijas[fijas["mayorista"]], fijas[~fijas["mayorista"]])] for k, t in (("ubica", "Al menos uno da su dirección"), ("llegar", "Al menos uno explica cómo llegar"))]
           + [("Portadas de sus videos, vistas una por una", t, (po[k] > 0).mean(), None, len(po), None, None) for k, t in (("tienda", "Se ve la tienda o el depósito"), ("direccion", "Muestra la ubicación o cómo llegar"), ("precio", "Precio escrito"), ("telefono", "Teléfono o WhatsApp"), ("envio", "Envíos o pedidos embalados"))], 2)
    pide = dict(pide_precio="Pide precio", pide_direccion="Pide la dirección", pide_numero_whatsapp="Pide número o WhatsApp", pregunta_mayor_minimo="Pregunta por venta al por mayor", ya_compro_o_fue="Ya compró o fue", desconfianza_estafa="Desconfía o cuenta una estafa")
    co = co.sort_values("comentarios_leidos", ascending=False)
    L.hoja("Comentarios", "Qué pide la gente en los comentarios de videos de YouTube sobre comprar en Bolivia: cuántos comentarios de cada tipo.",
           [("Video", 60, "", "L"), ("Qué es", 40, "", "C"), ("Lugar", 20, "", "C"), ("Comentarios leídos", 12, "n", "L"), *[(x, 12, "n", "C") for x in pide.values()], ("Enlace", 10, "", "L")],
           [(r.titulo, r.grupo[0].upper() + r.grupo[1:], r.zona, r.comentarios_leidos, *[getattr(r, k) for k in pide], enlace(r.url)) for r in co.itertuples()])
    L.hoja("Empleos", "A quién buscan las empresas para vender, según los avisos de empleo abiertos hoy.",
           [("Dónde trabaja", 36, "", "C"), ("Avisos", 10, "n", "C"), ("Trabajito", 10, "n", "L"), ("Trabajópolis", 12, "n", "L"), ("Ejemplos", 100, "", "L")],
           [(x, ("=C{r}+D{r}", len(g)), int((g["fuente"] == "Trabajito").sum()), int((g["fuente"] == "Trabajópolis").sum()), ", ".join(g["cargo"].str.lower().drop_duplicates().head(5))) for x, g in sorted(em.groupby("puesto"), key=lambda y: -len(y[1]))])
    L.hoja("Prensa y tesis", "Lo que cuentan comerciantes, expertos y encuestas sobre cada canal. Casi todos son minoristas.",
           [("Fecha", 11, "", "L"), ("Fuente", 26, "", "L"), ("Lugar", 24, "", "L"), ("De quién habla", 26, "", "C"), ("Canal", 22, "", "C"), ("Qué hace el canal", 16, "", "C"), ("Qué dice", 80, "", "L"), ("Cifra", 34, "", "L"), ("Quién lo dice", 36, "", "L"), ("Cuidado", 50, "", "L"), ("Enlace", 10, "", "L")],
           [(r.fecha, r.fuente, r.lugar, r.de_quien, r.canal, r.papel, r.que_dice, r.cifra, r.quien, r.cuidado, enlace(r.url)) for r in ev.itertuples()])
    si = lambda x: "Sí" if x else None
    m = m.assign(n=m[["local", "whatsapp", "facebook", "instagram", "tiktok", "pagina"]].sum(axis=1)).sort_values(["n", "seguidores", "empresa"], ascending=[False, False, True])
    L.hoja("Mayoristas", "Cada mayorista, importadora o distribuidora que se reconoce, y en qué canales se la vio.",
           [("Empresa", 42, "", "L"), ("Tipo", 34, "", "C"), ("Ciudad", 20, "", "L"), ("Canales donde se la vio", 11, "n", "C"), ("Local", 8, "", "L"), ("WhatsApp", 10, "", "L"), ("Facebook", 10, "", "L"), ("Instagram", 10, "", "L"), ("TikTok", 8, "", "L"),
            ("Página", 8, "", "L"), ("Carrito", 8, "", "L"), ("Código de anuncios", 10, "", "L"), ("Seguidores en TikTok", 12, "n", "L"), ("Vistas de su video del medio", 12, "n", "C"), ("Se reconoce por", 30, "", "C"), ("Su página", 30, "", "L"), ("Su TikTok", 26, "", "L")],
           [(r.empresa, r.tipo, r.ciudad, r.n, *[si(x) for x in (r.local, r.whatsapp, r.facebook, r.instagram, r.tiktok, r.pagina, r.carrito, r.anuncios)], r.seguidores, r.vistas, r.por, enlace(f"https://{r.sitio}") if r.sitio else None,
             enlace(f"https://www.tiktok.com/@{r.cuenta}") if r.cuenta else None) for r in m.itertuples()])
    L.hoja("Fuentes", "De dónde sale cada cifra de afuera, con su cuidado.",
           [("Qué mide", 58, "", "L"), ("Valor", 52, "", "L"), ("Fecha", 24, "", "L"), ("De quiénes", 44, "", "L"), ("Para qué se usó", 30, "", "L"), ("Cuidado", 60, "", "L"), ("Enlace", 12, "", "L")],
           [(r.que, r.valor, r.fecha, r.muestra, r.uso, r.cuidado, enlace(r.url)) for r in fu.itertuples()])
    L.cerrar("Canales de venta de los mayoristas", [
        "Nadie publica en Bolivia cuánto vende un mayorista por cada canal. Las hojas Estimación y Supuestos son una estimación propia, apoyada en lo que se ve y en datos de afuera. Se contrastó con prensa, tesis, comentarios, avisos de empleo y las portadas de sus videos; ninguna de esas pistas mide ventas, solo dice hacia dónde ajustar.",
        "La estimación se mueve bastante según lo que se suponga: TikTok trae entre 17% y 51% de lo que traen las redes según cómo se lo mire. Si cada tipo pesara por la cantidad de mayoristas que vimos en vez de pesar igual, el vendedor que visita bajaría de 27% a 22% y el cliente fijo que vuelve subiría a 44%. Sirve para ordenar canales, no para citar un porcentaje.",
        "En 'Qué se ve', las portadas comparan solo tiendas en línea entre sí. 'Dudoso' es una diferencia que podría desaparecer con más tiendas: se hicieron 19 comparaciones a la vez y alguna sale por azar.",
        "Un canal puede traer al cliente y no cerrar la venta: el que ve el video en TikTok suele terminar comprando en el local o por WhatsApp. Por eso hay dos repartos de 100 y no se suman.",
        "Mínimo y máximo no suman 100: son los extremos de cada canal por separado.",
        "En Mayoristas, una celda vacía quiere decir que no se la vio ahí, no que no esté. El mapa del que salen muchas se arma con datos de Facebook, así que Facebook sale más alto de lo real en esa hoja.",
        f"La portada se leyó el {pag['momento'].max():%d-%m-%Y} en {len(pag)} páginas, {len(pm)} de ellas de mayoristas. Muchas son de tecnología, porque los mayoristas de la Uyustus casi no tienen página.",
        "El reparto entre TikTok, Facebook e Instagram es el mismo para los tres tipos y sale de páginas donde pesa la tecnología. En la importadora popular, TikTok debe estar más cerca de su máximo.",
        "Un video fijo es el que la tienda deja arriba de su perfil; se reconoce porque está primero siendo más viejo que los de abajo. Suma vistas por estar ahí, así que sus vistas no se comparan con las de los demás.",
        f"Las portadas se miraron a ojo: 9 por cuenta en las {len(po)} cuentas de mayoristas con más seguidores que TikTok dejó leer.",
        "Los comentarios son de YouTube: los de TikTok y Facebook no se dejan leer sin cuenta. Son una pista débil y no se usaron en la estimación: solo 31 videos son de comercio mayorista boliviano, muchos que comentan son turistas, y al revisar 98 etiquetas a ojo la regla acertó 64%. Se guardan conteos, sin nombres.",
        "Los avisos de empleo son de todo tipo de empresa formal; la importadora popular casi no contrata por esas páginas.",
        "El código de anuncios dice que la empresa mide o paga publicidad en esa red, no cuánto gasta."])


def libro_contrabando():
    """Tamaño, pruebas propias, comisos, precios al otro lado y qué cambia en los demás libros. contrabando.py hace las cuentas."""
    import contrabando as C
    lee = lambda x: pd.read_csv(AQUI / f"contrabando_{x}.csv", dtype=str, keep_default_na=False)
    num = lambda s: pd.to_numeric(s, errors="coerce")
    ac, xc = C.arancel_cero()
    pl = C.arancel_cero(2025)[0].set_index("grupo")
    serie_ac = pd.concat([C.arancel_cero(y, 1000)[0].assign(anio=y) for y in range(2019, 2026)] + [ac.assign(anio=2026)]).set_index(["anio", "grupo"])
    el = serie_ac.xs("electrónica", level="grupo")
    celu = duckdb.sql(f"select gestion, sum(fro) / 1e6 v from {C.INE} where nandina = '8517130000' and mes <= 10 group by 1").df().set_index("gestion")["v"]
    A, ex, et, pc, cb = ac.set_index("grupo"), C.exceso(ac), C.espejo_total(), C.placas(), C.combustibles()
    parecido = {y: C.arancel_contra_brecha(y) for y in (2023, 2024)}
    fr = C.frontera()
    co, es, pr, no = lee("comisos"), lee("estimaciones"), lee("productos"), lee("normas")
    cel = pd.read_csv(DATOS / "mercado" / "celulares_audifonos.csv").query("codigo == 851713 and anio == 2026").set_index("metodo")
    meses = duckdb.sql(f"select max(mes) from {C.INE} where gestion = 2026").fetchall()[0][0]
    legal = cel.at["registrado", "valor_cif_miles"] / 1000 * 12 / meses
    pide = [float(v) - legal for v in cel.at["demanda por usuarios", "millones_usd_cif"].split(" / ")]
    doce = lambda cod: duckdb.sql(f"select sum(fro) from {C.INE} where nandina like '{cod}%' and strftime(make_date(gestion, mes, 1), '%Y-%m') between '{ADUANA[0]}' and '{ADUANA[1]}'").fetchall()[0][0]
    cig = doce("2402") / 1e6
    pct = lambda x, d=0: f"{x:+.{d}%}".replace(".", ",")
    mil = lambda x: f"{x:,.0f}".replace(",", ".")
    v = pc.groupby(["que", "anio"])[["hogares", "placas", "falta"]].sum()
    autos = next(q for q in pc["que"].unique() if q.startswith("Autos"))
    d10 = cb[cb["mes"] <= 10].groupby("anio")[["diesel", "gasolina"]].sum()
    anual = co[(co["periodo"].str.startswith("anual")) & (co["producto"] == "todos")]
    serie = lambda que, uni=None: num(co[co["que_mide"].eq(que) & co["periodo"].str.startswith("anual")].drop_duplicates("anio").set_index("anio")["valor"])
    comiso, oper = serie("valor mercancia comisada, todas las entidades"), serie("operativos con comiso")
    comiso["2025"] = 580        # el cierre de la rendición de cuentas; la memoria estimaba 644
    vq, vb, rec = serie("vehiculos comisados (cantidad)"), serie("vehiculos comisados (valor)"), serie("recaudacion aduanera total")
    L = Libro("15_Contrabando.xlsx")

    # Nuestra suma: cada rubro con su base; lo que no tiene ninguna cifra queda afuera y se dice
    crece = (v.at[(autos, 2024), "hogares"] - v.at[(autos, 2012), "hogares"]) / 12
    suma = [("Alimentos envasados", 262, 524, 551, "Medio: encuesta del IBCE en cuatro ciudades, 2025. Máximo: CAINCO 2021. Mínimo: la mitad del medio, por si encuestar en mercados exagera."),
            ("Electrónica sin celulares", ex["electrónica"] / 1e6 * 12 / 9, 217, 576 - pide[1], "Mínimo: lo que apareció de más en la aduana al quitar el arancel, llevado a un año. Máximo: línea negra de CAINCO 2021 menos nuestros celulares. Medio: entre los dos."),
            ("Bebidas alcohólicas", 0, 191, 382, "Máximo: estudio de 2022 citado por la industria, que incluye lo adulterado y es a precio de venta. Medio: la mitad. Mínimo: cero, porque puede estar dentro de alimentos."),
            ("Celulares", *pide, "Los que harían falta según usuarios y años que dura un equipo, menos los que registra la aduana. A valor de frontera. Sale del libro 3 y de mercado.py."),
            ("Cosméticos, medicamentos y otros de Agemed", 81, 162, 162, "CAINCO 2021, sin método publicado. Mínimo: la mitad."),
            ("Autos sin placa", 6, 100, 500, f"Máximo: los 100 mil al año que dice la Cámara Automotor. Medio: 20 mil al año. Todos a USD 5.000. Los hogares con auto crecieron {mil(crece)} al año en total, contando los legales: es difícil que 100 mil sea lo habitual."),
            ("Limpieza del hogar", 55, 110, 110, "Encuesta del IBCE, 2025. Mínimo: la mitad."),
            ("Lubricantes", 35, 70, 70, "CAINCO 2021, sin método publicado. Mínimo: la mitad."),
            ("Cigarrillos", cig * .104 / .896, cig * .381 / .619, cig * .544 / .456, "Estudio con foto de cajetilla (Tobacco Control, 2026): 38,1% ilícito en tres ciudades, de 10,4% en La Paz y El Alto a 54,4% en Santa Cruz. Se aplica a lo que se importa legal, a valor de frontera."),
            ("Ropa, calzado, llantas, repuestos, juguetes y muebles", None, None, None, "NO HAY NINGUNA CIFRA CON MÉTODO. Queda fuera de la suma, así que el total está corto por este lado.")]
    n, tot = len(suma) + 1, [sum(x[i] or 0 for x in suma) for i in (1, 2, 3)]
    noc = duckdb.sql(f"select sum(fro) / 1e6 from {C.INE} where gestion = 2025 and nandina not like '27%'").fetchall()[0][0]

    # Precios al otro lado
    sup = {"bistek.com.br", "savegnago.com.br", "metro.pe", "farmacity.com"}
    fr = fr.assign(pais=fr["pais_v"].map({"AR": "Argentina", "PE": "Perú", "BR": "Brasil"}), tipo=fr["empresa_v"].isin(sup).map({True: "Supermercado y farmacia", False: "Electrónica y hogar"}))
    fr = fr.sort_values("parecido", ascending=False).drop_duplicates(["a", "empresa_v"]).sort_values("razon", ascending=False)
    rs = fr.groupby(["tipo", "pais"])["razon"].agg(["size", "median", lambda s: (s > 1.3).mean(), lambda s: (s < 1).mean()]).reset_index()
    rs.columns = ["tipo", "pais", "n", "med", "caro", "barato"]
    med = lambda t, p: next((r.med for r in rs.itertuples() if (r.tipo, r.pais) == (t, p) and r.n >= 20), None)
    dice = "; ".join(f"{r.tipo.lower()} contra {r.pais}, {pct(r.med - 1)} ({r.n} productos)" for r in rs.itertuples() if r.n >= 20)
    e24 = C.espejo(2024)
    zap = e24.loc["6404"]
    pob = 11_312_620
    L.hoja("Conclusiones", "Qué se puede afirmar, con cuánta confianza y qué lo contradice. Empieza por aquí.",
        [("Tema", 24, "", "C"), ("Conclusión", 78, "", "C"), ("Confianza", 12, "", "S"), ("En qué se apoya", 70, "", "C"), ("Qué la debilita", 70, "", "C")],
        [("Tamaño", f"Lo que se puede sumar da unos {mil(round(tot[1], -2))} millones de dólares al año, entre {mil(round(tot[0], -2))} y {mil(round(tot[2], -2))}, sin contar ropa, calzado, llantas ni juguetes.", "Baja", "Hoja Nuestra suma: cada rubro con su base, y se puede cambiar.", "Mezcla años (2021 a 2026), precios de venta y de frontera, y varias cifras de gremios sin método publicado."),
         ("Tamaño", f"Los 3.300 millones que repite la industria no tienen un cálculo público. Vienen de un dato de 2022 y equivaldrían al {3300 / noc:.0%} de toda la importación legal sin combustibles.", "Alta", "Se rastreó cada cifra a su origen: hoja Lo que dicen otros.", "Que no publiquen el cálculo no prueba que la cifra sea falsa."),
         ("Arancel cero", f"Tras quitar el arancel a la electrónica en enero de 2026, su importación legal subió {A.at['electrónica', 'cambio_usd']:.0%}, contra {A.at['los demás', 'cambio_usd']:.0%} de los demás productos. La medida probablemente ayudó, pero no se le puede atribuir todo.", "Media", f"37 códigos del anexo del DS 5518 contra todos los demás, febrero a octubre. Un año antes, sin la medida, crecieron {pl.at['electrónica', 'cambio_usd']:.0%} y {abs(pl.at['los demás', 'cambio_usd']):.0%}.", f"La electrónica salta sola: en 2019 y 2022 creció más que los demás sin ningún arancel cero. En dólares, 2026 ({el.at[2026, 'ahora'] / 1e6:.0f} millones) apenas recupera lo de 2022 ({el.at[2022, 'ahora'] / 1e6:.0f}). En junio también cambió el régimen del dólar."),
         ("Arancel cero", f"En plata es poco: unos {ex['electrónica'] / 1e6:.0f} millones de dólares por encima de los demás en nueve meses. En celulares, la aduana sigue registrando mucho menos de los que harían falta.", "Media", "Hojas Arancel cero y Nuestra suma.", "Los celulares que hacen falta son un supuesto. La medida lleva menos de un año: puede tardar más en notarse."),
         ("Comisos", f"Se comisa muy poco: Bs {mil(comiso['2025'])} millones en 2025, unos {comiso['2025'] / 6.96:.0f} millones de dólares al cambio oficial de entonces. Es el {comiso['2025'] / 6.96 / tot[1]:.0%} de nuestra estimación media.", "Media", "Memorias y rendición de cuentas de la Aduana: hoja Comisos por año.", "El divisor es nuestra propia estimación, que es floja."),
         ("Comisos", f"De cada diez bolivianos de mercadería comisada, seis son vehículos: Bs {mil(vb['2024'])} de {mil(comiso['2024'])} millones en 2024.", "Alta", "Memoria 2025 de la Aduana, leída de sus gráficos.", "Puede incluir los camiones que llevaban la carga."),
         ("Comisos", f"Los operativos con comiso cayeron a la mitad: de {mil(oper['2023'])} en 2023 a {mil(oper['2024'])} en 2024. Que se comise menos no quiere decir que haya menos contrabando.", "Alta", "Memorias 2023 y 2024 de la Aduana.", "La Aduana no explica la caída en lo que se leyó."),
         ("Motos", f"Al menos {mil(v.at[('Motos', 2024), 'falta'])} hogares con moto no alcanzan a tener una con placa en su departamento. Beni, La Paz, Potosí y Pando juntan la mayoría. En 2012 eran {mil(v.at[('Motos', 2012), 'falta'])}.", "Media", "Censo 2012 y 2024 contra registro del RUAT: hoja Sin placa.", "Una moto sin placa no siempre entró de contrabando: mucha se compra legal y nunca se registra, o se registra en otro departamento."),
         ("Autos chutos", f"El censo hace poco creíble que entren 100 mil autos chutos cada año: los hogares con vehículo crecieron unos {mil(crece)} al año, contando los legales.", "Media", "Censo 2012 y 2024. La cifra es de la Cámara Automotor, sin método.", "El censo cuenta hogares, no autos, y es de marzo de 2024: no ve lo que pasó en 2025."),
         ("Lo que declaran los vecinos", f"La comparación con otros países no muestra un agujero general: declaran venderle a Bolivia el {et.at[2024, 'razon']:.0%} de lo que Bolivia registra. Lo que entra de contrabando casi no deja rastro ahí, porque el vecino lo anota como venta interna.", "Alta", "Comtrade e INE, 2012 a 2025: hoja Brecha por año.", "Algunos socios no publican sus ventas de combustible. Sin combustibles ni oro, en 2024 es 82%."),
         ("Zapatillas", f"Es el producto con la brecha más clara, y se repite en 2022, 2023 y 2024: los países declaran habernos vendido {zap['socios'] / 1e6:.0f} millones de dólares en 2024 y Bolivia registra {zap['bolivia'] / 1e6:.0f}. Casi todo lo declara Chile.", "Media", "Partida 6404: hoja Brecha por producto.", "Chile puede anotar como suya mercadería china en tránsito, o Bolivia registrarla con otro código o valor."),
         ("Diésel", f"Es probable que el diésel barato alimentara la salida: tras subir el precio, se importó {1 - d10.at[2026, 'diesel'] / d10.at[2025, 'diesel']:.0%} menos de enero a octubre de 2026. El Gobierno habló de una caída de 50% en el consumo.", "Media", "Kilos importados según el INE: hoja Combustibles.", "También baja porque está más caro, porque faltaron dólares o porque hubo filas. No separa cuánto era contrabando."),
         ("Oro", "La diferencia enorme en oro no es contrabando: es sobre todo el Banco Central mandando a refinar y a vender sus reservas.", "Media", "Turquía e India declaran recibir 23,4 toneladas en 2024 y Bolivia exportar 9,4. El BCB convirtió en dólares unas 57 toneladas entre 2023 y 2025, según Jubileo.", "No se pudo separar cuánto es del BCB y cuánto no."),
         ("Precios afuera", f"Al dólar paralelo, lo mismo cuesta aquí igual o algo más barato que en una tienda del vecino. Precio en Bolivia contra allá, en el producto del medio: {dice}. No se ve una ventaja general que explique el contrabando con precios de tienda.", "Media", "El mismo producto por código de barras, modelo o nombre casi igual: hoja Precios afuera.", "Son precios de góndola con impuestos, no de mayorista, sin flete ni aranceles. Cuando el producto se reconoce por código de barras, Bolivia sale algo más cara que cuando se reconoce por nombre."),
         ("Arancel y brecha", f"No se puede afirmar que los productos con más arancel tengan más brecha (parecido {parecido[2024][0]:.2f}, probabilidad de azar {parecido[2024][1]:.2f}).".replace("0.", "0,"), "Media", "El método de Fisman y Wei, con 81 a 84 partidas.", "Son pocas partidas y el arancel es de 2022.")], 1)

    L.hoja("Qué cambia en lo nuestro", "Cómo se leen ahora los resultados de los otros libros.",
        [("Producto", 26, "", "C"), ("Lo que decíamos", 52, "", "C"), ("Cómo leerlo ahora", 80, "", "C"), ("Qué tan firme", 13, "", "S")],
        [("Celulares", "La importación creció 87% en un año.", f"No es que la demanda creció 87%. Se compara con 2025, un año muy malo: de enero a octubre entraron {celu[2026]:.0f} millones de dólares, menos que en 2022 ({celu[2022]:.0f}) y 2023 ({celu[2023]:.0f}). Además, desde enero no pagan arancel y parte puede ser lo que antes entraba sin declarar.", "Firme"),
         ("Consolas", "La importación se multiplicó por cinco.", "Partían de medio millón de dólares, muy poco para el país, y casi nunca pasaban de un millón al año. Perdieron el arancel en enero. Es el caso que más parece mercadería que empezó a declararse.", "Probable"),
         ("Laptops, monitores y televisores", "Suben 119%, 30% y 23%.", "Perdieron el arancel en enero. Los países que nos venden también declaran haber vendido más desde abril, así que el alza por la aduana es real; el motivo no se sabe.", "Firme"),
         ("Motos", "Suben 56%.", "No están en la lista de arancel cero y ya superan su mejor año anterior (2023): el crecimiento parece real. Las cuentas por placas dejan afuera a muchas en Beni, Pando y Potosí.", "Probable"),
         ("Autos eléctricos", "Se multiplicaron por casi cuatro.", "No están en la lista de arancel cero de 2026, pero no pagan el impuesto al consumo hasta el 31-12-2026. Parte puede ser compra adelantada.", "Dudoso"),
         ("Ropa", "Se importan 28 millones de dólares al año.", f"Son unos {doce('61') / pob + doce('62') / pob:.1f} dólares por persona al año. No alcanza para vestir al país: el resto es ropa hecha aquí, usada o sin declarar. La aduana no sirve para medir la demanda de ropa.".replace(".", ",", 1), "Firme"),
         ("Zapatillas", "La importación de calzado creció 8%.", "Los socios declaran más del doble de lo que Bolivia registra. El tamaño real del mercado es mayor que el de la aduana.", "Probable"),
         ("Aire acondicionado", "Cayó 36%.", f"En 2024 los socios declararon {e24.at['8415', 'razon']:.1f} veces lo que registró Bolivia. La caída puede ser de lo declarado y no de lo vendido.".replace(".", ",", 1), "Dudoso"),
         ("Cigarrillos", "La importación legal cayó a la mitad entre 2017 y 2025.", "38% de lo que se fuma en las tres ciudades grandes es ilícito. La caída legal no prueba que se fume menos.", "Probable"),
         ("Alimentos y limpieza", "Hipermaxi muestra los precios subiendo menos que el INE.", "El INE también mira mercados, donde está parte de lo de contrabando. El precio de supermercado no es el que paga la mayoría.", "Dudoso"),
         ("Ventas en línea", "Pocas tiendas concentran lo vendido.", "No cambia: esa cuenta sale de las propias tiendas y no usa la aduana.", "Firme"),
         ("Todo lo que usa la aduana", "Medimos demanda con importaciones.", "Sirve para tendencias en lo que se declara casi todo (repuestos, medicamentos, máquinas). En celulares, ropa, calzado, cigarrillos, cerveza y alimentos envasados mide solo una parte.", "Firme")], 1)

    L.hoja("Nuestra suma", "SUPUESTO NUESTRO, NO UNA MEDICIÓN. Contrabando que entra en un año, por rubro, en millones de dólares. Cambia cualquier número y se recalcula.",
        [("Rubro", 46, "", "S"), ("Mínimo", 11, "n", "S"), ("Medio", 11, "n", "S"), ("Máximo", 11, "n", "S"), ("Parte del total, medio", 12, "%", "S"), ("De dónde sale", 120, "", "S")],
        [*[(r[0], *r[1:4], (f"=C{{r}}/C${n + 1}", r[2] / tot[1]) if r[2] is not None else None, r[4]) for r in suma],
         ("TOTAL DE LO QUE SE PUEDE SUMAR", *[(f"=SUM({c}2:{c}{n})", t) for c, t in zip("BCD", tot)], None, "Suma directa: los máximos no ocurren todos a la vez.")])
    ordena = {"alta": 0, "media": 1, "baja": 2}
    L.hoja("Lo que dicen otros", "Cada cifra publicada sobre el tamaño, quién la dijo primero, cómo la calculó y cuánto le creemos.",
        [("Año del dato", 12, "", "L"), ("Cifra", 34, "", "L"), ("Unidad", 24, "", "L"), ("Entra o sale", 14, "", "L"), ("De qué", 34, "", "L"), ("Quién lo dice", 38, "", "L"), ("Cómo lo calculó", 44, "", "L"), ("Quién lo dijo primero", 38, "", "C"), ("Cuánto le creemos", 11, "", "S"), ("Por qué", 44, "", "S"), ("Cuidado", 44, "", "L"), ("Enlace", 9, "u", "L")],
        [(r.anio_dato, r.cifra, r.unidad, r.sentido.capitalize(), r.producto_o_total, r.institucion, r.metodo, r.origen_de_la_cifra, r.confiabilidad.capitalize(), r.motivo, r.cuidado, enlace(r.url)) for r in es.assign(o=es["confiabilidad"].map(ordena)).sort_values("o", kind="stable").itertuples()], 2)

    nombres = {"electrónica": "Electrónica (DS 5518)", "maquinaria": "Maquinaria (DS 5516)", "repuestos y llantas": "Repuestos, llantas, aceites y baterías (DS 5516)", "los demás": "Los demás, sin combustibles"}
    L.hoja("Arancel cero", "¿Entró más por la aduana lo que dejó de pagar arancel? Febrero a octubre de 2026 contra 2025, y la misma cuenta un año antes como control.",
        [("Grupo", 46, "", "L"), ("Códigos comparados", 12, "n", "C"), ("Feb-oct 2025 (USD)", 15, "n", "L"), ("Feb-oct 2026 (USD)", 15, "n", "L"), ("Cambio", 9, "%", "C"), ("Cambio en kilos", 10, "%", "C"), ("Cambio del código del medio", 12, "%", "C"), ("Probabilidad de verlo por azar", 13, "g", "C"),
         ("Un año antes: cambio", 11, "%", "C"), ("Un año antes: código del medio", 12, "%", "C"), ("Un año antes: probabilidad de azar", 13, "d", "C"), ("Entró por encima de los demás (USD)", 15, "n", "C")],
        [(nombres[r.grupo], r.codigos, r.antes, r.ahora, ("=D{r}/C{r}-1", r.cambio_usd), r.cambio_kilos, r.mediana, r.p, pl.at[r.grupo, "cambio_usd"], pl.at[r.grupo, "mediana"], pl.at[r.grupo, "p"], (f"=D{{r}}-C{{r}}*(1+E${len(ac) + 1})", ex[r.grupo]) if r.grupo in ex else None) for r in ac.itertuples()])
    L.hoja("Arancel cero, serie larga", "La misma cuenta en años sin arancel cero. Si la electrónica salta igual en otros años, el salto de 2026 prueba menos.",
        [("Febrero a octubre de", 12, "", "L"), ("Electrónica (USD)", 15, "n", "L"), ("Cambio", 9, "%", "C"), ("Los demás: cambio", 10, "%", "C"), ("Electrónica: código del medio", 12, "%", "C"), ("Probabilidad de verlo por azar", 13, "d", "C"), ("Cuidado", 60, "", "S")],
        [(str(y), r.ahora, r.cambio_usd, serie_ac.at[(y, "los demás"), "cambio_usd"], r.mediana, r.p, "Arancel cero desde enero" if y == 2026 else "En 2022 cambiaron los códigos: parte del salto puede ser eso" if y == 2022 else None) for y, r in zip(el.index, el.itertuples())])
    x = xc[xc["grupo"] != "los demás"].fillna({"antes": 0, "ahora": 0}).assign(d=lambda d: d["ahora"] - d["antes"]).sort_values("d", ascending=False)
    L.hoja("Arancel cero por código", "Los códigos que dejaron de pagar arancel y cuánto entró de cada uno.",
        [("Código", 13, "", "L"), ("Producto", 90, "", "L"), ("Grupo", 22, "", "L"), ("Feb-oct 2025 (USD)", 15, "n", "L"), ("Feb-oct 2026 (USD)", 15, "n", "L"), ("Diferencia (USD)", 15, "n", "C"), ("Cambio", 9, "%", "C")],
        [(r.nandina, r.nombre, r.grupo.capitalize(), r.antes, r.ahora, ("=E{r}-D{r}", r.d), ("=E{r}/D{r}-1", r.ahora / r.antes - 1) if r.antes else None) for r in x.itertuples()], 2)

    imp = duckdb.sql(f"select gestion::varchar g, sum(fro) / 1e6 v from {C.INE} group by 1").df().set_index("g")["v"]
    L.hoja("Comisos por año", "Lo que se comisó, los operativos y la recaudación de la Aduana.",
        [("Año", 8, "", "L"), ("Comisado, todas las entidades (millones de Bs)", 15, "n", "L"), ("Al cambio oficial de 6,96 (millones de USD)", 14, "n", "C"), ("Operativos con comiso", 12, "n", "L"), ("Bs por operativo", 12, "n", "C"), ("Vehículos comisados", 12, "n", "L"), ("Vehículos (millones de Bs)", 12, "n", "L"), ("Parte que son vehículos", 11, "%", "C"),
         ("Recaudación aduanera (millones de Bs)", 14, "n", "L"), ("Importación legal (millones de USD)", 14, "n", "L"), ("Comisado por cada 100 USD importados legalmente", 15, "d", "C")],
        [(y, comiso[y], ("=B{r}/6.96", comiso[y] / 6.96), oper.get(y), ("=B{r}*1000000/D{r}", comiso[y] * 1e6 / oper[y]) if y in oper else None, vq.get(y), vb.get(y), ("=G{r}/B{r}", vb[y] / comiso[y]) if y != "2025" else None, rec.get(y), imp[y], ("=C{r}/J{r}*100", comiso[y] / 6.96 / imp[y] * 100)) for y in sorted(comiso.index)])
    h, g = L.w.get_worksheet_by_name("Comisos por año"), L.w.add_chart({"type": "column"})
    m, tinta = len(comiso), {"name": "Arial", "size": 10, "color": "#333333"}
    g.add_series({"categories": ["Comisos por año", 1, 0, m, 0], "values": ["Comisos por año", 1, 1, m, 1], "fill": {"color": "#2A78D6"}, "gap": 60, "data_labels": {"value": True, "num_format": "#,##0", "font": tinta}})
    g.set_title({"name": "Mercadería comisada cada año, millones de bolivianos", "name_font": {**tinta, "size": 12, "bold": True}, "overlay": False})
    g.set_legend({"none": True}), g.set_y_axis({"visible": False, "major_gridlines": {"visible": False}}), g.set_x_axis({"num_font": tinta, "line": {"color": "#BBBBBB"}}), g.set_size({"width": 760, "height": 320})
    h.insert_chart(m + 3, 0, g)
    q = co[co["que_mide"].eq("valor comisado") & ~co["producto"].eq("todos") & co["periodo"].str.startswith("anual")]
    q = q.assign(v=num(q["valor"].str.extract(r"([\d.]+)")[0]) / 1e6).pivot_table(index="producto", columns="anio", values="v").sort_values("2024", ascending=False)
    L.hoja("Comisos por producto", "Millones de bolivianos comisados por tipo de producto. No incluye los vehículos.",
        [("Producto", 44, "", "L"), *[(y, 9, "d", "L") for y in q.columns], ("Cambio 2015 a 2024", 11, "%", "C")],
        [(i.capitalize(), *r, ("=K{r}/B{r}-1", r[9] / r[0] - 1)) for i, r in zip(q.index, q.values.tolist())])

    L.hoja("Brecha por año", "Lo que todos los países declaran haber vendido a Bolivia contra lo que Bolivia registra.",
        [("Año", 8, "", "L"), ("Declaran los países (USD FOB)", 17, "n", "L"), ("Registra Bolivia (USD FOB)", 17, "n", "L"), ("Los países contra Bolivia", 12, "%", "C")],
        [(str(y), r.socios, r.bolivia, ("=B{r}/C{r}", r.razon)) for y, r in zip(et.index, et.itertuples())])
    L.hoja("Brecha por producto", "Lo mismo por partida, en los rubros que miramos. Más de 100% quiere decir que afuera declaran vender más de lo que aquí se registra. Eso no es una medida de contrabando.",
        [("Año", 7, "", "L"), ("Partida", 9, "", "L"), ("Lo que más pesa en la partida", 60, "", "L"), ("Declaran los países (USD FOB)", 15, "n", "L"), ("De eso, Chile", 14, "n", "L"), ("Registra Bolivia (USD FOB)", 15, "n", "L"), ("Diferencia", 15, "n", "C"), ("Los países contra Bolivia", 12, "%", "C"), ("Arancel promedio, 2022 (%)", 11, "d", "L")],
        [(str(y), i, r.nombre, r.socios, r.chile, r.bolivia, ("=D{r}-F{r}", r.brecha), ("=D{r}/F{r}", r.razon) if r.bolivia else None, r.arancel) for y in (2024, 2023, 2022) for z in [C.espejo(y).dropna(subset=["bolivia"])] for i, r in zip(z.index, z.itertuples())], 3)

    L.hoja("Sin placa", "Hogares que dijeron tener vehículo en el censo contra vehículos con placa. La falta es un mínimo.",
        [("Vehículo", 46, "", "L"), ("Año", 8, "", "L"), ("Departamento", 16, "", "L"), ("Hogares que tienen", 13, "n", "L"), ("Con placa", 13, "n", "L"), ("Con placa por cada hogar que tiene", 13, "d", "C"), ("Hogares que no alcanzan a tener uno con placa", 16, "n", "C")],
        [(r.que, str(r.anio), r.departamento, r.hogares, r.placas, ("=E{r}/D{r}", r.placas / r.hogares), ("=MAX(0,D{r}-E{r})", r.falta)) for r in pc.sort_values(["que", "anio", "falta"], ascending=[False, False, False]).itertuples()], 3)
    L.hoja("Combustibles", "Diésel y gasolina que se importan cada mes. El diésel subió de precio en diciembre de 2025 y en septiembre de 2026.",
        [("Mes", 10, "", "L"), ("Diésel (kilos)", 15, "n", "L"), ("Gasolina (kilos)", 15, "n", "L"), ("Precio del diésel en origen (USD por kilo)", 14, "d", "C")],
        [(f"{int(r.anio)}-{int(r.mes):02d}", r.diesel, r.gasolina, r.diesel_usd / r.diesel if r.diesel else None) for r in cb.itertuples()])

    L.hoja("Precios afuera, resumen", "Cuánto cuesta en Bolivia lo mismo que se vende al otro lado, al dólar paralelo.",
        [("Tipo de tienda", 26, "", "C"), ("País", 14, "", "L"), ("Productos iguales", 11, "n", "C"), ("Precio en Bolivia contra allá, el del medio (1 = igual)", 16, "d", "C"), ("Parte en que Bolivia es más de 30% más cara", 14, "%", "C"), ("Parte en que Bolivia es más barata", 14, "%", "C")],
        [(r.tipo, r.pais, r.n, r.med, r.caro, r.barato) for r in rs.itertuples()], 2)
    L.hoja("Precios afuera", "Producto por producto. No dice nada de cómo lo trajo quien lo vende aquí.",
        [("Producto en Bolivia", 60, "", "L"), ("Precio en Bolivia (Bs)", 12, "d", "L"), ("Producto afuera", 60, "", "L"), ("País", 12, "", "L"), ("Tienda de afuera", 24, "", "L"), ("Precio afuera (Bs al paralelo)", 13, "d", "C"), ("Bolivia contra afuera (1 = igual)", 12, "d", "C"), ("Se reconoció por", 16, "", "C"), ("Ver afuera", 9, "u", "L")],
        [(r.nombre_bo, r.bs_bo, r.nombre_v, r.pais, r.empresa_v, r.bs_v, ("=B{r}/F{r}", r.razon), "Código de barras" if r.por.startswith("Cód") else "Nombre o modelo", enlace(r.url_v)) for r in fr.itertuples()])

    L.hoja("Por producto", "Qué se sabe de cada producto: si entra o sale, por dónde, con qué prueba.",
        [("Producto", 34, "", "L"), ("Entra o sale", 10, "", "L"), ("País", 24, "", "L"), ("Qué dice", 60, "", "L"), ("Cifra", 24, "", "L"), ("Unidad", 24, "", "L"), ("Qué tipo de prueba es", 32, "", "C"), ("Quién lo dice", 32, "", "L"), ("Fecha", 11, "", "L"), ("Cuidado", 60, "", "L"), ("Enlace", 9, "u", "L")],
        [(r.producto[0].upper() + r.producto[1:], r.sentido.capitalize(), r.pais, r.que_dice, r.cifra, r.unidad, r.tipo_de_evidencia, r.quien_lo_dice, r.fecha_dato, r.cuidado, enlace(r.url)) for r in pr.itertuples()])
    L.hoja("Normas", "Qué leyes y decretos cambian el negocio del contrabando.",
        [("Fecha", 11, "", "L"), ("Norma", 34, "", "L"), ("Qué cambia", 80, "", "L"), ("Qué se esperaba", 44, "", "L"), ("Cuidado", 60, "", "L"), ("Enlace", 9, "u", "L")],
        [(r.fecha, r.norma, r.que_cambia, r.efecto_esperado, r.cuidado, enlace(r.url)) for r in no.sort_values("fecha", ascending=False).itertuples()], 2)
    L.hoja("Comisos, detalle", "Todas las cifras oficiales leídas, con su fuente, incluso las que se contradicen.",
        [("Año", 8, "", "L"), ("Periodo", 20, "", "L"), ("Qué mide", 42, "", "L"), ("Producto", 30, "", "L"), ("Lugar", 20, "", "L"), ("Valor", 16, "", "L"), ("Unidad", 18, "", "L"), ("Quién lo dice", 32, "", "L"), ("Fuente", 40, "", "L"), ("Cuidado", 60, "", "L"), ("Enlace", 9, "u", "L")],
        [(r.anio, r.periodo, r.que_mide, r.producto, r.lugar, r.valor, r.unidad, r.quien_lo_dice, r.fuente, r.cuidado, enlace(r.url)) for r in co.itertuples()])
    L.cerrar("Contrabando: qué se puede medir y qué cambia en lo nuestro", [
        "Nadie mide el contrabando de Bolivia. Este libro junta lo publicado, dice cuánto creerle, y hace cinco pruebas propias: el arancel cero de 2026, lo que declaran los otros países, placas contra censo, diésel importado y precios al otro lado.",
        "Una diferencia entre dos fuentes no es contrabando por sí sola: aquí se llama brecha. Los comisos miden cuánto se controla, no cuánto entra.",
        "Los DS 5516 y 5518 dan arancel cero solo hasta el 31-12-2026. Hasta el 27-12-2026 no encontramos una prórroga publicada: hay que confirmarlo en la Gaceta o con el despachante antes de comprar.",
        "Ninguna tienda boliviana se nombra en 'Precios afuera'. Vender más barato que afuera no prueba nada: puede ser una oferta, mercadería vieja o un precio de mayorista.",
        "Los precios de afuera se leyeron el 27-12-2026 en páginas públicas y se pasaron a bolivianos al dólar paralelo. Son siete tiendas; las de Brasil están en el sur y el sudeste, no en la frontera.",
        "La serie de comisos sale de las memorias de la Aduana; varios valores se leyeron de gráficos. En 2025 se usa el cierre de la rendición de cuentas (580) y no la estimación de la memoria (644). El reparto por producto de 2025 sí es estimado.",
        "Los autos eléctricos y las motos no están en los anexos de arancel cero que leímos."])


def libro_ranking():
    """Qué rubros conviene mirar primero y qué riesgo tiene cada uno. ranking.py hace las cuentas; los pesos y la calculadora son fórmulas."""
    import ranking as K
    t, usdt, fin = K.tabla()
    prueba_ = K.sirve_crecer(*K.series())
    pct = lambda x: f"{x:.0%}"
    mes = f"{fin // 12}-{fin % 12 + 1:02d}"
    nr = [sum(x) for x in zip(*(t[k] for k in K.RIESGOS))]
    abre = t[t["entrada"] == "Sin documento extra"]
    firmes = abre[abre["firme"] >= .5]["rubro"].tolist()
    lista = lambda x: ", ".join(x[:-1]) + " y " + x[-1] if len(x) > 1 else "".join(x)
    vence = t[t["vence"]].sort_values("importado", ascending=False)
    T = t.set_index("rubro")
    L = Libro("17_Ranking_de_productos.xlsx")
    L.hoja("Conclusiones", "Lo que dice el ranking, con cuánta confianza y qué lo debilita. Empieza por aquí.",
        [("Tema", 22, "", "C"), ("Conclusión", 84, "", "C"), ("Confianza", 12, "", "S"), ("Qué la debilita", 76, "", "C")],
        [("Primeros", f"Entre los rubros a los que la aduana no pide un documento extra ni necesitan gran capital, arriba quedan {lista(abre['rubro'].head(5).tolist())}.", "Media", "Son mercados grandes. Un mercado grande también suele tener dueños: el puntaje no mide qué tan fuerte es la competencia fuera de internet."),
         ("Primeros", f"Los que casi no dependen de cómo repartas los pesos: {lista(firmes)}. En 5.000 repartos al azar quedan entre los 15 primeros más de la mitad de las veces.", "Media", "Mide si el puesto aguanta otros pesos, no si el negocio saldrá bien."),
         ("Con permiso", f"Con certificado o autorización previa, arriba quedan {lista(t[t['entrada'].str.startswith('Pide')]['rubro'].head(5).tolist())}.", "Media", "Leído del Arancel 2026 (versión de marzo), por código. La homologación de la ATT en celulares y equipos de red es supuesto nuestro. Puede haber otros requisitos para vender: confirma antes de comprar."),
         ("Fecha límite", f"El arancel cero vence el 31-12-2026 y no encontramos prórroga. Sin ella, el impuesto sube en {lista(vence['rubro'].tolist())}: un celular pasa de {pct(T.at['Celulares', 'impuesto'])} a {pct(T.at['Celulares', 'impuesto_despues'])}.", "Alta", "Puede salir una prórroga en los últimos días del año: confirma en la Gaceta Oficial. El puntaje ya usa el impuesto que regiría desde enero."),
         ("Cuidado", f"Que un rubro haya crecido no anuncia que siga creciendo: en {len(prueba_)} años probados el parecido fue de {prueba_['crece'].mean():.2f} en promedio, casi nada y más bien al revés. Por eso crecer pesa solo 10 de 100.".replace("0.1", "0,1").replace("0.0", "0,0"), "Alta", "Se probó con rubros enteros y en kilos. Un producto puntual puede portarse distinto."),
         ("Cuidado", f"Lo que bailó mucho suele volver a moverse mucho: pasó en {(prueba_['baila'] > 0).sum()} de {len(prueba_)} años probados. Esa parte del riesgo sí se puede anticipar.", "Alta", f"El parecido es moderado ({prueba_['baila'].mean():.2f}). Dice que se moverá, no hacia dónde.".replace("0.", "0,")),
         ("Margen", "No hay margen en el puntaje. Lo calculamos y no sirve para ordenar: la aduana mezcla en un código piezas sueltas con productos terminados. En memorias daría más de 100 veces el costo. Usa la Calculadora con el precio de tu proveedor.", "Alta", "Hoja Costo contra precio, para verlo rubro por rubro."),
         ("Lo que no dice", "No pronostica ventas ni dice cuánto vas a ganar. Ordena rubros por lo que ya se ve: tamaño, interés, tiendas, impuestos y crecimiento.", "Alta", "Google da un índice, no cantidades. TikTok es una sola lectura de 252 tiendas elegidas por nosotros, por tipo de producto y no por rubro exacto.")])

    si, n, k0 = (lambda x: "Sí" if x else "No"), len(t), 6         # las piezas empiezan en la columna G
    np_, nk = len(K.PIEZAS), len(K.RIESGOS)
    ra, rz = letra(k0 + np_), letra(k0 + np_ + nk - 1)
    puesto = t["puntaje"].rank(ascending=False, method="min")
    TIT = dict(mercado="Tamaño del mercado", google="Búsquedas en Google", tiktok="Interés en TikTok", espacio="Espacio: importación por tienda en línea", impuestos="Impuestos bajos", crece="Crecimiento")
    L.hoja("Ranking", f"{n} rubros ordenados, con su riesgo al lado. Si cambias los pesos en la hoja Pesos, el puntaje y el puesto se recalculan; después vuelve a ordenar por Puesto.",
        [("Puesto", 8, "n", "C"), ("Rubro", 32, "", "L"), ("Puntaje, de 0 a 100", 9, "n", "C"), ("Riesgo", 9, "", "C"), ("Qué tan firme: veces entre los 15 primeros con otros pesos", 14, "%", "C"), ("Qué pide la aduana, o si hace falta mucho capital", 34, "", "L")]
        + [(f"Puntos: {TIT[k][0].lower() + TIT[k][1:]}", 12, "n", "C") for k in K.PIEZAS] + [(x, 12, "", "S" if k == "informal" else "C") for k, x in K.RIESGOS.items()]
        + [("Piezas con dato, de 6", 9, "n", "C"), (f"Importado, 12 meses hasta {mes} (USD)", 14, "n", "L"), ("Cambio en un año, en dólares", 10, "%", "C"), ("Cambio en un año, en kilos", 10, "%", "C"), ("Últimos 3 meses contra los mismos del año pasado", 12, "%", "C"),
           ("Cuánto baila en un año normal", 10, "%", "C"), ("Impuestos hoy", 9, "%", "C"), ("Impuestos si vence el arancel cero", 10, "%", "C"), ("Tiendas en línea que lo venden", 9, "n", "L"), ("Vistas del video del medio en TikTok", 10, "n", "C"), ("Búsquedas en Google (llantas = 100)", 10, "n", "C"),
           ("De dónde viene más", 16, "", "L"), ("Parte de ese país", 9, "%", "C"), ("Aduana por donde más entra", 30, "", "L"), ("Parte de esa aduana", 9, "%", "C"), ("Códigos de aduana", 26, "", "S")],
        [((f"=RANK(C{{r}},C$2:C${n + 1})", puesto[i]), x.rubro, ("=(" + "+".join(f"{letra(k0 + j)}{{r}}*Pesos!B${j + 2}" for j in range(np_)) + f")/SUM(Pesos!B$2:B${np_ + 1})", x.puntaje),
          (f'=IF(COUNTIF({ra}{{r}}:{rz}{{r}},"Sí")>1,"Alto",IF(COUNTIF({ra}{{r}}:{rz}{{r}},"Sí")=1,"Medio","Bajo"))', "Alto" if nr[i] > 1 else "Medio" if nr[i] else "Bajo"), x.firme, x.entrada,
          *(getattr(x, "p_" + k) for k in K.PIEZAS), *(si(getattr(x, k)) for k in K.RIESGOS), x.con_dato, x.importado, x.cambio, x.cambio_kilos, x.trimestre, math.exp(x.baila) - 1, x.impuesto, x.impuesto_despues, x.tiendas, x.vistas, x.busca,
          buscador.PAISES.get(x.pais, x.pais), x.parte_pais, x.aduana, x.parte_aduana, x.codigos) for i, x in enumerate(t.itertuples())], fijas=2)

    POR = dict(mercado="Dólares importados en 12 meses. Más grande, más puntos.", google="Cuánto se busca el rubro en Google desde Bolivia, 12 meses (libro 18). Donde la búsqueda mezcla otra cosa, como recetas o noticias, nunca pasa de 50.", tiktok="Vistas del video del medio de ese tipo de producto, con 10 videos o más.", espacio="Dólares importados por cada tienda en línea que lo vende. Mucho mercado y pocas tiendas da más puntos.",
               impuestos="Arancel más IVA en frontera, como quedaría desde enero de 2027 sin prórroga. Menos impuestos, más puntos.", crece="Kilos de los últimos 12 meses contra los 12 anteriores. Pesa poco porque no anuncia el año siguiente.")
    L.hoja("Pesos", "Cuánto cuenta cada pieza. Son supuestos nuestros: cambia los números azules y el ranking se recalcula.",
        [("Pieza", 40, "", "C"), ("Peso", 9, "e", "S"), ("Qué mide", 100, "", "C")],
        [(TIT[k], w, POR[k] + " El mejor rubro tiene 100, el peor 0 y el que no tiene dato, 50.") for k, (_, w, _) in K.PIEZAS.items()])

    ej = [(x, T.at[x, "china"], T.at[x, "bajo"]) for x in ("Zapatos y zapatillas", "Mochilas, bolsos y maletas", "Audífonos", "Televisores")]
    fr, vacias = f"Ranking!$B$2:$B${n + 1}", 40
    g = letra(k0 + np_ + nk + 7)            # impuestos si vence
    busca = lambda c: f"INDEX(Ranking!${c}$2:${c}${n + 1},MATCH(A{{r}},{fr},0))"
    fl = {x.rubro: x.flete for x in t.itertuples()}
    filas = []
    for i in range(vacias):
        r_, usd, bs = ej[i] if i < len(ej) else (None, None, None)
        lleno = lambda f: f'=IF(OR(A{{r}}="",B{{r}}="",C{{r}}=""),"",{f})'
        if r_:
            f_, im = fl[r_], T.at[r_, "impuesto_despues"]
            con = usd * (1 + f_) * (1 + im) * usdt
            sin = con * .87         # con = (valor + arancel) / 0,87: lo recuperado es el 13%
            v = [f_, im, con, sin, sin / .84, bs * .84 - sin, (bs * .84 - sin) / bs]
        else:
            v = [None] * 7
        filas.append((r_, usd, bs, usdt, (lleno(f"INDEX('Costo contra precio'!$C$2:$C${n + 1},MATCH(A{{r}},'Costo contra precio'!$A$2:$A${n + 1},0))"), v[0]), (lleno(busca(g)), v[1]), (lleno("B{r}*(1+E{r})*(1+F{r})*D{r}"), v[2]),
                      (lleno("G{r}*0.87"), v[3]), (lleno("H{r}/0.84"), v[4]), (lleno("C{r}*0.84-H{r}"), v[5]), (lleno("J{r}/C{r}"), v[6]), "Ejemplo, no es un consejo: precio chino promedio de 2024 y precio bajo en tiendas en línea. Bórralo y pon el tuyo." if r_ else None))
    L.hoja("Calculadora", "Escribe en azul el rubro, tu precio de fábrica y a cuánto venderías. Da el costo puesto en Bolivia, el precio mínimo y la ganancia con factura.",
        [("Rubro (elige de la lista)", 32, "e", "S"), ("Precio de fábrica por unidad (USD)", 12, "e", "S"), ("Precio de venta (Bs, con factura)", 12, "e", "S"), ("Dólar (Bs)", 9, "e", "L"), ("Flete y seguro, promedio del rubro", 11, "%", "C"), ("Impuestos si vence el arancel cero", 11, "%", "C"),
         ("Plata que necesitas por unidad (Bs)", 13, "d", "C"), ("Costo por unidad, descontando el IVA que recuperas (Bs)", 15, "d", "C"), ("Precio mínimo para no perder (Bs)", 13, "d", "C"), ("Ganancia por unidad (Bs)", 12, "d", "C"), ("Ganancia sobre el precio", 11, "%", "C"), ("Nota", 70, "", "C")], filas)
    L.w.get_worksheet_by_name("Calculadora").data_validation(1, 0, vacias, 0, {"validate": "list", "source": "=" + fr})

    L.hoja("Costo contra precio", "Por qué el margen no entra en el puntaje: el costo promedio de lo que manda China contra el precio del medio en tiendas en línea.",
        [("Rubro", 32, "", "L"), ("Precio promedio que cobró China, 2024 (USD por unidad)", 14, "d", "C"), ("Flete y seguro sobre el valor", 11, "%", "C"), ("Costo puesto, con impuestos (Bs)", 13, "n", "S"), ("Precio bajo en línea (Bs)", 12, "n", "C"), ("Precio del medio en línea (Bs)", 12, "n", "C"), ("Precio contra costo (1 = igual)", 11, "d", "S"), ("¿Se puede comparar?", 60, "", "S")],
        [(q.rubro, q.china, q.flete, q.costo, q.bajo, q.bs, q.veces, None if q.veces != q.veces else "No: vende por debajo del costo, así que son cosas distintas" if q.veces < 1 else "No: el código trae piezas, repuestos o cosas muy chicas" if q.veces > 10 else "Solo de referencia: junta modelos caros y baratos") for q in t.itertuples()])

    L.hoja("Si vence el arancel cero", "Rubros que entran con arancel cero hasta el 31-12-2026 y cuánto subiría su costo en frontera sin prórroga.",
        [("Rubro", 32, "", "L"), ("Parte que hoy entra con arancel cero", 12, "%", "C"), ("Arancel hoy, promedio", 10, "%", "C"), ("Arancel desde enero, promedio", 10, "%", "C"), ("Impuestos hoy", 10, "%", "C"), ("Impuestos desde enero", 10, "%", "C"), ("Sube el costo puesto en frontera", 11, "%", "C"), ("Importado, 12 meses (USD)", 14, "n", "L"), ("Impuesto extra al año, si se importa igual (USD)", 14, "n", "S")],
        [(q.rubro, q.libre, q.ga, q.ga_despues, ("=(1+C{r})/0.87-1", q.impuesto), ("=(1+D{r})/0.87-1", q.impuesto_despues), ("=(1+F{r})/(1+E{r})-1", (1 + q.impuesto_despues) / (1 + q.impuesto) - 1), q.importado, ("=H{r}*(F{r}-E{r})", q.importado * (q.impuesto_despues - q.impuesto)))
         for q in t[t["libre"] > .3].sort_values("importado", ascending=False).itertuples()])
    L.hoja("Probado hacia atrás", "Lo que ya pasó, año por año: si crecer o bailar en el pasado anunció lo del año siguiente. 1 es siempre, 0 es nada y negativo es al revés.",
        [("Doce meses hasta", 14, "", "L"), ("Rubros", 8, "n", "C"), ("Crecer anuncia crecer", 12, "d", "C"), ("Bailar mucho anuncia moverse mucho", 14, "d", "C")], prueba_.itertuples(index=False))
    L.cerrar("Ranking de productos para importar", [
        "Es un orden de rubros, no de productos sueltos, y no es una recomendación de compra. Úsalo para elegir cinco rubros y después cotiza.",
        "Fuera del ranking: rubros con menos de un millón de dólares al año.",
        "Riesgo: sin ningún aviso es Bajo, con uno es Medio y con dos o más es Alto. Los avisos no se pesan entre sí.",
        "Arancel y documentos: Arancel Aduanero de Importaciones 2026 del Ministerio de Economía, por código, menos los 5 puntos del DS 5646. En llantas y repuestos, lo que pagarían al vencer el arancel cero sale de la tabla de 2022. Impuestos: arancel más 14,94% de IVA. No cuenta el impuesto al consumo de vehículos, bebidas y otros, ni despachante, almacén o transporte dentro del país. Los autos eléctricos además no pagan ese impuesto al consumo solo hasta el 31-12-2026.",
        "La calculadora supone que vendes con factura: descuenta 13% de IVA y 3% de transacciones del precio, y recupera el IVA que pagaste en la aduana. El flete es el promedio del rubro; si traes poco, pagas más.",
        "Arancel cero de la electrónica: DS 5518. Llantas y repuestos: DS 5503 y 5516. No encontramos prórroga publicada hasta el 27-12-2026.",
        "Llantas no tiene dato de tiendas: las que leímos solo venden llantas de bicicleta, moto y juguete, ninguna de auto. En 'Espacio' lleva 50 puntos, igual que los demás sin dato.",
        "El mercado que se ve es el declarado en la aduana. Donde dice 'Mucho entra sin declarar', el tamaño real es mayor y competirás con precios sin impuestos (libro 15).",
    ])


def libro_cadena():
    """De China a la tienda: qué hacen en cada etapa, qué señal deja y en qué punto la ven nuestros datos. cadena.py hace las cuentas."""
    import cadena as K
    lee = lambda x: pd.read_csv(AQUI / f"cadena_{x}.csv", dtype=str, keep_default_na=False)
    et, ca, re_ = lee("etapas"), lee("casos"), lee("redes")
    r, inc, ad, cal, co = K.por_kilo(), K.incentivo(), K.por_aduana(), K.calendario(), K.courier().set_index("anio")
    R19, g = K.por_kilo(2019).groupby("grupo")[["contra_peru", "contra_china"]].median(), r.groupby("grupo")
    m, usd, falta, cor = g[["contra_peru", "contra_china", "china_cobra", "peru_china"]].median(), g["usd"].sum(), K.falta_valor(r), K.con_arancel(r)
    feria, hogar, control = K.GRUPOS
    s, videos, cuentas, normal = K.redes()
    S = s.set_index("senal")
    v = lambda x: next(q for q in S.itertuples() if q.Index.startswith(x))
    imp, con = K.rastro()
    pct = lambda x, d=0: f"{x:.{d}%}".replace(".", ",")
    mil = lambda x: f"{x:,.0f}".replace(",", ".")
    may = lambda x: x[:1].upper() + x[1:]
    fm = [falta[k].sum() / 1e6 for k in ("contra_peru", "contra_china")]
    pisiga = duckdb.sql(f"select sum(fro) / 1e6 from {K.INE} where gestion = 2025 and desadu ilike '%pisiga%'").fetchall()[0][0]
    jug, moch = cal.loc["Juguetes"], cal.loc["Mochilas y bolsos"]
    punto, sin_papel = ca["punto_de_la_cadena"].value_counts(), ca["irregularidad"].str.contains("(?i)sin [^;]*(?:document|declaracion|factura|registro de imp|permisos)|no declarad").sum()
    camino = punto.reindex(["carretera", "frontera", "encomienda/bus", "aeropuerto"]).fillna(0).sum()
    L = Libro("16_De_China_a_la_tienda.xlsx")
    L.hoja("Conclusiones", "Lo que se puede afirmar, con cuánta confianza y qué lo contradice. Empieza por aquí.",
        [("Tema", 22, "", "C"), ("Conclusión", 80, "", "C"), ("Confianza", 12, "", "S"), ("En qué se apoya", 70, "", "C"), ("Qué la debilita", 70, "", "C")],
        [("Cómo funciona", "El pedido, el pago, el flete y la tienda son los mismos para el que declara y para el que no. La diferencia aparece en un solo punto: qué se dice en la aduana.", "Media", "Estudios de campo en La Paz, El Alto, China e Iquique: hoja Fuentes de la cadena.", "Casi todos los estudios son de 2012 a 2018, antes de la falta de dólares."),
         ("Cómo funciona", "No es una red única: son familias y socios que juntan capital, comparten contenedor y negocian cada uno con su fábrica. Iquique hace de almacén y de banco: da crédito de 120 a 150 días a los grandes.", "Media", "Tassi y otros (2012, 2013 y 2025) y Müller (2014 a 2018).", "El crédito es un dato de 2014. No encontramos uno actual."),
         ("Valor declarado", f"Lo que más se vende en ferias (juguetes, ropa, calzado, bolsos, adornos) entra declarado a {pct(m.at[feria, 'contra_peru'])} de lo que registra Perú por kilo del mismo código chino. En acero, químicos y máquinas es {pct(m.at[control, 'contra_peru'])}.", "Alta", f"{len(r)} códigos de 2024, hoja Valor por kilo. China dice que cobra casi lo mismo a los dos países.", "Es un hecho sobre lo declarado, no sobre la causa: el INE pesa con empaque, y Bolivia puede comprar más barato dentro del mismo código."),
         ("Valor declarado", f"Mientras más arancel tiene un producto, más bajo se declara frente a lo que China dice que cobró (parecido {cor['parecido'][1]:.2f}). Es lo que se vería si se declarara de menos para pagar menos.".replace("0.", "0,"), "Media", "Hoja Con el arancel. China no cobra distinto a Bolivia que a Perú según ese arancel, que es el control principal.", f"En Perú también pasa, con menos fuerza ({cor['parecido'][3]:.2f}). Una parte no es de Bolivia.".replace("0.", "0,")),
         ("Valor declarado", f"Si esa diferencia fuera toda valor sin declarar, faltarían entre {fm[0]:.0f} y {fm[1]:.0f} millones de dólares al año. No está en la suma del libro 15.", "Baja", "Hoja Valor por kilo, resumen: compara con los productos de control.", "Es un supuesto nuestro. Parte será mercadería más barata o empaque más pesado."),
         ("Por qué conviene", f"Declarar una polera cuesta {pct(K.impuesto(.35))} de su valor en impuestos; un celular, {pct(K.impuesto(0))} desde enero de 2026. En 2016 un comerciante contaba que el transporte informal cobraba cerca de 25%.", "Media", "Hoja Cuánto cuesta declarar.", "El 25% es un testimonio de hace diez años, incluye el flete y hoy puede ser otro."),
         ("Por qué conviene", "Eso ayuda a entender lo que vimos en el libro 15: con arancel cero, traer celulares y consolas por la vía legal pasó a costar menos que ese 25%, y justo ahí la importación legal saltó. En ropa y calzado el incentivo a no declarar sigue alto.", "Media", "Cruce de la hoja Cuánto cuesta declarar con el salto de 82% en electrónica del libro 15.", "La electrónica ya había saltado en 2019 y 2022 sin rebaja. Si el arancel cero no se prorroga después del 31-12-2026, la cuenta vuelve a cambiar."),
         ("Iquique", f"La zona franca de Iquique dice que vendió 655 millones de dólares a Bolivia en 2025, y por la aduana de Pisiga se registraron {mil(pisiga)}. A nivel de total no se ve un agujero grande.", "Media", "Prensa chilena e INE.", "Pisiga recibe también carga que no es de la zona franca, y no toda la de la zona franca pasa por ahí. Que calce el total no dice que calce cada producto."),
         ("Controles", f"De {len(ca)} casos publicados con productos de este tipo, {camino:.0f} se detectaron en el camino (frontera, carretera o bus), {punto['almacen en ciudad']} en depósitos y {punto.get('tienda', 0)} en una tienda. En {sin_papel} faltaban papeles o la carga no estaba declarada.", "Media", "Notas de la Aduana, la Armada, el Viceministerio y la Aduana de Chile, 2022 a 2026: hoja Casos oficiales.", f"Solo {ca['origen'].str.contains('China').sum()} notas nombran a China; las demás no dicen el origen. Son los casos que se publican y que encontramos: muestran dónde se controla, no dónde pasa más."),
         ("Controles", "Declarar de menos casi no aparece en las noticias, y es lo que mejor se ve en nuestros números: solo un caso publicado habla de mercadería subvaluada.", "Media", "Cruce de Casos oficiales con Valor por kilo.", "Esos casos se resuelven en el despacho, con una multa o un ajuste, y no suelen ser noticia."),
         ("Calendario", f"Los juguetes entran sobre todo de octubre a diciembre ({jug[11]:.1f} veces el mes normal en noviembre) y las mochilas en noviembre y diciembre ({moch[12]:.1f} veces). Con 45 a 60 días de barco, el pedido de Navidad se hace entre julio y septiembre.".replace(".", ",", 2), "Media", "Kilos de 2016 a 2025 según el INE: hoja Calendario. El plazo es de prensa de 2026.", "La fecha del pedido es una resta nuestra: nadie la publica. Solo ve lo que se declara."),
         ("Redes", f"En TikTok casi nadie cuenta de dónde viene la mercadería ni si da factura: de {mil(videos)} videos de {cuentas} tiendas, {v('Dice que lo trae').videos} mencionan China y {v('Dice que da factura').videos} ofrece factura.", "Alta", "Lectura de los textos de cada video: hoja Redes, lo que dicen.", "Son tiendas que elegimos nosotros y sus videos recientes. No decirlo en un video no significa que no la den."),
         ("Redes", f"Las redes son la vitrina y el cierre va por otro lado: {v('Manda a WhatsApp').cuentas} de {cuentas} tiendas mandan a WhatsApp o a escribir y {v('Envía').cuentas} envían a otras ciudades.", "Media", "Hoja Redes, lo que dicen, y libro 14.", "Lo que pasa dentro de WhatsApp no se puede ver."),
         ("Redes", "Las redes también muestran lo irregular a la vista: autos sin papeles en grupos de Facebook, zapatillas falsas y falsos importadores que cobran por QR y no entregan.", "Media", "Reportajes de El Deber, Los Tiempos, Unitel y Opinión, y Bolivia Verifica: hoja Redes, lo publicado.", "Son reportajes: dicen que pasa, no cuánto."),
         ("Redes", f"Anunciarse como importador no prueba nada: de {imp} negocios que se llaman importadora en nuestras fuentes, {con} dejan un rastro público de lo que traen (proveedor, marca o registro).", "Media", "Cruce de los libros 4, 7, 9, 10, 11 y 12.", "No tener rastro público tampoco es una falta: la mayoría de los registros de aduana no se publica."),
         ("Lo que no se ve", "Ninguna fuente dice cuánto pesa cada mecanismo: declarar de menos, declarar otra cosa, no declarar o traer de a poco. No encontramos ningún reparto publicado con método.", "Alta", "Búsqueda en estudios, prensa, Aduana, ZOFRI y OMC.", "Puede existir un estudio interno de la Aduana que no es público.")], 1)

    L.hoja("La cadena", "Etapa por etapa: qué hacen, en qué se diferencia la vía irregular, qué se ve en redes y en qué punto lo ven nuestros datos.",
        [("Etapa", 22, "", "C"), ("Qué hacen", 62, "", "C"), ("Vía legal", 46, "", "C"), ("Vía irregular, según autoridades y estudios", 52, "", "C"), ("Grande contra chico", 46, "", "C"), ("Qué se ve en redes", 46, "", "C"), ("Qué ven nuestros datos", 60, "", "C"), ("Dónde", 28, "", "C"), ("Qué tan bien lo vemos", 12, "", "S")],
        [("1. Elegir el producto", "Van a ferias en Guangzhou y Yiwu, preguntan en Iquique, o buscan en Alibaba y WhatsApp. Copian lo que ya se vende.", "Igual", "Igual", "El grande va a la fábrica; el chico compra lo que hay en Iquique.", f"{v('Dice que lo trae').cuentas} de {cuentas} tiendas muestran China o una feria china.", "Qué productos llaman la atención cada semana y qué tiendas ya los tienen.", "Libros 11 y 12", "A medias"),
         ("2. Pedir", "Talleres chinos aceptan pedidos chicos y permiten marca propia. Las marcas grandes piden mínimos.", "Marca registrada o permiso de quien la representa", "Imitaciones de marcas sin representante aquí", "Mínimo de 500 a 2.000 dólares por compra en Iquique (2016).", "Marcas que solo existen aquí.", "Marcas nuevas registradas y quién representa cuál.", "Libros 4, 6 y 7", "Bien"),
         ("3. Pagar", "Ahorro en grupo, pasanaku, crédito del proveedor y anticipos. Con la falta de dólares se sumaron el dólar paralelo y el USDT.", "Banco, o plataforma de pagos con factura", "Pagar fuera del banco no es contrabando, pero deja sin respaldo el valor declarado", "El grande recibe 120 a 150 días de crédito; el chico paga adelantado.", "Casi nada: una tienda acepta USDT.", "Solo el dólar paralelo que usamos para convertir precios.", "Libros 1 y 2", "Nada"),
         ("4. Juntar la carga", "Un agente en China acopia y junta pedidos de varios hasta llenar un contenedor.", "Cada dueño con su parte en los papeles", "Que los papeles no digan todo lo que va dentro", "El grande llena contenedor; el chico paga por metro cúbico.", f"{v('Ofrece traer').cuentas} cuentas ofrecen traer a pedido.", "Proveedores que se ofrecen a Bolivia. No vemos qué va en cada contenedor.", "Libro 7", "Nada"),
         ("5. Barco y puerto", "De 35 a 60 días hasta Arica o Iquique. Parte sigue directo y parte se queda en la zona franca, donde se vende y se da crédito.", "Tránsito a Bolivia con papeles", "Mercadería que queda registrada como venta en Chile y aquí no aparece", "El grande embarca directo; el chico compra ya desembarcado.", "Casi no se menciona Iquique.", f"Lo que Chile y la zona franca dicen vender y lo que se registra en Pisiga ({mil(pisiga)} millones de dólares en 2025).", "Libros 3 y 15", "A medias"),
         ("6. Aduana", "Aquí se separan los caminos. Se declara todo, se declara de menos, se declara otra cosa, o no se declara.", f"Arancel más 14,94% de IVA: de {pct(K.impuesto(0))} a {pct(K.impuesto(.35))} del valor", "La Aduana nombra: valor bajo, mercadería distinta a la declarada, carga sin declarar en buses y camiones, y entrada de a poco", "Con más control sube el costo del transporte informal, y eso le pega más al chico.", "Nada.", "Valor por kilo contra Perú, brecha con otros países, comisos y placas.", "Libro 15 y este", "A medias"),
         ("7. Almacén y reparto", "Depósitos en las calles de al lado. De ahí sale por bus y camión a otras ciudades.", "Con factura de compra", "Sin factura, no hay cómo mostrar de dónde salió", "El grande vende por caja; el chico, por unidad.", f"{v('Envía').cuentas} tiendas ofrecen envío a otras ciudades.", "Rutas de bus, oficinas de carga y carga por mes. No vemos qué hay en cada bulto.", "Libro 8", "A medias"),
         ("8. Tienda", "La Uyustus vende sobre todo por mayor y la Eloy Salmón al detalle. Lo legal y lo irregular comparten vitrina.", "Con factura", "Sin factura. Muchas tiendas tienen licencia municipal y gremio, pero no tributan", "Los importadores abren tienda propia y las marcas ponen sala de ventas.", f"{v('Anuncia que llegó').cuentas} tiendas anuncian mercadería que llegó.", "Más de mil negocios ubicados en las dos zonas, con rubro, y precios de más de 300 mil productos en línea.", "Libros 1, 9 y 10", "Bien"),
         ("9. Vender por redes", "Video, WhatsApp, pago por QR y envío. En ropa, venta en vivo.", "Con factura y número tributario", "Sin factura y sin decir el origen", "El chico vende por redes sin local; el grande las usa para llevar gente a la tienda.", f"{v('Manda a WhatsApp').cuentas} tiendas mandan a escribir; {v('Vende en vivo').cuentas} venden en vivo; {v('Muestra el precio').cuentas} muestran precio.", "Vistas, precios y productos por tienda. No vemos el cierre ni cuánto se vende.", "Libros 11 y 14", "A medias")], 1)

    L.hoja("Los seis caminos", "Las formas de traer lo mismo. Los tres primeros son legales; los otros son categorías que nombran la Aduana y los estudios.",
        [("Camino", 34, "", "C"), ("¿Legal?", 12, "", "C"), ("Quién lo usa", 40, "", "C"), ("Cuánto demora y cuesta, según lo publicado", 60, "", "C"), ("Qué rastro deja", 60, "", "C"), ("Cuánto se puede medir", 60, "", "C")],
        [("Contenedor propio o compartido, declarado", "Sí", "Importador grande y socios que juntan carga", "45 a 60 días. De 6.000 a 10.000 dólares por contenedor según El Deber (2026); un agente ofrece de 1.300 a 3.500 solo el tramo de mar.", "Declaración en el INE, por producto, aduana y mes", f"Todo: {mil(usd.sum() / 1e6)} millones de dólares de China en los {len(r)} códigos que comparamos (2024)."),
         ("Compra en la zona franca de Iquique, declarada", "Sí", "Mayoristas y chicos que no van a China", "Días. Mínimos de 500 a 2.000 dólares (2016).", "Venta en Chile y entrada por Pisiga", f"655 millones de dólares dice Iquique; {mil(pisiga)} registra Pisiga (2025)."),
         ("Avión o courier", "Sí", "Compras chicas, repuestos y tecnología liviana", "7 a 15 días. Tope por envío de 1.000 dólares y 40 kilos.", "El INE lo separa por medio de transporte", f"{co.at[2026, 'courier_10'] / 1e6:.1f} millones de dólares por courier de enero a octubre de 2026, {pct(co.at[2026, 'courier_10'] / co.at[2025, 'courier_10'] - 1)} más que un año antes. Es muy poco para el país.".replace(".", ",", 1)),
         ("Declarar de menos u otra cosa", "No", "No se puede saber por producto", "Paga parte del impuesto.", "Valor por kilo más bajo que el del vecino", f"Entre {fm[0]:.0f} y {fm[1]:.0f} millones de dólares, si toda la diferencia fuera eso. Supuesto."),
         ("No declarar", "No", "Transporte informal contratado, según Müller", "Cerca de 25% del valor de la compra (testimonio de 2016).", "Casi ninguno: solo comisos y faltantes de placas", "Libro 15: suma de 600 a 2.400 millones de dólares, de todos los orígenes."),
         ("De a poco, en persona", "Depende del monto", "Pequeños comerciantes de frontera", "Hay una vía legal para montos bajos, que la Aduana llama menor cuantía.", "La parte legal se registra; la otra no", "La Aduana dice que la menor cuantía creció 106% entre enero y septiembre de 2025.")], 1)

    L.hoja("Cuánto cuesta declarar", "Impuestos en frontera como parte del valor: mientras más altos, más incentivo a no declarar. No cuenta la mercadería perdida, las multas ni el crédito fiscal que se pierde.",
        [("Producto", 28, "", "L"), ("Arancel en 2025", 10, "%", "L"), ("Arancel ahora", 11, "%", "C"), ("Impuestos en 2025", 10, "%", "C"), ("Impuestos ahora", 10, "%", "C"), ("Baja de 2025 a ahora", 10, "%", "C"), ("Incentivo a no declarar", 14, "", "S")],
        [(x.producto, x.antes, x.ahora, ("=(1+B{r})/0.87-1", K.impuesto(x.antes)), ("=(1+C{r})/0.87-1", K.impuesto(x.ahora)), ("=E{r}-D{r}", K.impuesto(x.ahora) - K.impuesto(x.antes)),
          ('=IF(E{r}>0.4,"Alto",IF(E{r}>0.2,"Medio","Bajo"))', "Alto" if K.impuesto(x.ahora) > .4 else "Medio" if K.impuesto(x.ahora) > .2 else "Bajo")) for x in inc.itertuples()])

    orden = [feria, hogar, "Otros", control]
    fila = {q: i for i, q in enumerate(orden, 2)}[control]
    L.hoja("Valor por kilo, resumen", "Dólares por kilo de lo chino que declara Bolivia, contra lo que registra Perú y lo que China dice que cobró. 100% es igual. Año 2024.",
        [("Grupo", 56, "", "C"), ("Códigos", 9, "n", "C"), ("Importado de China (USD)", 15, "n", "L"), ("Bolivia contra Perú", 11, "%", "C"), ("Bolivia contra lo que cobró China", 12, "%", "C"), ("Lo mismo contra Perú en 2019", 12, "%", "C"), ("Lo mismo contra China en 2019", 12, "%", "C"), ("Control: lo que China cobra a Bolivia contra Perú", 14, "%", "C"), ("Control: Perú contra lo que cobró China", 14, "%", "C"),
         ("Valor que faltaría, contra Perú (USD)", 15, "n", "S"), ("Valor que faltaría, contra China (USD)", 15, "n", "S")],
        [(q, int(g.size()[q]), usd[q], m.at[q, "contra_peru"], m.at[q, "contra_china"], R19.at[q, "contra_peru"], R19.at[q, "contra_china"], m.at[q, "china_cobra"], m.at[q, "peru_china"],
          *([None, None] if q == control else [(f"=MAX(0,C{{r}}*({c}${fila}/{c}{{r}}-1))", falta.at[q, k]) for c, k in (("D", "contra_peru"), ("E", "contra_china"))])) for q in orden])
    L.hoja("Valor por kilo", "Lo mismo, código por código. Un código junta calidades distintas: mira el grupo antes que un producto suelto.",
        [("Código", 9, "", "L"), ("Producto que más pesa", 62, "", "L"), ("Grupo", 40, "", "C"), ("Importado de China (USD)", 14, "n", "L"), ("Bolivia (USD por kilo)", 11, "d", "C"), ("Perú (USD por kilo)", 11, "d", "C"), ("China a Bolivia (USD por kilo)", 11, "d", "C"), ("China a Perú (USD por kilo)", 11, "d", "C"), ("Bolivia contra Perú", 10, "%", "C"), ("Bolivia sin flete contra China", 11, "%", "C"), ("Arancel 2022 (%)", 9, "d", "L")],
        [(x.Index, x.nombre, x.grupo, x.usd, x.bolivia, x.peru, x.china_a_bolivia, x.china_a_peru, ("=E{r}/F{r}", x.contra_peru) if x.peru == x.peru else None, x.contra_china, x.arancel) for x in r.sort_values("usd", ascending=False).itertuples()], 2)
    L.hoja("Con el arancel", "¿Se declara más bajo lo que paga más arancel? Va de -1 a 1: negativo quiere decir que sí.",
        [("Comparación", 66, "", "C"), ("Parecido con el arancel", 12, "d", "C"), ("Probabilidad de verlo por azar", 13, "g", "C"), ("Códigos", 9, "n", "C")], [(x.que, x.parecido, x.azar, x.casos) for x in cor.itertuples()])
    L.hoja("Por aduana", "Lo que entra de China por cada aduana desde 2025, y si el mismo código se declara más barato o más caro que en las demás. No señala a nadie: cada aduana recibe calidades distintas.",
        [("Aduana", 28, "", "L"), ("De China (USD)", 15, "n", "L"), ("Kilos", 14, "n", "L"), ("USD por kilo", 10, "d", "C"), ("Códigos comparados", 11, "n", "C"), ("Contra las demás aduanas (1 = igual)", 14, "d", "C")],
        [(x.aduana, x.usd, x.kilos, ("=B{r}/C{r}", x.usd / x.kilos), x.codigos, x.razon) for x in ad.itertuples()])
    L.hoja("Calendario", "Kilos que entran cada mes contra el mes promedio (1 = igual), en el año del medio de 2016 a 2025. Dice cuándo hay que tener el pedido hecho.",
        [("Producto", 24, "", "L"), *[(x, 7, "d", "C") for x in "Ene Feb Mar Abr May Jun Jul Ago Sep Oct Nov Dic".split()]], [(i, *x) for i, x in zip(cal.index, cal.values.tolist())])
    h, tinta = L.w.get_worksheet_by_name("Calendario"), {"name": "Arial", "size": 10, "color": "#333333"}
    c = L.w.add_chart({"type": "line"})
    for i, color in ((cal.index.get_loc("Juguetes") + 1, "#2A78D6"), (cal.index.get_loc("Mochilas y bolsos") + 1, "#EB6834")):
        c.add_series({"name": ["Calendario", i, 0], "categories": ["Calendario", 0, 1, 0, 12], "values": ["Calendario", i, 1, i, 12], "line": {"color": color, "width": 2}})
    c.set_title({"name": "Cuándo entran juguetes y mochilas (1 = mes promedio)", "name_font": {**tinta, "size": 12, "bold": True}, "overlay": False})
    c.set_legend({"position": "top", "font": tinta}), c.set_y_axis({"num_font": tinta, "num_format": "0.0", "major_gridlines": {"visible": True, "line": {"color": "#E5E5E5"}}, "line": {"none": True}}), c.set_x_axis({"num_font": tinta}), c.set_size({"width": 760, "height": 320})
    h.insert_chart(len(cal) + 3, 0, c)
    L.hoja("Courier y correo", "Lo que entra en paquetes. En 2026 van 10 meses.",
        [("Año", 8, "", "L"), ("Courier (USD)", 14, "n", "L"), ("Courier (kilos)", 13, "n", "L"), ("Correo (USD)", 13, "n", "L"), ("Courier, enero a octubre (USD)", 15, "n", "L")], [(str(int(i)), x.courier, x.kilos, x.postal, x.courier_10) for i, x in zip(co.index, co.itertuples())])

    L.hoja("Redes, lo que dicen", f"Qué dicen {mil(videos)} videos de TikTok de {cuentas} tiendas bolivianas. Solo totales: no dice qué tienda.",
        [("Etapa", 12, "", "C"), ("Señal", 58, "", "C"), ("Videos", 9, "n", "C"), ("Tiendas", 9, "n", "C"), ("Parte de las tiendas", 10, "%", "C"), ("Vistas del video del medio", 12, "n", "C"), ("Contra un video cualquiera (1 = igual)", 13, "d", "C")],
        [(x.etapa, x.senal, x.videos, x.cuentas, (f"=D{{r}}/{cuentas}", x.cuentas / cuentas), x.vistas, (f"=F{{r}}/{normal:.0f}", x.vistas / normal) if x.cuentas >= 10 else None) for x in s.itertuples()], 2)
    L.hoja("Redes, lo publicado", "Qué dicen la prensa, las autoridades y los estudios sobre vender lo importado por redes.",
        [("Tema", 26, "", "L"), ("Red", 18, "", "L"), ("Qué pasa", 70, "", "L"), ("Cifra", 14, "", "L"), ("Unidad", 24, "", "L"), ("Fecha", 11, "", "L"), ("Tipo de prueba", 18, "", "L"), ("Quién lo dice", 28, "", "L"), ("Leído en", 16, "", "L"), ("Cuidado", 50, "", "L"), ("Enlace", 9, "u", "L")],
        [(may(x.tema), x.red, may(x.que_pasa), x.cifra, x.unidad, x.fecha, x.tipo_de_prueba, x.quien_lo_dice, x.leido, x.cuidado, enlace(x.url)) for x in re_.itertuples()], 3)
    L.hoja("Casos oficiales", "Casos publicados por las autoridades: qué era, en qué punto de la cadena se detectó y qué irregularidad nombran.",
        [("Fecha", 11, "", "L"), ("Producto", 34, "", "L"), ("Origen", 16, "", "L"), ("Punto de la cadena", 24, "", "L"), ("Lugar", 18, "", "L"), ("Irregularidad", 44, "", "L"), ("Valor", 14, "", "L"), ("Unidad", 16, "", "L"), ("Autoridad", 28, "", "L"), ("Leído en", 16, "", "L"), ("Cuidado", 50, "", "L"), ("Enlace", 9, "u", "L")],
        [(x.fecha, may(x.producto), x.origen, may(x.punto_de_la_cadena), x.lugar, may(x.irregularidad), x.valor, x.unidad, x.autoridad, x.leido, x.cuidado, enlace(x.url)) for x in ca.sort_values("fecha", ascending=False).itertuples()], 2)
    L.hoja("Fuentes de la cadena", "Cada dato publicado sobre la cadena, con quién lo dice y qué tipo de prueba es.",
        [("Etapa", 30, "", "L"), ("Qué hacen", 70, "", "L"), ("Quién", 34, "", "L"), ("Vía", 11, "", "L"), ("Cifra", 16, "", "L"), ("Unidad", 26, "", "L"), ("Año", 8, "", "L"), ("Tipo de prueba", 20, "", "L"), ("Fuente", 46, "", "L"), ("Leído en", 16, "", "L"), ("Cuidado", 50, "", "L"), ("Enlace", 9, "u", "L")],
        [(x.etapa, x.que_hacen, may(x.quien), may(x.via), x.cifra, x.unidad, x.anio_dato, may(x.tipo_de_prueba), x.fuente, x.leido, x.cuidado, enlace(x.url)) for x in et.itertuples()], 2)
    L.cerrar("De China a la tienda: cómo llega la mercadería y qué se ve en el camino", [
        "Describe el mercado. No señala a ninguna tienda, no dice rutas ni cómo evitar un control.",
        "Que Bolivia declare menos valor por kilo que Perú no prueba que se declare de menos. Es una señal que se repite en productos de feria y es mucho menor en acero, químicos y máquinas.",
        "El INE pesa la mercadería con empaque y Perú sin empaque. Por eso el valor por kilo de Bolivia sale algo más bajo en todo; lo que importa es la distancia con los productos de control.",
        "Comtrade rellena el peso cuando un país no lo informa. Esos casos se sacaron, y por eso no se compara con Chile.",
        "El arancel es el de 2022, menos los 5 puntos que bajó el DS 5646 y cero en lo que nombra el DS 5518 hasta el 31-12-2026. No incluye el impuesto al consumo ni gastos de despacho.",
        "Los estudios de campo sobre comerciantes son casi todos de 2012 a 2018. Los precios de flete son de prensa y de ofertas de agentes, y se contradicen."])


def libro_busquedas():
    """Qué busca la gente en Google desde Bolivia, rubro por rubro. busquedas.py lee y hace las cuentas."""
    import busquedas as B
    t = B.con_aduana(B.tabla()).reset_index(names="nombre").sort_values("nivel", ascending=False)
    ti, a, cat = B.tabla("tienda"), B.anuncia(t), B.categorias()
    MES = "Ene Feb Mar Abr May Jun Jul Ago Sep Oct Nov Dic".split()
    LARGO = "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split()
    vis = t[t["nivel"] >= B.PISO]
    lista = lambda x: ", ".join(x[:-1]) + " y " + x[-1] if len(x) > 1 else "".join(x)
    pct = lambda x: f"{x:.0%}"
    limpio = vis[vis["mezcla"] == ""]
    par = limpio["nivel"].corr(limpio["importado"], method="spearman")
    sube = vis[vis["ceros"] < .05].sort_values("cambio", ascending=False)
    est = vis[(vis["fiel"] >= 5) & (vis["ceros"] < .05)].sort_values("fuerza", ascending=False)
    antes = a[(a["atraso"] > 0)].sort_values("parecido").iloc[-1]
    L = Libro("18_Lo_que_busca_la_gente.xlsx")
    L.hoja("Conclusiones", "Lo que dicen las búsquedas de Google, con cuánta confianza y qué lo debilita. Empieza por aquí.",
        [("Tema", 22, "", "C"), ("Conclusión", 90, "", "C"), ("Confianza", 12, "", "S"), ("Qué la debilita", 76, "", "C")],
        [("Lo más buscado", f"Entre lo que sirve para comprar, lo más buscado es {lista(limpio['nombre'].head(6).str.lower().tolist())}.", "Alta", "Es un índice, no una cantidad. Depende de las palabras que elegimos para cada rubro: están en la hoja Por rubro."),
         ("Buscar no es importar", f"Lo que más se busca y lo que más entra por la aduana se parecen poco ({par:.2f}, donde 1 es igual y 0 es nada).".replace("0.", "0,") + " Hay rubros que se compran sin pasar por Google.", "Alta", "Lo importado es solo lo declarado. En ropa, celulares o cerveza mucho entra sin declarar."),
         ("Mucho no es compra", f"En {(t['ruido'] >= .2).sum()} de {t['ruido'].notna().sum()} rubros, una quinta parte o más de lo que se escribe no es para comprar: dibujos para la tarea, recetas, qué es o cómo usar lo que ya se tiene. Mouse es sobre todo Mickey Mouse, y pañales, una película.", "Alta", "La regla busca palabras sueltas y se le escapan casos. Esos rubros llevan aviso y en el ranking la búsqueda no les suma."),
         ("Sube", f"Lo que más subió en un año: {lista([f'{x.nombre.lower()} ({x.cambio:+.0%})' for x in sube.head(5).itertuples()])}. Motos eléctricas también sube, desde casi cero.", "Media", "Más búsquedas puede ser más compra, más noticias o más dudas."),
         ("Baja", f"Lo que más bajó: {lista([f'{x.nombre.lower()} ({x.cambio:+.0%})' for x in sube.tail(5).iloc[::-1].itertuples()])}.", "Media", "Parte de la gente busca ahora en TikTok o pregunta a una IA, y eso Google no lo ve."),
         ("Cuándo", f"Los rubros con un mes fuerte que se repitió los cinco años: {lista([f'{x.nombre.lower()} en {LARGO[x.mes - 1]} ({x.fuerza:.1f} veces lo normal)'.replace('.', ',') for x in est.head(6).itertuples()])}.", "Alta", "Cinco años. El mes fuerte de búsqueda no siempre es el de venta."),
         ("¿Anuncia?", f"Que un rubro se busque más casi no anuncia que se importe más después: en el mejor caso, {antes.atraso:.0f} mes{"es" if antes.atraso > 1 else ""} antes, el parecido es {antes.parecido:.2f} de 1.".replace("0.", "0,") + " No sirve para pronosticar.", "Media", f"Probado en {antes.rubros:.0f} rubros, cambio contra el año anterior, quitando lo que hicieron todos los rubros a la vez. Hoja Anuncia importaciones"),
         ("Lo que no dice", "No dice cuántas búsquedas son ni quién compró. Para cantidades hay que sacar el Planificador de palabras clave de Google Ads con una cuenta propia, que es gratis pero da rangos.", "Alta", "")])
    L.hoja("Por rubro", "Los 67 rubros: cuánto se buscan, si suben, en qué mes y dónde, al lado de lo que se importa.",
        [("Rubro", 32, "", "L"), ("Cuánto se busca (llantas = 100)", 11, "n", "C"), ("Cambio en un año", 9, "%", "C"), ("Últimos 3 meses contra los del año pasado", 11, "%", "C"), ("Contra 2022", 9, "%", "C"), ("Mes en que más se busca", 9, "", "C"), ("Ese mes contra uno normal", 10, "d", "C"), ("Años de 5 en que ese mes fue alto", 10, "n", "C"),
         ("Departamento donde más se busca, según su tamaño", 18, "", "L"), ("Parte de lo que escriben que huele a compra", 12, "%", "C"), ("Parte que no es de compra", 11, "%", "C"), ("Lo que más escriben", 70, "", "L"), ("Importado, 12 meses (USD)", 14, "n", "L"), ("Cambio de lo importado, en kilos", 11, "%", "C"), ("Puesto por búsquedas", 10, "n", "C"), ("Puesto por importación", 11, "n", "C"),
         ("Lectura", 44, "", "S"), ("Palabras que medimos", 44, "", "S"), ("Qué más entra en esa búsqueda", 40, "", "S")],
        [(x.nombre, x.nivel if x.nivel >= B.PISO else None, *((x.cambio, x.trimestre, x.cambio4, MES[x.mes - 1], x.fuerza, x.fiel) if x.ceros < .05 else [None] * 6), x.depto, x.compra, x.ruido, " · ".join(x.escriben[:6]), x.importado, x.aduana_cambio, x.puesto_busca, x.puesto_entra, B.lectura(x), x.termino, x.mezcla) for x in t.itertuples()])
    col = pd.concat({x.nombre: x.serie for x in vis[vis["ceros"] < .05].itertuples()}, axis=1).loc["2022":]
    L.hoja("Mes a mes", "Cada rubro contra sí mismo: 100 es su semana más alta desde 2022. No compares un rubro con otro en esta hoja.",
        [("Rubro", 32, "", "L")] + [(f"{d:%Y-%m}", 8, "n", "C") for d in col.index], [(n, *s) for n, s in col.items()])
    L.hoja("En qué mes", "Cuánto se busca cada mes contra un mes normal del mismo año (1 = normal), promedio de 2022 a 2026.",
        [("Rubro", 32, "", "L")] + [(m, 8, "d", "C") for m in MES] + [("Pedir antes de", 12, "", "S")], [(x.nombre, *x.meses, MES[(x.mes - 4) % 12]) for x in vis[vis["ceros"] < .05].itertuples()])
    L.hoja("Qué escriben", "Las búsquedas que hace la misma gente que busca cada rubro o tienda, y las que más suben.",
        [("Rubro o tienda", 32, "", "L"), ("Qué es", 16, "", "L"), ("Lugar", 7, "n", "L"), ("Lo que escriben", 46, "", "L"), ("Cuánto (la primera = 100) o cuánto subió", 18, "", "L"), ("¿Huele a compra?", 10, "", "C")],
        [(x.nombre, "Más buscado", i, q, c, "Sí" if B.COMPRA.search(B.llano(q)) else "No") for d in (t, ti) for x in d.itertuples() for i, (q, c) in enumerate(zip(x.escriben, x.cuanto), 1)]
        + [(x.nombre, "Lo que más sube", i, q, v, "Sí" if B.COMPRA.search(B.llano(q)) else "No") for d in (t, ti) for x in d.itertuples() for i, (q, v) in enumerate(x.suben, 1)])
    deps = sorted({k for g in t["deptos"] for k in g})
    L.hoja("Por departamento", "Dónde pesa más cada rubro entre lo que se busca ahí. 100 es el departamento donde más pesa; no es cantidad de gente.",
        [("Rubro", 32, "", "L")] + [(d, 12, "n", "L") for d in deps], [(x.nombre, *(x.deptos.get(d) for d in deps)) for x in vis.itertuples()])
    L.hoja("Tiendas y ferias", "Cuánto busca la gente cada tienda, feria o página de afuera, con la misma medida (llantas = 100).",
        [("Nombre", 28, "", "L"), ("Cuánto se busca (llantas = 100)", 12, "n", "C"), ("Cambio en un año", 10, "%", "C"), ("Contra 2022", 10, "%", "C"), ("Mes en que más se busca", 10, "", "C"), ("Departamento donde más se busca, según su tamaño", 18, "", "L"), ("Lo que más escriben", 80, "", "L"), ("Qué más entra en esa búsqueda", 34, "", "S")],
        [(x.nombre, x.nivel, *((x.cambio, x.cambio4, MES[x.mes - 1]) if x.ceros < .05 else [None] * 3), x.depto, " · ".join(x.escriben[:6]), x.mezcla) for x in ti.itertuples()])
    L.hoja("Por categoría", "Lo más buscado en cada categoría de Google en los últimos 12 meses, sin que elijamos las palabras. Google mete ahí también cosas que no son del tema.",
        [("Categoría de Google", 28, "", "L"), ("Lugar", 7, "n", "L"), ("Búsqueda", 46, "", "L"), ("Cuánto (la primera = 100)", 14, "n", "L")], cat.itertuples(index=False))
    s = B.leer_sugerencias()
    L.hoja("Lo que Google completa", "Lo que Google propone al empezar a escribir desde Bolivia. Propone lo que más se busca: el lugar importa, no hay cantidades.",
        [("Al escribir", 34, "", "L"), ("Lugar", 7, "n", "L"), ("Google propone", 60, "", "L"), ("¿Huele a compra?", 10, "", "C")], [(x.escrito.strip(), x.lugar, x.sugerencia, "Sí" if B.COMPRA.search(B.llano(x.sugerencia)) else "No") for x in s.itertuples()])
    L.hoja("Anuncia importaciones", "Prueba: si un rubro se busca más que hace un año, ¿se importa más después? 1 es siempre, 0 es nada, negativo es al revés.",
        [("Meses que la búsqueda va antes", 12, "n", "C"), ("Rubros", 8, "n", "C"), ("Parecido promedio", 10, "d", "C"), ("Parte de los rubros en que coincide", 12, "%", "C"), ("Probabilidad de verlo por puro azar", 12, "%", "C")], a.itertuples(index=False))
    L.cerrar("Lo que busca la gente en Google", [
        "Fuente: Google Trends y autocompletado de Google para Bolivia, leídos el 28-12-2026. Semanas desde el 26-12-2021.",
        "Google no publica cantidades: da un índice sobre una muestra. Nosotros pusimos los rubros en una misma escala comparándolos de a cinco, encadenados por tamaño. Llantas es 100.",
        f"Un rubro sin número en 'Cuánto se busca' quedó por debajo de {B.PISO}: casi nadie lo escribe así, y Google redondea a cero.",
        "Las palabras de cada rubro las elegimos nosotros. 'Qué más entra en esa búsqueda' avisa cuándo mucha gente busca otra cosa: recetas, noticias o instrucciones.",
        "Las columnas por departamento comparan qué parte de lo que se busca ahí es ese rubro. Santa Cruz puede tener más búsquedas en total aunque otro departamento tenga 100.",
        "'Pedir antes de' resta tres meses al mes fuerte: 45 a 60 días de barco más fabricación. Es un supuesto.",
        "'Huele a compra' es automático: busca palabras como precio, comprar, venta, tienda o el nombre de una ciudad.",
        "Lo que más escriben y lo que más sube se piden con la primera palabra de cada rubro: Google no los da para varias palabras juntas.",
        "Lo que se busca en TikTok, Facebook, Marketplace o WhatsApp no está aquí.",
    ])


def load_enlaces(libro, hoja, columna):
    """Las direcciones de una columna de enlaces =HYPERLINK, por número de fila de datos."""
    from openpyxl import load_workbook
    h = load_workbook(libro, read_only=True)[hoja]
    filas = h.iter_rows(values_only=True)
    c = next(filas).index(columna)
    return {i: m[1] for i, f in enumerate(filas) if (m := re.search(r'"(https?://[^"]+)"', str(f[c])))}


def recalcula(libros):
    """Abre cada libro en LibreOffice, recalcula todo y compara con el valor que guardamos. Devuelve las celdas que no coinciden."""
    from openpyxl import load_workbook
    mal = []
    with tempfile.TemporaryDirectory() as t:
        subprocess.run([shutil.which("soffice"), f"-env:UserInstallation=file://{t}/perfil", "--headless", "--convert-to", "ods", "--outdir", t, *map(str, libros)], check=True, capture_output=True, timeout=300)
        for x in libros:      # pasar por .ods obliga a recalcular al volver a .xlsx
            subprocess.run([shutil.which("soffice"), f"-env:UserInstallation=file://{t}/perfil", "--headless", "--convert-to", "xlsx", "--outdir", f"{t}/x", f"{t}/{x.stem}.ods"], check=True, capture_output=True, timeout=300)
            a, b = (load_workbook(y, read_only=True, data_only=True) for y in (x, f"{t}/x/{x.name}"))
            for h in a.sheetnames:
                for i, (p, q) in enumerate(zip(a[h].iter_rows(values_only=True), b[h].iter_rows(values_only=True)), 1):
                    mal += [(x.name, h, i, u, v) for u, v in zip(p, q) if isinstance(u, (int, float)) and not (isinstance(v, (int, float)) and abs(u - v) <= 1e-6 * max(1, abs(u))) or u != v and str(v).startswith("#")]
    return mal


def prueba():
    from openpyxl import load_workbook
    assert monto("Bs 254,5 millones") == 254.5e6 and monto("USD 1.234") == 1234 and monto("Bs -3,2 millones") == -3.2e6 and monto(None) is None
    assert fecha("27/07/2026").month == 7 and fecha("2026-12-26").day == 26 and fecha("8//9/2026") == "8//9/2026" and fecha("27/07/0226") == "27/07/0226"
    assert enlace("https://a.bo/x")[1] == "Abrir" and enlace("nan") is None and enlace("https://a.bo/" + "x" * 300).startswith("https")
    cuentas = dict(catalogo=("1_Productos.xlsx", "Productos", len(pd.read_parquet(DATOS / "catalogo.parquet", columns=["id"]))),
                   fichas=("4_Empresas.xlsx", "Empresas", len(pd.read_parquet(DATOS / "fichas_empresas.parquet", columns=["pais"])) + sum(not r["ficha"] for _, r in cruce.grupos())))
    for libro, hoja, n in cuentas.values():
        w = load_workbook(LIBROS / libro, read_only=True)
        assert w[hoja].max_row == n + 1, (hoja, w[hoja].max_row, n)
    w = load_workbook(LIBROS / "3_Importaciones.xlsx", read_only=True, data_only=True)
    total = sum(f[0] or 0 for f in w["Por producto y mes"].iter_rows(min_row=2, min_col=3, max_col=3, values_only=True))
    ine = duckdb.sql(f"select sum(fro) from '{DATOS}/importaciones/ine_*.parquet' where strftime(make_date(gestion, mes, 1), '%Y-%m') between '{ADUANA[0]}' and '{ADUANA[1]}'").fetchall()[0][0]
    assert abs(total / ine - 1) < 1e-6, (total, ine)
    # lo que dice un libro de una empresa lo dicen igual los demás
    yo = {h: pd.read_excel(LIBROS / x, sheet_name=h) for x, h in (("5_Digicorp_y_competencia.xlsx", "Competidores"), ("4_Empresas.xlsx", "Empresas"), ("12_Cruce.xlsx", "Por empresa"))}
    veces = [d.loc[d["Empresa"].str.contains("^digicorp", case=False), c].dropna().unique().tolist() for d, c in zip(yo.values(), ("Seguidores en TikTok", "Seguidores en TikTok", "Seguidores"))]
    assert veces[0] == veces[1] == veces[2] and len(veces[0]) == 1, veces
    for x in LIBROS.glob("*.xlsx"):  # un número de numpy dentro de una fórmula rompe la celda en Excel
        with zipfile.ZipFile(x) as z:
            assert not any(b"np.float" in z.read(n) for n in z.namelist() if n.endswith(".xml")), x.name
    if shutil.which("soffice"):         # los libros con más fórmulas y pocas filas
        mal = recalcula([LIBROS / x for x in ("12_Cruce.xlsx", "10_Eloy_Salmon.xlsx", "14_Canales_de_mayoristas.xlsx", "15_Contrabando.xlsx", "16_De_China_a_la_tienda.xlsx", "17_Ranking_de_productos.xlsx")])
        assert not mal, (len(mal), mal[:5])
    print("prueba: bien")


if __name__ == "__main__":
    hacer = dict(productos=productos, precios=precios, importaciones=importaciones, empresas=empresas, digicorp=digicorp, marcas=libro_marcas, proveedores=proveedores, transporte=transportadoras, uyustus=zona_uyustus, eloysalmon=zona_eloysalmon, tiktok=libro_tiktok, cruce=libro_cruce, vehiculos=libro_vehiculos, canales=libro_canales, contrabando=libro_contrabando, cadena=libro_cadena, ranking=libro_ranking, busquedas=libro_busquedas, prueba=prueba)
    # el orden importa: 6 lee el 11, y 12 lee el 4, el 6 y el 11
    for x in sys.argv[1:] or ["productos", "precios", "importaciones", "tiktok", "marcas", "empresas", "digicorp", "proveedores", "transporte", "uyustus", "eloysalmon", "cruce", "vehiculos", "canales", "contrabando", "cadena", "ranking", "busquedas"]:
        hacer[x]()
