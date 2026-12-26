"""Una fila por empresa con lo que dicen los datos ya bajados en datos/. No usa internet.

  python fichas.py          escribe datos/fichas_empresas.parquet
  python fichas.py prueba   prueba corta

Dos registros son la misma empresa solo si tienen la misma clave (nombre normalizado) y país, o el
mismo dominio web y el dominio se parece al nombre. No hay parecido difuso.

peso = 10 x fuentes + log10(1 + monto leído en Bs) + 2 x log2(1 + registros)
       + 2 x log2(sucursales) + 1 si tiene sitio
El monto es el mayor entre activos (ASFI), contratos resueltos (SICOES) y ventas de Perú a Bolivia.
Las estimaciones no suman peso.
"""
import json
import math
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd

from registros import proveedor

RAIZ = Path(__file__).parent / "datos"
SALIDA = RAIZ / "fichas_empresas.parquet"
CAMBIO = 6.96                  # SUPUESTO: dólar oficial, solo para ordenar
MAX_JSON = 3000

FORMAS = re.compile(r"\b(SOCIEDAD DE RESPONSABILIDAD LIMITADA|SOCIEDAD ANONIMA( CERRADA| ABIERTA)?|SOCIEDAD A\w*$|"
                    r"CON LA SIGLA .*|S R L|S A C|S A A|S A M|S A|E I R L|SRL|SA|SAC|SAA|EIRL|LTDA|LIMITADA)\b")
# Con solo estas palabras un nombre no identifica a nadie
GENERICAS = set("""FARMACIA FARMACIAS TIENDA TIENDAS LIBRERIA PAPELERIA MERCADO MERCADOS CENTRAL CAMPESINO BAZAR BOUTIQUE
FERRETERIA MINIMARKET MINI MARKET SUPERMERCADO SUPER MICROMERCADO MUEBLERIA JOYERIA LICORERIA ZAPATERIA CALZADOS ROPA
MODA VARIEDADES AGENCIA DISTRIBUIDORA IMPORTADORA COMERCIAL GALERIA SHOPPING CENTRO COMERCIO VENTA VENTAS REPUESTOS
AUTOMOTRIZ OPTICA FLORERIA PASTELERIA PANADERIA SALTENERIA CARNICERIA LA EL LOS LAS DE DEL Y MI SU STORE SHOP
BOLIVIA PAZ SANTA CRUZ COCHABAMBA ORURO POTOSI SUCRE TARIJA BENI PANDO TRINIDAD ALTO SUCURSAL""".split())
# Sitios donde conviven negocios sin relación: no sirven para unir ni son "su sitio"
AJENOS = {"boliviaki.com", "quick.com.bo", "mercagi.com", "catalogst.com", "biolink.info", "linkbio.co",
          "lovable.app", "mtrbio.com", "ecu.red"}
NOMBRES = set("""ALBERTO ALEJANDRA ALEJANDRO ALVARO ANA ANDREA ANDRES ANGEL ANTONIO BEATRIZ CARLA CARLOS CARMEN CESAR
CLAUDIA CRISTIAN DANIEL DANIELA DAVID DIEGO EDGAR EDUARDO ELIZABETH FABIOLA FERNANDA FERNANDO GABRIEL GABRIELA GIMENA JIMENA GONZALO
GUSTAVO HECTOR HUGO IVAN JAVIER JESSICA JORGE JOSE JUAN JULIO LAURA LUIS MARCELO MARCO MARIA MARIANA MARIO MATIAS
MAURICIO MIGUEL MONICA NATALIA OSCAR PABLO PAMELA PAOLA PATRICIA PEDRO RAFAEL RAMIRO RAUL RENE RICARDO ROBERTO RODRIGO
ROSA RUBEN SANDRA SERGIO SILVIA SOFIA VERONICA VICTOR VIVIANA WILSON""".split())
NEGOCIO = set("""STORE SHOP TIENDA BOUTIQUE IMPORT IMPORTACIONES MODA FASHION SPORT MOTORS AUTOS BOLIVIA SRL SA LTDA
FARMACIA LIBRERIA FERRETERIA MUEBLES JOYAS COMERCIAL DISTRIBUIDORA IMPORTADORA""".split())


