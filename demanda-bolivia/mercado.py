"""Tamaño de mercado en Bolivia con datos públicos, y medida de su error.

  python mercado.py preparar                  convierte importaciones 2004-2023 y exportaciones (una vez, lento)
  python mercado.py producto 2523 [--mensual] [--reparto departamento|municipio] [--base poblacion|hogares|celular]
  python mercado.py validar                   error contra parque automotor, ventas de cemento y de combustibles
  python mercado.py aplicar                   celulares y audífonos 2024-2026
  python mercado.py pronostico                1 a 6 meses, contra dos reglas simples
  python mercado.py prueba

consumo aparente = producción + importación - exportación
Etiquetas: [dato] leído de la fuente, [cálculo] propio, [supuesto].
La diferencia con lo que declaran los socios NO es una medida de contrabando.
"""
import json
import re
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import python_calamine
from sklearn.linear_model import RidgeCV

import importaciones as imp

RAIZ = Path(__file__).parent / "datos"
SALIDA = RAIZ / "mercado"
INE = RAIZ / "ine"

# ---------------------------------------------------------------- SUPUESTOS (todos aquí)
BARRIL_L = 158.987
DENSIDAD = {"gasolina": 0.74, "diesel": 0.84}                 # kg por litro
KG_VEHICULO = {"8703": 1550, "87042": 2500, "87043": 2500, "8704": 9000, "8702": 3500, "87012": 7500}
KG_MOTO = 115                                                 # China declara 106 (2019) y 123 (2024)
SIN_INTERMEDIARIOS = (152, 604, 344)   # Chile, Perú, Hong Kong: pueden repetir mercadería china
# Celulares: (bajo, central, alto)
CEL_PROPIO = (0.75, 0.85, 0.90)        # de quienes usan celular, cuántos tienen equipo propio
CEL_INTELIGENTE = (0.80, 0.85, 0.90)   # parte de los equipos nuevos que son 851713
CEL_VIDA = (4.0, 3.0, 2.5)             # años que dura un equipo
AUD_KG = (0.15, 0.106, 0.06)           # kg por audífono para bajo, central, alto (China declara 0.106)
# cuadros del INE
CEMENTO = dict(produccion="KO5oEVNveSsP3Qm", ventas="KkklD3dMnq2McoL", demanda="8Zv5IDKUwWjvsDI")
REFINADOS_PROD, REFINADOS_VENTA = "jRaBIT85FZiuu3P", "IodKCbYLku1WFLu"
COL_REFINADO = {"gasolina": 1, "diesel": 6}
PARQUE, PRECIOS, POBLACION, HOGARES = "3719r540c6SBqi1", "9PiUJcESUttq3tK", "B8S37XM25QjG5FX", "cXdE2zsWkofQkmG"
USO_CEL = "vkCvWQMAlncaBIH"
MESES = "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split()


def celdas(codigo, hoja=None):
    d = duckdb.sql(f"select * from read_parquet('{INE}/celdas/{codigo}.parquet')").df()
    d = d[d.hoja == (hoja or d.hoja.iloc[0])]
    return d.pivot(index="fila", columns="columna", values="valor")