def plano(t):
    t = unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode().upper()
    return " ".join(re.sub(r"[^A-Z0-9]+", " ", t.replace(".", " ")).split())


def clave(nombre):
    n = str(nombre or "")
    sin = re.sub(r"\([^)]*\)", " ", n)
    t = plano(sin if plano(sin) else n)
    t = re.sub(r" (BRA|SOCIEDAD)$", "", t) if "SOCIEDAD ANONIMA" in t else t
    t = re.sub(r"(?<=.) SUCURSAL\b.*", "", " ".join(FORMAS.sub(" ", t).split()))     # locales de una cadena
    p = t.split()
    if len(p) > 2 and p[-1] == "".join(x[0] for x in p[:-1] if x not in ("DE", "Y")):   # "... EXPRESS SAE"
        p = p[:-1]
    return " ".join(p)


def parece_persona(nombre):
    p = plano(nombre).split()
    if not p or p[0] in ("DR", "DRA", "LIC", "ING", "ABOG", "ARQ"):
        return True
    if re.search(r"EJECUTIV|ASESOR|DIRECTORA|CONSULTORA? DE|PERSONA NATURAL|CONFIDENCIAL|UNIPERSONAL", " ".join(p)):
        return True
    return 2 <= len(p) <= 4 and p[0] in NOMBRES and not NEGOCIO & set(p)


def generico(c):
    return all(x in GENERICAS or x.isdigit() for x in c.split())


def parecido(c, dominio):
    """¿Alguna palabra propia del nombre está en el dominio?"""
    base = dominio.split(".")[0].replace("-", "")
    return c.replace(" ", "").lower() in base or any(
        len(x) >= 3 and x not in GENERICAS and x.lower() in base for x in c.split())


def dec(x, d=1):
    return f"{x:,.{d}f}".replace(",", "_").replace(".", ",").replace("_", ".").removesuffix("," + "0" * d)


def dinero(x, moneda="Bs"):
    a, s = abs(x), "-" if x < 0 else ""
    if a >= 1e6:
        return f"{moneda} {s}{dec(a / 1e6)} millones"
    if a >= 1e3:
        return f"{moneda} {s}{dec(a / 1e3, 0)} mil"
    return f"{moneda} {s}{dec(a, 0)}"


def corto(t, n=60):
    t = " ".join(str(t).split())
    return t if len(t) <= n else t[:n - 1].rstrip() + "…"


def lista(valores, n=4, largo=40):
    """Los n más repetidos, separados por punto y coma."""
    c = Counter(str(v) for v in valores if pd.notna(v) and str(v) not in ("", "nan", "None"))
    return "; ".join(corto(v, largo) for v, _ in c.most_common(n))


def leer(ruta):
    r = RAIZ / f"{ruta}.parquet"
    if not r.exists():
        print(f"falta {r}")
        return pd.DataFrame()
    return pd.read_parquet(r)


# --- Cada fuente entrega registros: nombre, país, fuente, hechos (orden, hecho), series, monto, n ---

def reg(nombre, fuente, hechos, series=(), monto=0, n=1, pais="BO", orden=5, **extra):
    return dict(nombre=nombre, pais=pais, fuente=fuente, hechos=hechos, series=list(series), monto=monto, n=n,
                orden=orden, **extra)


def h(prio, t, v, f, tipo="leído"):
    return prio, dict(t=t, v=v, f=f, tipo=tipo)


def por_empresa(d, col="empresa", filtrar=True):
    """Grupos por clave, sin personas naturales ni asociaciones."""
    if not len(d):
        return
    n = d[col].fillna("").astype(str)
    ok = ~n.str.contains("PERSONA NATURAL|ASOCIACION ACCIDENTAL|SIN RAZÓN SOCIAL|sin nombre|^nan$|^$", case=False)
    if filtrar:
        ok &= ~n.str.upper().str.contains("UNIPERSONAL")
    for c, g in d[ok].groupby(n[ok].map(clave)):
        if c:
            yield g[col].mode()[0], g