def numero(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return np.nan


def serie(codigo, columna=None):
    """Cuadro del INE con una fila por año (total) seguida de sus meses. mes=0 es el total anual."""
    p, anio, filas = celdas(codigo), None, []
    columna = p.columns[-1] if columna is None else columna
    for _, r in p.iterrows():
        t = str(r[0]).strip().lower()
        m = re.match(r"((?:19|20)\d\d)(\.0|\s*\(p\))?$", t)
        if m:
            anio = int(m[1])
            filas.append((anio, 0, numero(r[columna])))
        elif anio and t in MESES:
            filas.append((anio, MESES.index(t) + 1, numero(r[columna])))
    return pd.DataFrame(filas, columns=["anio", "mes", "valor"])


# ---------------------------------------------------------------- datos
def preparar():
    SALIDA.mkdir(parents=True, exist_ok=True)
    b = pd.read_csv(INE / "bajados.csv").dropna(subset=["archivo"]).drop_duplicates("codigo", keep="last")
    faltan = []
    for anio in range(2004, 2024):
        destino = SALIDA / f"ine_{anio}.parquet"
        if destino.exists():
            continue
        f = b[b.archivo.str.fullmatch(rf"(?i)importaciones[ _]{anio}p?\.xlsx")]
        if len(f):
            imp.convertir_ine(INE / "crudos" / f"{f.codigo.iloc[0]}.xlsx", destino)
            print("importaciones", anio, flush=True)
        else:
            faltan.append(anio)
    for anio in faltan:          # no está en datos/ine: se baja del enlace que publica el INE
        for texto, url in imp.enlaces(imp.INE):
            if re.match(rf"IMPORTACIONES.*?{anio}", texto):
                crudo = SALIDA / "crudos" / f"ine_{anio}.xlsx"
                imp.bajar_archivo(url, crudo)
                imp.convertir_ine(crudo, SALIDA / f"ine_{anio}.parquet")
                print("importaciones", anio, "bajado", flush=True)
                break
    partes = []
    for r in b[b.archivo.str.match(r"(?i)exportaciones[ _](ene.*?)?20(0[4-9]|1\d|2\d)p?\s*\.xlsx")].itertuples():
        libro = python_calamine.CalamineWorkbook.from_path(str(INE / "crudos" / f"{r.codigo}.xlsx"))
        for hoja in libro.sheet_names:      # algunos libros traen antes una tabla resumen
            filas = libro.get_sheet_by_name(hoja).to_python()
            n = next((i for i, f in enumerate(filas[:20]) if "NANDINA" in f), None)
            if n is not None:
                break
        d = pd.DataFrame(filas[n + 1:], columns=filas[n])
        peso = "KILNET" if "KILNET" in d else "KILBRU"
        d = d[["GESTION", "MES", "NANDINA", peso, "VALOR"]].set_axis(["gestion", "mes", "nandina", "kilos", "fob"], axis=1)
        d[["gestion", "mes", "kilos", "fob"]] = d[["gestion", "mes", "kilos", "fob"]].apply(pd.to_numeric, errors="coerce")
        d["nandina"] = d.nandina.astype(str).str.strip()
        partes.append(d.dropna(subset=["gestion"]).groupby(["gestion", "mes", "nandina"], as_index=False)[["kilos", "fob"]].sum())
        print("exportaciones", r.archivo, flush=True)
    pd.concat(partes).to_parquet(SALIDA / "exportaciones.parquet", index=False)


def abrir():
    if not (SALIDA / "exportaciones.parquet").exists():
        sys.exit("Primero: python mercado.py preparar")
    c = duckdb.connect()
    archivos = [str(p) for p in sorted(SALIDA.glob("ine_*.parquet")) + sorted((RAIZ / "importaciones").glob("ine_*.parquet"))]
    c.execute(f"create table imp as select gestion, mes, nandina, desnan, despai, kilos, fro, fob from read_parquet({archivos}, union_by_name=true)")
    c.execute(f"create table exp as select * from read_parquet('{SALIDA}/exportaciones.parquet')")
    return c


def filtro(codigo):
    """Uno o varios prefijos separados por coma; 'gasolina' y 'diesel' se filtran por descripción."""
    if codigo == "gasolina":
        return "(nandina like '2710%' and upper(desnan) like 'GASOLINA%' and upper(desnan) not like '%AVIA%')"
    if codigo == "diesel":
        return "(nandina like '2710%' and regexp_matches(upper(desnan), '^(GASOIL|GAS OIL|DI[EÉ]SEL)'))"
    f = "(" + " or ".join(f"nandina like '{p}%'" for p in codigo.split(",") if p.isdigit()) + ")"
    return f + " and nandina not like '252310%'" if codigo == "2523" else f      # el clinker es insumo


def flujos(c, codigo):
    """Importación y exportación por mes: toneladas y miles de USD."""
    w = filtro(codigo)
    cods = [r[0] for r in c.sql(f"select distinct nandina from imp where {w}").fetchall()]
    wx = filtro(codigo) if codigo not in DENSIDAD else ("(nandina in (" + ",".join(f"'{x}'" for x in cods) + "))" if cods else "false")
    i = c.sql(f"select gestion anio, mes, sum(kilos)/1000 imp_t, sum(fro)/1000 cif_miles from imp where {w} group by 1,2").df()
    e = c.sql(f"select gestion anio, mes, sum(kilos)/1000 exp_t, sum(fob)/1000 exp_miles from exp where {wx} group by 1,2").df()
    return i.merge(e, on=["anio", "mes"], how="left").fillna({"exp_t": 0, "exp_miles": 0}).astype({"anio": int, "mes": int}).sort_values(["anio", "mes"])


def produccion(codigo):
    """Toneladas producidas en el país, solo para los productos con cuadro conocido."""
    if codigo == "2523":
        return serie(CEMENTO["produccion"]).rename(columns={"valor": "prod_t"})
    if codigo in DENSIDAD:
        d = serie(REFINADOS_PROD, COL_REFINADO[codigo])
        d["prod_t"] = d.pop("valor") * 1000 * BARRIL_L * DENSIDAD[codigo] / 1000      # miles de barriles a t
        return d


def aparente(c, codigo, mensual=False):
    f = flujos(c, codigo)
    if not len(f):
        return f.assign(prod_t=[], consumo_t=[], meses=[])
    fin = c.sql("select max(make_date(gestion, mes, 1)) from imp").fetchall()[0][0]
    cal = pd.date_range(f"{f.anio.iloc[0]}-{f.mes.iloc[0]}-01", fin, freq="MS")      # un mes sin importar vale cero
    d = pd.DataFrame({"anio": cal.year, "mes": cal.month}).merge(f, on=["anio", "mes"], how="left").fillna(0)
    p = produccion(codigo)
    if p is None:
        d["prod_t"] = 0.0
    else:
        d = d.merge(p[p.mes > 0], on=["anio", "mes"], how="left")       # sin dato de producción queda vacío
    cols = ["prod_t", "imp_t", "exp_t", "cif_miles"]
    if not mensual:
        d = d.groupby("anio")[cols].sum(min_count=1).assign(meses=d.groupby("anio").size()).reset_index()
    d["consumo_t"] = d.prod_t + d.imp_t - d.exp_t
    return d


def socios(codigo6, anio):
    """Lo que cada país declara haber exportado a Bolivia (Comtrade), con cantidad y peso. Se guarda en disco."""
    f = SALIDA / f"comtrade_{codigo6}_{anio}.json"
    if not f.exists():
        d = imp.comtrade("/public/v1/preview/C/A/HS", partnerCode=imp.BOLIVIA, cmdCode=codigo6, flowCode="X", period=anio)["data"]
        f.write_text(json.dumps([x for x in d if x["motCode"] == 0 and x["partner2Code"] == 0 and x["customsCode"] == "C00"]))
    return pd.DataFrame(json.loads(f.read_text()), columns=["reporterCode", "qty", "netWgt", "isQtyEstimated", "primaryValue"])


def brecha(c, codigo6, anio):
    """Cuánto más declaran los socios que Bolivia (FOB). Devuelve (factor sin intermediarios, factor con todos)."""
    s = socios(codigo6, anio)
    bol = c.sql(f"select sum(fob) from imp where gestion={anio} and {filtro(codigo6)}").fetchall()[0][0]
    if not bol or not len(s):
        return 1.0, 1.0
    return (max(1.0, s[~s.reporterCode.isin(SIN_INTERMEDIARIOS)].primaryValue.sum() / bol),
            max(1.0, s.primaryValue.sum() / bol))


# ---------------------------------------------------------------- reparto
def territorio(nivel="departamento"):
    """Población, hogares y hogares con celular del Censo 2024 (dato leído)."""
    def leer(codigo, columnas):
        p = celdas(codigo)
        if nivel == "departamento":
            p = p[(p[1] == "Departamento") & ~p[5].isin(["Urbana", "Rural"])]
            claves = [2]
        else:
            p = p[p[1].astype(str).str.startswith("Municipio") & ~p[5].isin(["Urbana", "Rural"])]
            claves = [2, 3, 4]
        d = p[claves + list(columnas)].rename(columns={2: "departamento", 3: "provincia", 4: "municipio", **columnas})
        for n in ("departamento", "provincia", "municipio"):
            if n in d:
                d[n] = d[n].astype(str).str.strip()
        for n in columnas.values():
            d[n] = d[n].map(numero)
        return d
    a = leer(POBLACION, {6: "poblacion"})
    b = leer(HOGARES, {24: "hogares", 34: "celular"})
    return a.merge(b, on=[x for x in ("departamento", "provincia", "municipio") if x in a])


def producto(codigo, mensual=False, reparto=None, base="poblacion"):
    c = abrir()
    d = aparente(c, codigo, mensual)
    if not len(d):
        sys.exit("Sin importaciones con ese código")
    if produccion(codigo) is None:
        print("[supuesto] sin producción nacional conocida: se toma 0. Si el país lo produce, el consumo queda corto.")
    if not mensual and re.fullmatch(r"\d{6,}", codigo):
        ultimo = d[(d.anio >= 2022) & (d.meses == 12)].anio
        factores = {a: brecha(c, codigo[:6], a)[0] for a in ultimo}
        d["consumo_alto_t"] = d.consumo_t + d.imp_t * (d.anio.map(factores) - 1)      # [cálculo] posible entrada no declarada
    d.to_csv(SALIDA / f"producto_{codigo}{'_mensual' if mensual else ''}.csv", index=False)
    print("t = toneladas [dato: importación, exportación, producción]; consumo [cálculo]; valor en miles de USD CIF")
    print(d.tail(15).round(1).to_string(index=False))
    if reparto:
        t = territorio(reparto)
        ult = d[d.meses == 12].iloc[-1] if not mensual else d.iloc[-1]
        t["consumo_t"] = ult.consumo_t * t[base] / t[base].sum()
        t.to_csv(SALIDA / f"reparto_{codigo}_{reparto}.csv", index=False)
        print(f"\n[supuesto] reparto de {ult.anio:.0f} en proporción a: {base}")
        print(t.sort_values("consumo_t", ascending=False).head(12).round().to_string(index=False))


# ---------------------------------------------------------------- validación
def parque():
    """Parque automotor por año: motos y resto (dato leído, suma de clases)."""
    p = celdas(PARQUE)
    fila_anios = next(r for _, r in p.iterrows() if numero(r[1]) == 2003)
    anios = {col: int(numero(v)) for col, v in fila_anios.items() if 2003 <= numero(v) < 2030}
    p["clase"] = p[0].astype(str).str.strip()
    total = p[p.clase.str.upper() == "TOTAL"].iloc[0]
    clases = p[~p.clase.str.upper().isin(["TOTAL", "PARTICULAR", "PÚBLICO", "OFICIAL"]) & p[1].map(numero).notna()
               & ~p.clase.isin(["nan"]) & (p.index > total.name)]
    d = pd.DataFrame({a: {"motos": clases[clases.clase.str.startswith("Moto")][c].map(numero).sum(),
                          "tri": clases[clases.clase.str.match("Trim|Cuadra")][c].map(numero).sum(),
                          "clases": clases[c].map(numero).sum(), "total": numero(total[c])} for c, a in anios.items()}).T
    assert (abs(d.clases - d.total) <= 0.001 * d.total).all(), "las clases del parque no suman el total"
    d["vehiculos"] = d.total - d.motos - d.tri
    return d


def unidades_importadas(c):
    casos = " ".join(f"when nandina like '{k}%' then {v}" for k, v in sorted(KG_VEHICULO.items(), key=lambda x: -len(x[0])))
    d = c.sql(f"""select gestion anio,
        sum(case when nandina like '8711%' and nandina not like '871160%' then kilos / {KG_MOTO} end) motos,
        sum(case when nandina like '870310%' or nandina like '870410%' or nandina like '8711%' then null
            {casos} end) filter (where regexp_matches(nandina, '^(8703|8704|8702|87012)')) as vehiculos_kg,
        sum(kilos / case when nandina like '870310%' or nandina like '870410%' then null {casos} end)
            filter (where regexp_matches(nandina, '^(8703|8704|8702|87012)')) as vehiculos
        from imp group by 1 order by 1""").df()
    return d.drop(columns="vehiculos_kg").set_index("anio")


def validar():
    c = abrir()
    filas = []
    def agregar(prod, anio, estimado, real):
        if pd.notna(estimado) and pd.notna(real) and real > 0:
            filas.append(dict(producto=prod, anio=int(anio), estimado=estimado, real=real, error_pct=100 * (estimado / real - 1)))      # cemento: ver abajo, casi no prueba el método

    pq, u = parque(), unidades_importadas(c)
    for tipo in ("motos", "vehiculos"):
        alta = pq[tipo].diff()
        completos = [a for a in u.index if a <= 2025 and a in alta.index and pd.notna(alta[a])]
        for a in completos:
            agregar(tipo, a, u[tipo][a], alta[a])
            previos = [x for x in completos if x < a][-5:]      # factor aprendido solo con años anteriores
            if len(previos) == 5:
                agregar(tipo + " (calibrado)", a, u[tipo][a] * np.median([alta[x] / u[tipo][x] for x in previos]), alta[a])

    for nombre, cod in (("cemento", "2523"), ("gasolina", "gasolina"), ("diesel", "diesel")):
        d = aparente(c, cod)
        d = d[d.meses == 12]
        if nombre == "cemento":
            real = serie(CEMENTO["ventas"])
            real = real[real.mes == 0].set_index("anio").valor
        else:
            r = serie(REFINADOS_VENTA, COL_REFINADO[cod])
            real = r[r.mes == 0].set_index("anio").valor * BARRIL_L * DENSIDAD[cod] / 1000
        for x in d.itertuples():
            agregar(nombre, x.anio, x.consumo_t, real.get(x.anio, np.nan))
    t = pd.DataFrame(filas)
    t.to_csv(SALIDA / "validacion.csv", index=False)
    print("Error = estimado / real - 1, en %. Motos y vehículos: unidades; resto: toneladas.")
    print(t[t.anio >= 2016].pivot_table(index="anio", columns="producto", values="error_pct").round(0).to_string())
    res = t.groupby("producto").apply(lambda g: pd.Series({
        "años": len(g), "desde": g.anio.min(), "hasta": g.anio.max(), "sesgo_mediano": g.error_pct.median(),
        "error_abs_mediano": g.error_pct.abs().median(), "p80_abs": g.error_pct.abs().quantile(.8),
        "p80_abs_2016+": g[g.anio >= 2016].error_pct.abs().quantile(.8),
        "acumulado_2016+": 100 * (g[g.anio >= 2016].estimado.sum() / g[g.anio >= 2016].real.sum() - 1)}), include_groups=False)
    res.to_csv(SALIDA / "validacion_resumen.csv")
    print("\n" + res.round(1).to_string())

    # las ventas del INE son de las fábricas: no incluyen lo importado. Por eso el error del cemento comprueba la producción, no el consumo aparente
    d = aparente(c, "2523").set_index("anio")
    d = d[(d.meses == 12) & (d.index >= 2009)]
    e = ((d.prod_t - d.exp_t) / serie(CEMENTO["ventas"]).query("mes == 0").set_index("anio").valor - 1).dropna()
    print(f"\nCemento sin contar importación (producción - exportación vs ventas), 2009-2025: error mediano {100 * e.abs().median():.1f}%, "
          f"p80 {100 * e.abs().quantile(.8):.1f}%")

    # Mensual: cemento
    m = aparente(c, "2523", mensual=True).merge(serie(CEMENTO["ventas"]).query("mes > 0"), on=["anio", "mes"])
    e = (m.consumo_t / m.valor - 1).abs()[m.anio >= 2016].dropna()
    print(f"\nCemento por mes 2016+: error absoluto mediano {100 * e.median():.1f}%, p80 {100 * e.quantile(.8):.1f}%")
    dem = serie(CEMENTO["demanda"]).query("mes == 0").set_index("anio").valor
    d = aparente(c, "2523").set_index("anio")
    e = (d[d.meses == 12].consumo_t / dem - 1).dropna()
    print("Contra 'cantidad demandada' del INE:", {int(a): f"{100 * v:+.1f}%" for a, v in e.tail(6).items()})

    # reparto por departamento: el de cemento tiene verdad publicada
    nombres = ["Chuquisaca", "La Paz", "Cochabamba", "Oruro", "Potosí", "Tarija", "Santa Cruz", "Beni", "Pando"]   # columnas 1 a 9 del cuadro
    real = pd.Series({n: serie(CEMENTO["demanda"], i + 1).query("anio == 2025 and mes == 0").valor.iloc[0] for i, n in enumerate(nombres)})
    ter = territorio().set_index("departamento").loc[nombres]
    print("\nReparto por departamento contra la demanda de cemento 2025: error de cada departamento, %")
    e = pd.DataFrame({b: 100 * (ter[b] / ter[b].sum() / (real / real.sum()) - 1) for b in ("poblacion", "hogares", "celular")})
    e.to_csv(SALIDA / "validacion_reparto.csv")
    print(e.round().to_string())
    print("Error absoluto mediano:", e.abs().median().round(1).to_dict(), "peor:", e.abs().max().round().to_dict())

    # (c) empresa con ingresos publicados: solo coherencia de precio
    v = serie(CEMENTO["ventas"], 1)      # columna Chuquisaca = planta de Fancesa [supuesto]
    t12 = v[((v.anio == 2025) & (v.mes >= 4)) | ((v.anio == 2026) & (v.mes.between(1, 3)))].valor.sum()
    bs = duckdb.sql(f"""select bs from '{RAIZ}/empresas/asfi_emisores.parquet' where codigo='FAN' and corte='2026-03'
        and cuenta='Ingresos Operacionales'""").fetchall()[0][0]
    minorista = precio("Cemento gris portland", 2025) * 20
    print(f"\nFancesa abr25-mar26: ingresos {bs / 1e6:.0f} millones Bs (ASFI) / {t12:,.0f} t (INE) = {bs / t12:.0f} Bs/t implícitos; "
          f"precio al consumidor 2025 {minorista:.0f} Bs/t (IPC). No mide error: solo que el orden de magnitud cuadra.")


def precio(variedad, anio):
    """Precio promedio al consumidor en Bs, media de las ciudades del cuadro del INE."""
    d = duckdb.sql(f"select * from '{INE}/celdas/{PRECIOS}.parquet'").df()
    valores = []
    for _, g in d.groupby("hoja"):
        for f in g[g.valor == variedad].fila:
            r = g[(g.fila == f)].set_index("columna").valor
            ini = 4 + 12 * (anio - 2018)
            valores.append(np.nanmean([numero(r.get(k)) for k in range(ini, ini + 12)]))
    return float(np.nanmean(valores))


# ---------------------------------------------------------------- celulares y audífonos
def aplicar():
    c = abrir()
    uso = celdas(USO_CEL)
    anios = {int(numero(v)): k for k, v in uso.loc[3].items() if numero(v) > 2000}
    usuarios = {a: numero(uso.loc[5, anios[a]]) * 1000 * numero(uso.loc[6, anios[a]]) / 100 for a in (2024, 2025)}
    usuarios[2026] = usuarios[2025]      # [supuesto] la encuesta de 2026 no existe todavía
    # kg y USD por unidad: lo que declara China, con cantidad no estimada (dato leído)
    china = {}
    for cod in ("851713", "851714", "851830"):
        s = pd.concat([socios(cod, a) for a in (2024, 2025)])
        s = s[(s.reporterCode == 156) & ~s.isQtyEstimated.astype(bool)]
        china[cod] = (s.netWgt.sum() / s.qty.sum(), s.primaryValue.sum() / s.qty.sum())
    filas = []
    for cod, nombre, variedad in (("851713", "celular inteligente", "Aparato telefónico móvil/celular"),
                                  ("851714", "otros celulares", None), ("851830", "audífonos", "Audífonos para celular")):
        d = aparente(c, cod).set_index("anio")
        kg, usd = china[cod]
        for a in (2024, 2025, 2026):
            t, cif = d.imp_t[a] - d.exp_t[a], d.cif_miles[a]
            if a == 2026:   # [supuesto] nov-dic crecen como ene-oct
                m = aparente(c, cod, mensual=True)
                ult = m[m.anio == 2026].mes.max()
                prev = m[(m.anio == 2025)]
                k = m[(m.anio == 2026)].consumo_t.sum() / prev[prev.mes <= ult].consumo_t.sum()
                t += prev[prev.mes > ult].consumo_t.sum() * k
                cif += prev[prev.mes > ult].cif_miles.sum() * k
            sin_int, todos = brecha(c, cod, min(a, 2025))
            reg = t * 1000 / kg
            fila = dict(producto=nombre, codigo=cod, anio=a, metodo="registrado", bajo=reg,
                        central=reg * (1 + sin_int) / 2, alto=reg * todos, valor_cif_miles=cif)
            if cod == "851830":       # el peso por unidad es lo que más pesa
                u = [t * 1000 / AUD_KG[0], reg * (1 + sin_int) / 2, t * 1000 / AUD_KG[2] * todos]
                p = precio(variedad, a)
                fila.update(bajo=u[0], central=u[1], alto=u[2], bs_unidad=p,
                            millones_bs_minorista=" / ".join(f"{x * p / 1e6:,.0f}" for x in u))
            filas.append(fila)
            if cod == "851713":
                u = [usuarios[a] * CEL_PROPIO[i] / CEL_VIDA[i] * CEL_INTELIGENTE[i] for i in range(3)]
                p = precio(variedad, a)
                filas.append(dict(producto=nombre, codigo=cod, anio=a, metodo="demanda por usuarios", bajo=u[0], central=u[1], alto=u[2],
                                  millones_bs_minorista=" / ".join(f"{x * p / 1e6:,.0f}" for x in u),
                                  millones_usd_cif=" / ".join(f"{x * usd / 1e6:,.0f}" for x in u), bs_unidad=p, usd_cif_unidad=usd))
    t = pd.DataFrame(filas)
    t.to_csv(SALIDA / "celulares_audifonos.csv", index=False)
    print("kg/unidad y USD/unidad declarados por China:", {k: (round(a, 3), round(b, 1)) for k, (a, b) in china.items()})
    print("Usuarios de celular de 5 años o más (INE):", {a: f"{v:,.0f}" for a, v in usuarios.items()})
    print("Unidades. bajo / central / alto. Valores minorista y CIF en el mismo orden.\n")
    print(t.drop(columns="codigo").to_string(index=False, float_format=lambda x: f"{x:,.0f}", na_rep=""))
    ter = territorio("departamento")
    peso = ter.celular / ter.celular.sum()
    rep = pd.DataFrame({"departamento": ter.departamento, "pct": 100 * peso})
    for cod, n, metodo in (("851713", "cel", "demanda por usuarios"), ("851830", "aud", "registrado")):
        r = t[(t.codigo == cod) & (t.anio == 2026) & (t.metodo == metodo)].iloc[0]
        for k in ("bajo", "central", "alto"):
            rep[f"{n}_{k}"] = r[k] * peso
    rep.to_csv(SALIDA / "celulares_audifonos_departamento_2026.csv", index=False)
    print("\n2026 por departamento [supuesto: proporcional a hogares con celular, Censo 2024]")
    print(rep.sort_values("pct", ascending=False).round().to_string(index=False))


# ---------------------------------------------------------------- pronóstico
def pronostico():
    """Prueba de origen móvil 2022-2026: en cada mes se ajusta solo con lo ya conocido."""
    c = abrir()
    series = {"total importado (CIF)": "true", "celulares (CIF)": "(nandina like '851712%' or nandina like '851713%' or nandina like '851714%')",
              "audífonos (CIF)": "nandina like '851830%'", "motos (kg)": "nandina like '8711%'", "autos 8703 (kg)": "nandina like '8703%'",
              "cemento (kg)": filtro("2523"), "gasolina (kg)": filtro("gasolina")}
    res, futuro = [], []
    for nombre, w in series.items():
        col = "fro" if "CIF" in nombre else "kilos"
        s = c.sql(f"select make_date(gestion, mes, 1) f, sum({col}) v from imp where {w} group by 1 order by 1").df().set_index("f").v
        s = s.asfreq("MS").fillna(0)
        ly = np.log1p(s)
        X = pd.DataFrame({"u": ly, "m3": ly.rolling(3).mean(), "m12": ly.rolling(12).mean()})
        for h in range(1, 7):
            Xh = X.assign(estacional=ly.shift(12 - h))
            y = ly.shift(-h) - ly                    # cambio a h meses
            Xh = Xh.sub(ly, axis=0).drop(columns="u")
            ok = Xh.notna().all(axis=1)
            for i in range(s.index.get_loc(pd.Timestamp("2022-01-01")) - h, len(s) - h):
                ent = ok & (np.arange(len(s)) + h <= i)
                m = RidgeCV(alphas=np.logspace(-2, 2, 9)).fit(Xh[ent].tail(120), y[ent].tail(120))
                pred = np.expm1(ly.iloc[i] + m.predict(Xh.iloc[[i]])[0])
                res.append(dict(serie=nombre, h=h, real=s.iloc[i + h], modelo=pred, igual_ultimo=s.iloc[i], igual_anio_antes=s.iloc[i + h - 12]))
            m = RidgeCV(alphas=np.logspace(-2, 2, 9)).fit(Xh[ok & y.notna()].tail(120), y[ok & y.notna()].tail(120))
            futuro.append(dict(serie=nombre, mes=(s.index[-1] + pd.DateOffset(months=h)).strftime("%Y-%m"),
                               pronostico=np.expm1(ly.iloc[-1] + m.predict(Xh.iloc[[-1]])[0])))
    r = pd.DataFrame(res)
    wape = r.groupby("serie").apply(lambda g: pd.Series({k: 100 * (g[k] - g.real).abs().sum() / g.real.sum()
                                                         for k in ("modelo", "igual_ultimo", "igual_anio_antes")}), include_groups=False)
    wape["le_gana_a_las_dos"] = wape.modelo < wape[["igual_ultimo", "igual_anio_antes"]].min(axis=1)
    wape.to_csv(SALIDA / "pronostico_prueba.csv")
    pd.DataFrame(futuro).to_csv(SALIDA / "pronostico.csv", index=False)
    print("Error absoluto total / real total, %, horizontes 1 a 6 juntos, 2022-2026\n" + wape.round(1).to_string())
    print(pd.DataFrame(futuro).pivot(index="mes", columns="serie", values="pronostico").map(lambda x: f"{x:,.0f}").to_string())


def prueba():
    assert numero("2.5") == 2.5 and np.isnan(numero("x"))
    assert "252310" in filtro("2523") and "8517" in filtro("851713,851714")
    c = duckdb.connect()
    c.execute("create table imp as select 2025 gestion, 1 mes, '2523290000' nandina, 'CEMENTO' desnan, 3000.0 kilos, 900.0 fro")
    c.execute("create table exp as select 2025 gestion, 1 mes, '2523290000' nandina, 1000.0 kilos, 100.0 fob")
    f = flujos(c, "2523").iloc[0]
    assert (f.imp_t, f.exp_t) == (3.0, 1.0)
    print("prueba: bien")


if __name__ == "__main__":
    args = sys.argv[1:] or [""]
    op = lambda n, d=None: args[args.index(n) + 1] if n in args else d
    if args[0] == "producto" and len(args) > 1:
        producto(args[1], "--mensual" in args, op("--reparto"), op("--base", "poblacion"))
    elif args[0] in ("preparar", "validar", "aplicar", "pronostico", "prueba"):
        globals()[args[0]]()
    else:
        sys.exit(__doc__)