def asfi():
    d = leer("empresas/asfi_emisores")
    d["cuenta"] = d.cuenta.str.strip().str.upper()
    cuentas = {"INGRESOS OPERACIONALES": "Ingresos operacionales", "RESULTADO NETO DE LA GESTIÓN": "Utilidad neta",
               "ACTIVO": "Activos", "INVENTARIOS": "Inventarios", "PATRIMONIO": "Patrimonio"}
    for nombre, g in por_empresa(d, filtrar=False):
        g = g[g.cuenta.isin(cuentas)].drop_duplicates(["corte", "cuenta"], keep="last")
        hechos, series, activo = [], [], 0
        for i, (c, t) in enumerate(cuentas.items()):
            x = g[g.cuenta == c].sort_values("corte")
            if not len(x):
                continue
            corte, bs = x.corte.iloc[-1], float(x.bs.iloc[-1])
            flujo = c in ("INGRESOS OPERACIONALES", "RESULTADO NETO DE LA GESTIÓN")
            hechos.append(h(i / 10, t + (" (acumulado de su gestión)" if flujo else ""), dinero(bs), f"ASFI, {corte}"))
            if c == "ACTIVO":
                activo = bs
            if len(x) > 1 and c != "PATRIMONIO":
                series.append(dict(t=t + (" (acumulado de la gestión)" if flujo else ""), u="Bs",
                                   p=[[p, round(float(v))] for p, v in zip(x.corte, x.bs)]))
        yield reg(nombre, "ASFI balances", hechos, series, activo, orden=0)


def senapi():
    d = leer("empresas/senapi_marcas")
    d = d[d.pais.isin(["BO", "PE"])]
    for pais, x in d.groupby("pais"):
        for nombre, g in por_empresa(x, "titular"):
            marcas = g.marca[~g.marca.str.startswith("(")]
            f = f"SENAPI, gacetas hasta {g.fecha_gaceta.max()}"
            yield reg(nombre, "SENAPI marcas", [
                h(3, "Marcas solicitadas", dec(len(g), 0), f),
                h(3.1, "Marcas (ejemplos)", lista(marcas, 5, 30), f),
                h(6, "Clases Niza", lista(g.clase_niza, 5), f)], n=len(g), pais=pais, orden=1)


def agemed():
    for nombre, g in por_empresa(leer("registros/agemed_registros")):
        fechas = g.fecha.str.extract(r"^(202\d-\d\d)", expand=False).dropna()
        f = f"AGEMED, aprobados hasta {fechas.max()}" if len(fechas) else "AGEMED, 2026"
        meses = fechas.value_counts().sort_index().tail(12)
        series = [dict(t="Registros sanitarios aprobados por mes", u="registros",
                       p=[[p, int(v)] for p, v in meses.items()])] if len(meses) > 1 else []
        yield reg(nombre, "AGEMED registros", [
            h(2, "Registros sanitarios aprobados", dec(len(g), 0), f),
            h(5, "Tipos de registro", lista(g.tipo, 3, 25), f)], series, n=len(g), orden=2)
    for nombre, g in por_empresa(leer("registros/agemed_precios")):
        precio = pd.to_numeric(g.precio_max_importador_bs, errors="coerce").median()
        f = "AGEMED, lista de precios máximos 2022"
        hechos = [h(3.5, "Productos con precio máximo", dec(len(g), 0), f),
                  h(4, "Productos (ejemplos)", lista(g.comercial, 4, 25), f),
                  h(7, "Países de origen", lista(g.pais, 3, 20), f)]
        if pd.notna(precio):
            hechos.append(h(8, "Precio máximo de importador, mediana", f"Bs {dec(precio, 2)}", f, "cálculo"))
        yield reg(nombre, "AGEMED precios", hechos, n=len(g), orden=2)
    for nombre, g in por_empresa(leer("registros/agemed_certificadas")):
        v = g[g.estado.str.match("Vigente|Fecha de validez ampliada")]
        f = f"AGEMED, {g.bajado.max()}"
        yield reg(nombre, "AGEMED certificadas", [
            h(4.5, "Certificaciones BPM/BPA vigentes", f"{len(v)} de {len(g)} listadas" +
              (f" ({lista(v.certificacion, 2)})" if len(v) else ""), f),
            h(6, "Actividad", lista(g.actividad, 2, 60), f),
            h(7, "Departamentos", lista(g.departamento, 4, 20), f)], n=len(g), orden=2)


def sicoes():
    d = leer("registros/sicoes_resueltos")
    d["bs"] = pd.to_numeric(d.monto_bs.str.replace(" ", ""), errors="coerce")
    d["fecha"] = pd.to_datetime(d.fecha_resolucion, format="%d/%m/%Y", errors="coerce")
    for nombre, g in por_empresa(d, "proveedor"):
        f = f"SICOES, resueltos 2025 a {g.fecha.max():%m-%Y}"
        yield reg(nombre, "SICOES resueltos", [
            h(2.5, "Contratos con el Estado resueltos (cortados antes de terminar)", dec(len(g), 0), f),
            h(2.6, "Monto de esos contratos", dinero(g.bs.sum()), f, "cálculo"),
            h(5.5, "Entidades", lista(g.entidad, 2, 60), f),
            h(6.5, "Causante según SICOES", lista(g.causante, 2, 40), f)], monto=g.bs.sum(), n=len(g), orden=3)


def empleo():
    d = leer("senales/empleo")
    d = d[~d.empresa.fillna("").map(parece_persona)]
    for nombre, g in por_empresa(d):
        f = f"Trabajito, {g.leido.max()}"
        yield reg(nombre, "Anuncios de empleo", [
            h(4.2, "Anuncios de empleo leídos", dec(len(g), 0), f),
            h(7, "Cargos buscados (ejemplos)", lista(g.cargo, 3, 45), f),
            h(8, "Departamentos", lista(g.departamento, 3, 20), f)], n=len(g), orden=4)


def importadores():
    for nombre, g in por_empresa(leer("importadores/oea")):
        yield reg(nombre, "Aduana OEA", [h(4.3, "Operador autorizado por la Aduana",
                  corto(f"{lista(g.tipo, 2)} ({lista(g.estado, 1)})", 80), "Aduana de Bolivia, lista OEA")], orden=2)
    for nombre, g in por_empresa(leer("importadores/vinculos"), "empresa_bolivia"):
        meses = f"embarques {g.mes.min()} a {g.mes.max()}"
        v = (f"{dinero(g.fob.sum(), 'USD')} FOB desde {lista(g.pais, 2).title()}. "
             "Vínculo por nombre, la aduana no nombra al comprador")
        yield reg(nombre, "Cruce de embarques", [h(1.5, "Embarques que podrían ser suyos", v,
                  f"SUNAT Perú / Aduana Paraguay, {meses}", "supuesto")], orden=6)
    e = leer("importadores/estimacion_medicamentos")
    for nombre, g in por_empresa(e):
        x = g.iloc[0]
        yield reg(nombre, "Estimación medicamentos", [h(1.6, "Importación de medicamentos estimada (sin validar)",
                  f"{dinero(x.central, 'USD')} (entre {dinero(x.minimo, 'USD')} y {dinero(x.maximo, 'USD')})",
                  f"Reparto del total INE {int(x.anio)} entre registros AGEMED", "supuesto")], orden=6)


def nandina_nombres():
    """Nombres del INE. Perú y Bolivia comparten 8 dígitos (NANDINA); más allá, cada país subdivide distinto."""
    r = {}
    for ruta in sorted((RAIZ / "importaciones").glob("ine_*.parquet")):
        d = pd.read_parquet(ruta, columns=["nandina", "desnan"]).drop_duplicates("nandina")
        for cod, nombre in zip(d.nandina.astype(str).str.zfill(10), d.desnan):
            r[cod[:8]] = r[cod[:6]] = nombre
    return r


def peru():
    d = leer("importadores/peru_bolivia")
    d = d[d.fecha >= "2026"]
    nombres = nandina_nombres()
    for nombre, g in por_empresa(d, "exportador"):
        total = g.fob.sum()
        f = f"SUNAT Perú, embarques {g.fecha.min()[:6]} a {g.fecha.max()[:6]} (cobertura parcial)"
        top = g.groupby(g.nandina.str[:8]).fob.sum().nlargest(3)
        hechos = [h(1, "Ventas a Bolivia (FOB)", dinero(total, "USD"), f, "cálculo")]
        for i, (cod, v) in enumerate(top.items()):
            # sin nombre se muestra el código: la descripción libre trae RUC y nombres de terceros
            producto = nombres.get(cod) or nombres.get(cod[:6]) or f"Partida {cod}"
            hechos.append(h(2 + i / 10, f"Producto principal {i + 1}",
                            f"{corto(producto.capitalize(), 55)}: {dinero(v, 'USD')}", f, "cálculo"))
        meses = g.groupby(g.fecha.str[:6]).fob.sum()
        series = [dict(t="Ventas a Bolivia por mes de embarque (incompleto)", u="USD",
                       p=[[f"{p[:4]}-{p[4:]}", round(v)] for p, v in meses.tail(12).items()])] if len(meses) > 1 else []
        yield reg(nombre, "SUNAT Perú", hechos, series, total * CAMBIO, len(g), pais="PE", orden=3)


def comercios():
    d = leer("universo/comercios")
    d = d[d.nombre.notna() & ~d.nombre.fillna("").map(parece_persona)].copy()
    d["c"] = d.nombre.map(clave)
    d = d[d.c != ""]
    d["sitio"] = d.dominio.where(~d.dominio.isin(AJENOS) & d.dominio.notna())
    propio = pd.Series({(s, c): parecido(c, s) for s, c in zip(d.sitio, d.c) if pd.notna(s)}, dtype=bool)
    # un dominio con 3 o más nombres y ninguno parecido es un directorio
    directorio = {s for s, x in propio.groupby(level=0) if len(x) >= 3 and not x.any()}
    d.loc[d.sitio.isin(directorio), "sitio"] = None
    d["une"] = [s if pd.notna(s) and parecido(c, s) else None for s, c in zip(d.sitio, d.c)]
    d = d[~d.c.map(generico) | d.une.notna()]
    for c, g in d.groupby("c"):
        redes = sorted({r for x in g.redes if x is not None for r in x})
        sitio = next(iter(g.sitio.dropna().mode()), None)
        yield reg(g.nombre.mode()[0], "Overture comercios", [], n=len(g), orden=7, sitio=sitio,
                  une=next(iter(g.une.dropna().mode()), None), redes=redes, sucursales=len(g),
                  municipios=list(g.municipio), rubros=list(g.rubro_fino))


FUENTES = (asfi, senapi, agemed, sicoes, empleo, importadores, peru, comercios)


def agrupar(registros):
    """Une por (país, clave) y por dominio."""
    padre = {}

    def raiz(x):
        padre.setdefault(x, x)
        while padre[x] != x:
            padre[x] = padre[padre[x]]
            x = padre[x]
        return x

    for r in registros:
        r["clave"] = clave(r["nombre"])
        a = raiz((r["pais"], r["clave"]))
        if r.get("une"):
            padre[raiz((r["pais"], "dominio " + r["une"]))] = a
    grupos = defaultdict(list)
    for r in registros:
        grupos[raiz((r["pais"], r["clave"]))].append(r)
    return grupos.values()


def ficha(g):
    g = sorted(g, key=lambda r: (r["orden"], -r["n"]))
    hechos = [x for r in g for x in r["hechos"]]
    fuentes = list(dict.fromkeys(r["fuente"] for r in g))
    o = [r for r in g if r["fuente"] == "Overture comercios"]
    sitio = next((r["sitio"] for r in o if r["sitio"]), None)
    sucursales = sum(r["sucursales"] for r in o)
    if o and len(fuentes) == 1 and not sitio and sucursales < 2 and not any(r["redes"] for r in o):
        return None
    if o:
        f = "Overture Maps, dic. 2026"
        redes = sorted({x for r in o for x in r["redes"]})
        hechos.append(h(3.8 if sucursales > 1 else 6.2, "Locales visibles en el mapa", dec(sucursales, 0), f))
        for t, campo, p in (("Municipios", "municipios", 4.6), ("Rubro", "rubros", 4.7)):
            v = lista([x for r in o for x in r[campo] if x != "sin_detalle"], 3, 35).replace("_", " ")
            if v:
                hechos.append(h(p, t, v, f))
        for red in ("facebook", "instagram", "tiktok"):
            cuentas = [x.split("/", 1)[1] for x in redes if x.startswith(red + "/")]
            if cuentas:
                url = f"{red}.com/{'@' if red == 'tiktok' else ''}{cuentas[0]}"
                mas = f" (y {len(cuentas) - 1} más)" if len(cuentas) > 1 else ""
                hechos.append(h(4.8, red.title(), corto(url, 70) + mas, f))
    hechos = [x for _, x in sorted(hechos, key=lambda x: x[0]) if x["v"]][:12]
    series = [s for r in g for s in r["series"]][:4]
    j = lambda x: json.dumps(x, ensure_ascii=False, separators=(",", ":"))
    while len(j(hechos).encode()) + len(j(series).encode()) >= MAX_JSON:
        if len(series) > 2:
            series.pop()
        else:
            hechos.pop()
    monto = max(r["monto"] for r in g)
    registros = sum(r["n"] for r in g if r["fuente"] != "Overture comercios")
    peso = (10 * len(fuentes) + math.log10(1 + max(monto, 0)) + 2 * math.log2(1 + registros)
            + 2 * math.log2(max(sucursales, 1)) + bool(sitio))
    nombre = re.sub(r"\s+", " ", g[0]["nombre"]).strip(" \"'-,;")
    if "Overture comercios" == g[0]["fuente"]:
        nombre = re.sub(r"(?i)(?<=\w)[\s,|(–-]+sucursal\b.*", "", nombre)
    if nombre.count('"') % 2:
        nombre = nombre.replace('"', "")
    return dict(empresa=corto(nombre, 100), clave=g[0]["clave"], pais=g[0]["pais"], sitio=sitio, fuentes=fuentes,
                hechos=j(hechos), series=j(series), peso=round(peso, 2))


def armar():
    registros = [r for f in FUENTES for r in f()]
    d = pd.DataFrame([x for g in agrupar(registros) if (x := ficha(g))])
    d = d.sort_values(["peso", "empresa"], ascending=[False, True]).reset_index(drop=True)
    d.to_parquet(SALIDA, index=False, compression="zstd")
    print(pd.Series([x for f in d.fuentes for x in f]).value_counts().to_string())
    print(f"total {len(d):,} empresas ({d.pais.value_counts().to_dict()}); con 2 o más fuentes "
          f"{(d.fuentes.map(len) >= 2).sum()}; {SALIDA.stat().st_size / 1e6:.1f} MB; "
          f"JSON máximo {max(len(a.encode()) + len(b.encode()) for a, b in zip(d.hechos, d.series))} bytes")


def prueba():
    assert clave("SOUTH AMERICAN EXPRESS S.A. (SAE S.A.)") == clave("South American Express S.A. SAE S.A.") \
        == "SOUTH AMERICAN EXPRESS"
    assert clave("Farmacorp - Sucursal Sucre") == "FARMACORP"
    assert clave("Droguería Inti S.A.") == clave("DROGUERIA INTI SA") == "DROGUERIA INTI"
    assert parece_persona("Juan Pérez Mamani") and not parece_persona("Carla Moda Store")
    assert proveedor("Juan Pérez") == "PERSONA NATURAL" and generico(clave("Farmacia La Paz"))
    assert dinero(12_300_000) == "Bs 12,3 millones" and dinero(45_200) == "Bs 45 mil"
    base = dict(pais="BO", fuente="x", hechos=[], series=[], monto=0, n=1, orden=1)
    g = agrupar([dict(base, nombre="Acme SRL"), dict(base, nombre="ACME", une="acme.bo"),
                 dict(base, nombre="Acme Norte", une="acme.bo"), dict(base, nombre="Acme", pais="PE")])
    assert sorted(map(len, g)) == [1, 3]
    print("prueba: bien")


if __name__ == "__main__":
    prueba() if sys.argv[1:] == ["prueba"] else armar()
