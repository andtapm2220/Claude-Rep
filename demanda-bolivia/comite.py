"""Presentación para un comité de inversión: 16 láminas y 8 de anexo, dibujadas directo de los datos.

  python comite.py CARPETA     escribe CARPETA/project/ (el formato de la presentación en línea)
  python comite.py prueba

Los rubros propuestos salen de una regla, no se eligen a mano: los cuatro primeros del ranking sin documento extra de la aduana, sin gran capital y sin riesgo alto.
Lo que va entre corchetes, como [US$ __], lo tiene que llenar quien presenta: no lo sabemos.
"""
import html
import json
import math
import sys
import time
from pathlib import Path

import duckdb
import pandas as pd

import busquedas as B
import graficos as G
import ranking as K
from contrabando import AQUI, INE
from graficos import ACENTO, FONDO, GRIS, LINEA, PLOMO, SERIE, SUAVE, TINTA, num, p, pct, rect, svg

MES = "ene feb mar abr may jun jul ago sep oct nov dic".split()
PAIS = {"JAPON": "Japón", "ESTADOS UNIDOS": "Estados Unidos", "MEXICO": "México", "PERU": "Perú", "BELGICA": "Bélgica", "COREA (SUR), REPUBLICA DE": "Corea del Sur", "VIET-NAM": "Vietnam"}
LARGO = {"Interior ": "", "Frontera ": "", "Aeropuerto ": "Aeropuerto "}
CSS = f"""
section {{ counter-increment: page; padding: 128px 128px 160px; background: {FONDO}; color: {TINTA}; font-family: 'Inter', Arial, sans-serif; }}
section::after {{ content: counter(page); position: absolute; right: 128px; bottom: 64px; font-size: 24px; color: {SUAVE}; }}
h1, h2, h3 {{ font-family: 'Space Grotesk', Arial, sans-serif; letter-spacing: -0.5px; }}
h1 {{ font-size: 120px; line-height: 1.02; font-weight: 700; }}
h2 {{ font-size: 52px; line-height: 1.12; font-weight: 600; width: 1560px; }}
h3 {{ font-size: 32px; line-height: 1.2; font-weight: 600; }}
.l {{ position: absolute; margin: 0; line-height: 1.3; white-space: nowrap; }}
.b {{ position: absolute; margin: 0; line-height: 1.25; }}
.t {{ position: absolute; margin: 0; font-size: 28px; line-height: 1.45; color: {SUAVE}; }}
.f {{ position: absolute; left: 128px; bottom: 64px; width: 1500px; margin: 0; font-size: 24px; line-height: 1.3; color: {SUAVE}; white-space: nowrap; }}
.oscura {{ background: {TINTA}; color: #F4F7F5; }}
.oscura::after {{ color: #A9BDB8; }}
.oscura .f {{ color: #A9BDB8; }}
.tabla {{ position: absolute; left: 128px; width: 1664px; font-size: 28px; color: {TINTA}; }}
.caja {{ position: absolute; box-sizing: border-box; background: #FDFEFD; border: 1px solid {LINEA}; border-radius: 12px; padding: 36px; display: flex; flex-direction: column; gap: 16px; }}
.caja p {{ font-size: 26px; line-height: 1.4; color: {SUAVE}; }}
.caja .n {{ font-size: 26px; font-weight: 600; color: #B23F0F; }}
"""


def lista(x):
    x = [str(i) for i in x]
    return ", ".join(x[:-1]) + " y " + x[-1] if len(x) > 1 else "".join(x)


def limpia(n):
    n = PAIS.get(n, n)
    if n.isupper():
        n = n.title()
    for a, b in LARGO.items():
        n = n.replace(a, b)
    return n


def dmy(a):
    return f"{MES[a % 12]} {a // 12}"


def datos():
    t, usdt, fin = K.tabla()
    s, _ = K.series()
    t["avisos"] = t[list(K.RIESGOS)].sum(axis=1)
    t["riesgo"] = ["Alto" if n > 1 else "Medio" if n else "Bajo" for n in t["avisos"]]
    libre = t[t["entrada"] == "Sin documento extra"]
    pick = libre[libre["riesgo"] != "Alto"]["rubro"].head(4).tolist()
    espera = libre[(libre["riesgo"] == "Alto") & (libre["puntaje"] >= t.set_index("rubro").at[pick[-1], "puntaje"])]["rubro"].tolist()
    pide = t[t["entrada"].str.startswith("Pide") & (t["riesgo"] == "Bajo")]["rubro"].head(3).tolist()
    return dict(t=t, T=t.set_index("rubro"), s=s, fin=fin, pick=pick, espera=espera, pide=pide, g=B.con_aduana(B.tabla()), tiendas=B.tabla("tienda"), W=f"gestion * 12 + mes - 1 > {fin - 12}", cod=dict(K.rubros()))


def donde(D, rubros):
    return "(" + " or ".join(f"starts_with(nandina, '{c}')" for r in rubros for c in D["cod"][r].split()) + ")"


def laminas(D):
    t, T, pick, espera, g, fin, W = (D[k] for k in ("t", "T", "pick", "espera", "g", "fin", "W"))
    L, corte = [], f"12 meses hasta {dmy(fin)}"
    v = lambda r: T.at[r, "importado"] / 1e6
    def s(id_, titulo, cuerpo, fuente, notas, clase=""):
        L.append((id_, f'<section id="{id_}" lang="es"{clase and f" class={chr(34)}{clase}{chr(34)}"}>\n<h2>{titulo}</h2>\n{cuerpo}\n<p class="f">{fuente}</p>\n<aside>{notas}</aside>\n</section>\n'))
    parrafo = lambda x, y, w, texto, extra="": f'<p class="t" style="left:{x}px;top:{y}px;width:{w}px;{extra}">{texto}</p>'

    # 1. Portada
    L.append(("portada", f"""<section id="portada" lang="es" class="oscura">
<h1 style="position:absolute;left:128px;top:300px;width:1500px;margin:0">Qué importar en Bolivia</h1>
<p style="position:absolute;left:128px;top:590px;width:1200px;margin:0;font-size:36px;line-height:1.4;color:#C9D8D4">Cuatro rubros para validar antes de comprar. Propuesta al comité de inversión, 28 de diciembre de 2026.</p>
<p class="f">Con datos de la aduana, Google, TikTok y 662 sitios de tiendas</p>
<aside>La idea en una frase: no pedimos plata para comprar mercadería, pedimos permiso y un monto chico para averiguar lo que los datos públicos no dicen, en cuatro rubros.</aside>
</section>
"""))

    # 2. El pedido
    falta = {"Bombas de agua": "Qué tipo se vende: casa, riego o motor", "Rodamientos": "Qué medidas rotan y quién domina", "Lavadoras y secadoras": "Quién da garantía y servicio", "Laptops y tabletas": "Si el precio aguanta el arancel de enero", "Filtros de motor": "Qué modelos de auto cubren la venta"}
    filas = "".join(f"<tr><td><b>{r}</b></td><td>US$ {num(v(r))} millones</td><td>{limpia(T.at[r, 'pais'].upper())}, {pct(T.at[r, 'parte_pais'])}</td><td>{T.at[r, 'riesgo']}</td><td>{falta.get(r, 'Precio de proveedor y de venta')}</td></tr>" for r in pick)
    s("pedido", "Pedimos validar cuatro rubros, todavía no comprar",
      f'<table class="tabla" style="top:270px"><tr><th style="width:22%">Rubro</th><th style="width:18%">Entra al año</th><th style="width:19%">Principal origen</th><th style="width:11%">Riesgo</th><th style="width:30%">Qué falta averiguar</th></tr>{filas}</table>'
      + f"""<div class="caja" style="left:128px;top:650px;width:816px;height:260px"><h3>Lo que se decide hoy</h3><p>Hasta [US$ __] y [__] semanas para cotizar y comparar precios en la calle. La muestra se decide después, con esos resultados.</p></div>
<div class="caja" style="left:976px;top:650px;width:816px;height:260px"><h3>Lo que queda en espera</h3><p>{lista(espera)}: mercado grande, pero con riesgo alto. {'Los dos pierden' if len(espera) == 2 else 'Pierde'} el arancel cero el 31 de diciembre.</p></div>""",
      f"Importado: INE, {corte}. Riesgo y elección: cálculo propio. Los corchetes los llena quien presenta.",
      f"La regla para elegir: los cuatro primeros del ranking a los que la aduana no pide un documento extra, que no necesitan gran capital y que no tienen riesgo alto. Si el comité acepta trámites, la segunda tanda sería {lista(D['pide']).lower()}, que tienen mejor puntaje pero piden certificado u homologación.")

    # 3. El mercado
    tot = duckdb.sql(f"select sum(fro) / 1e6 from {INE} where {W}").fetchall()[0][0]
    comb = duckdb.sql(f"select sum(fro) / 1e6 from {INE} where {W} and nandina like '2710%'").fetchall()[0][0]
    nues = t["importado"].sum() / 1e6
    partes, col = [("Los 67 rubros que analizamos", nues), ("Combustibles", comb), ("Todo lo demás: insumos, máquinas, alimentos a granel", tot - comb - nues)], [ACENTO, TINTA, GRIS]
    ley = "".join(f'<div style="position:absolute;left:900px;top:{300 + i * 190}px;width:26px;height:120px;border-radius:4px;background:{c}"></div>' + p(954, 288 + i * 190, f"US$ {num(x)} millones", 48, peso=600, ancho=800) + p(954, 356 + i * 190, f"{pct(x / tot)}. {n}", 28, SUAVE, 838) for i, ((n, x), c) in enumerate(zip(partes, col)))
    s("mercado", "Analizamos uno de cada cinco dólares que se importan", G.torta(180, 290, 600, partes, f"Torta de lo importado: 67 rubros {pct(nues / tot)}, combustibles {pct(comb / tot)}, lo demás {pct(1 - (comb + nues) / tot)}", col)
      + p(480, 540, f"US$ {num(tot / 1000, 1)}", 56, peso=600, ancho=340, alinea="center") + p(480, 610, "mil millones", 28, SUAVE, 340, "center"),
      f"INE, valor en frontera, {corte}. Solo lo declarado en la aduana.", "El total incluye combustibles, que no son negocio para nosotros. Los 67 rubros son bienes que una importadora puede traer y vender. Lo que entra sin declarar no está aquí.")
    L[-1] = (L[-1][0], L[-1][1].replace('\n<p class="f">', ley + '\n<p class="f">'))

    # 4. Lo que se busca
    lim = g[(g["mezcla"] == "") & (g["nivel"] >= B.PISO)].sort_values("nivel", ascending=False)
    top = lim.head(11)
    resto = [r for r in pick if r not in top.index and r in g.index]
    filas = [(r, x) for r, x in top["nivel"].items()]
    s("buscan", f"En Google se busca {top.index[0].split(" y ")[0].lower()} y {top.index[1].split(" y ")[0].lower()}, no lo que más entra", G.barras(128, 270, 1080, filas, "Barras: cuánto se busca cada rubro en Google, llantas igual a 100", alto=34, paso=57, izq=370, der=120, resalta=pick)
      + f"""<div class="caja" style="left:1264px;top:270px;width:528px;height:612px"><h3>Nuestros cuatro</h3>""" + "".join(f"<p><b>{r}</b>: {num(g.at[r, 'nivel'])}{', y eso incluye la del motor del auto' if r == 'Bombas de agua' else ''}</p>" for r in pick) + "<p>Lavadoras sí se busca. Lo demás se vende al mecánico, al agricultor y a la ferretería, y casi no pasa por Google.</p></div>",
      "Google Trends, Bolivia, últimos 12 meses. Índice: llantas = 100. Sin rubros cuya búsqueda mezcla otra cosa, como laptops.",
      "Google no da cantidades, da un índice. Pusimos los 67 rubros en la misma escala. Celulares sale primero por lejos y laptops tercero, pero ahí entra cualquier duda de quien ya tiene uno, por eso no están en el gráfico.")

    # Lo que escriben, con las palabras de la gente
    c = ""
    for i, r in enumerate(pick):
        q = [z for z in g.at[r, "escriben"] if len(z) < 27 and not B.RUIDO.search(B.llano(z)) and not z.startswith(("una ", "la ", "el "))][:9]
        c += f'<div class="caja" style="left:{128 + i * 424}px;top:270px;width:392px;height:600px;gap:12px"><h3>{r}</h3>' + "".join(f"<p>{html.escape(z)}</p>" for z in q) + "</div>"
    s("escriben", "Quien busca escribe marcas, tipos y medidas", c, "Google Trends, Bolivia, últimos 5 años. De más a menos buscado, para la primera palabra de cada rubro.",
      "Son las palabras de la gente, sin corregir. Sirven para dos cosas: qué modelos cotizar primero y qué palabras poner en la página y en los anuncios. El libro 18 tiene la lista completa de los 67 rubros.")

    # 5. Dos demandas
    X0, Y0, w, h = 250, 275, 1080, 590
    fx, fy = lambda z: w * (math.log10(z) - math.log10(20)) / (math.log10(1500) - math.log10(20)), lambda z: h - h * (math.log10(z) - math.log10(9e5)) / (math.log10(2.2e8) - math.log10(9e5))
    d, q = "", ""
    for a in (30, 100, 300, 1000):
        d += f'<line x1="{fx(a):.0f}" y1="0" x2="{fx(a):.0f}" y2="{h}" stroke="{LINEA}" stroke-width="2"/>'
        q += p(X0 + fx(a), Y0 + h + 8, num(a), 24, SUAVE, alinea="center")
    for a in (1, 10, 100):
        d += f'<line x1="0" y1="{fy(a * 1e6):.0f}" x2="{w}" y2="{fy(a * 1e6):.0f}" stroke="{LINEA}" stroke-width="2"/>'
        q += p(X0 - 14, Y0 + fy(a * 1e6) - 16, f"{a}", 24, SUAVE, alinea="right")
    nota = {"Llantas": (14, -18), "Detergentes y limpieza": (-14, -20), "Ropa": (-14, -18), "Zapatos y zapatillas": (14, -18), "Pañales y toallas": (14, -18), "Lentes": (14, -16), "Audífonos": (-14, 0), "Vinos": (14, -16), "Perfumes": (14, -16), "Parlantes": (14, -18),
            "Bombas de agua": (14, -18), "Rodamientos": (14, -50), "Filtros de motor": (-14, -16), "Lavadoras y secadoras": (14, 2), "Laptops y tabletas": (14, -12)}
    pts = g[(g["nivel"] >= 20) & g["importado"].notna() & ((g["mezcla"] == "") | g.index.isin(pick))]
    for r, x in pts.iterrows():
        on = r in pick
        d += f'<circle cx="{fx(x.nivel):.1f}" cy="{fy(x.importado):.1f}" r="{13 if on else 9}" fill="{ACENTO if on else PLOMO}" stroke="{FONDO}" stroke-width="2"/>'
        if r in nota:
            a, b = nota[r]
            q += p(X0 + fx(x.nivel) + a * 1.4, Y0 + fy(x.importado) + b, r, 24, TINTA if on else SUAVE, alinea="left" if a > 0 else "right", peso=600 if on else 400)
    par = lim["nivel"].corr(lim["importado"], method="spearman")
    s("dos-demandas", "Lo que más se busca no es lo que más entra", svg(X0, Y0, w, h, d, "Puntos: cada rubro según cuánto se busca y cuánto se importa") + q
      + p(128, 238, "Millones de US$ al año", 24, SUAVE, 400) + p(X0 + w, Y0 + h + 42, "Búsquedas en Google (llantas = 100)", 24, SUAVE, 520, "right")
      + f"""<div class="caja" style="left:1392px;top:275px;width:400px;height:270px"><h3>Arriba a la izquierda</h3><p>Entra mucho y se busca poco. Se vende con vendedor y crédito.</p></div>
<div class="caja" style="left:1392px;top:577px;width:400px;height:288px"><h3>Abajo a la derecha</h3><p>Se busca mucho y entra poco. Se vende en línea, con más competencia.</p></div>""",
      f"Google Trends e INE, {corte}. Escalas logarítmicas. Parecido entre las dos: {num(par, 2)} de 1.", "Por eso la propuesta mezcla los dos tipos: bombas, rodamientos y filtros se venden al taller y a la ferretería; lavadoras se vende al consumidor, que sí busca en Google.")

    # 6. Cuándo
    cal = [r for r in pick + ["Juguetes", "Mochilas, bolsos y maletas", "Aire acondicionado", "Perfumes", "Zapatos y zapatillas"] if g.at[r, "ceros"] < .05]
    fu = g.loc[cal].sort_values("fuerza", ascending=False)
    a = g.loc["Aire acondicionado"]
    s("cuando", "Los cuatro se buscan todo el año, sin temporada fuerte", G.calor(128, 270, 1664, izq=370, filas=[(r, fu.at[r, "meses"]) for r in fu.index], columnas=MES, dice="Tabla de colores: cuánto se busca cada rubro cada mes, 1 es un mes normal", texto=lambda z: num(z, 1), alto=60),
      "Google Trends, Bolivia, promedio 2022 a 2026. 1,0 es un mes normal; más oscuro es más búsqueda.",
      f"Es una ventaja: no hay que acertarle a una fecha y el pedido se puede repetir. En cambio, aire acondicionado se busca {num(a.fuerza, 1)} veces lo normal en {MES[a.mes - 1]}. El barco tarda de 45 a 60 días y hay que sumar fabricación, así que ahí el pedido tendría que salir unos tres meses antes. Los tres meses son un supuesto.")

    # 7. Rutas
    x = duckdb.sql(f"select despai, desadu, nandina, sum(fro) / 1e6 v from {INE} where {W} and {donde(D, pick)} group by all").df()
    x["r"] = [next(r for r in pick if n.startswith(tuple(D["cod"][r].split()))) for n in x["nandina"]]
    tp, ta = x.groupby("despai")["v"].sum().nlargest(4).index, x.groupby("desadu")["v"].sum().nlargest(4).index
    x["o"], x["a"] = x["despai"].where(x["despai"].isin(tp), "Otros países").map(limpia), x["desadu"].where(x["desadu"].isin(ta), "Otras aduanas").map(limpia)
    f = {(0, *k): z for k, z in x.groupby(["o", "r"])["v"].sum().items()} | {(1, *k): z for k, z in x.groupby(["r", "a"])["v"].sum().items()}
    capas = [[limpia(n) for n in tp] + ["Otros países"], pick, [limpia(n) for n in ta] + ["Otras aduanas"]]
    chi, scz = x.loc[x["o"] == "China", "v"].sum() / x["v"].sum(), x.loc[x["a"] == "Santa Cruz", "v"].sum() / x["v"].sum()
    s("rutas", f"China pone el {pct(chi)} y Santa Cruz recibe el {pct(scz)}", G.sankey(128, 270, 1664, 620, capas, f, "Flujo de los cuatro rubros: del país de origen al rubro y del rubro a la aduana", resalta=("China", "Santa Cruz"), unidad=lambda z: f"US$ {num(z)} millones", aire=34),
      f"INE, valor en frontera, {corte}. País de origen, rubro y aduana de despacho.", "El ancho de cada cinta es plata. En naranja, lo que viene de China y lo que se despacha en Santa Cruz: ahí está la dependencia. Si se corta una ruta o sube el flete desde China, se sienten los cuatro rubros a la vez.")

    # 8. Puntaje
    peso = {k: z for k, (_, z, _) in K.PIEZAS.items()}
    ver = pick + espera
    pz = lambda r: [T.at[r, "p_mercado"] * peso["mercado"] / 100, (T.at[r, "p_google"] * peso["google"] + T.at[r, "p_tiktok"] * peso["tiktok"]) / 100, T.at[r, "p_espacio"] * peso["espacio"] / 100, T.at[r, "p_impuestos"] * peso["impuestos"] / 100, T.at[r, "p_crece"] * peso["crece"] / 100]
    orden = sorted(ver, key=lambda r: -T.at[r, "puntaje"])
    s("puntaje", "Suman por tamaño, impuestos bajos y pocas tiendas en línea", G.leyenda(488, 262, ["Mercado", "Interés", "Pocas tiendas", "Impuestos", "Crecimiento"])
      + G.apiladas(128, 330, 1664, [(r + (" *" if r in espera else ""), pz(r)) for r in orden], "Barras apiladas: de qué está hecho el puntaje de cada rubro", alto=54, paso=84, maximo=80)
      + p(488, 340 + len(orden) * 84, "* En espera por riesgo alto", 24, SUAVE, 500),
      "Cálculo propio sobre 100 puntos: mercado 30, interés 25, pocas tiendas 20, impuestos 15, crecimiento 10. Los pesos son un supuesto.",
      "Interés junta Google, 15 puntos, y TikTok, 10. Probamos 5.000 repartos distintos de los pesos. Veces que cada uno queda entre los 15 primeros: " + lista([f"{r.lower()} {pct(T.at[r, 'firme'])}" for r in orden]) + ".")

    # 9. Historia
    an = duckdb.sql(" union all ".join(f"select '{r}' r, gestion g, sum(fro) / 1e6 v from {INE} where gestion between 2014 and 2025 and {donde(D, [r])} group by all" for r in pick)).df().pivot(index="g", columns="r", values="v")
    c = ""
    for i, r in enumerate(pick):
        x0, y0 = 128 + (i % 2) * 848, 270 + (i // 2) * 325
        z = an[r].tolist()
        gr, P = G.lineas(x0, y0 + 84, 816, 170, list(an.index), z, f"{r}: millones de dólares por año, de 2014 a 2025")
        c += p(x0, y0, r, 30, ancho=500, peso=600) + p(x0 + 816, y0, f"US$ {num(z[-1])} M en 2025, {num(v(r))} M en 12 meses", 26, SUAVE, 480, "right") + gr + p(x0, y0 + 258, "2014", 24, SUAVE) + p(x0 + 816, y0 + 258, "2025", 24, SUAVE, alinea="right")
    s("historia", "Son mercados maduros: crecer es quitarle clientes a otro", c, f"INE, valor en frontera, años completos 2014 a 2025 y 12 meses hasta {dmy(fin)}. Cada gráfico con su propia escala, desde cero.",
      "Ninguno es una ola nueva. Eso tiene un lado bueno, la demanda existe y no desaparece, y uno malo: alguien ya la atiende. La validación tiene que contestar por qué nos comprarían a nosotros. Además probamos 11 años: que un rubro crezca un año no anuncia que crezca el siguiente.")

    # 10. Costo
    def extra(r, ga):
        fl = 100 * T.at[r, "flete"]
        ar = (100 + fl) * T.at[r, ga]
        return [fl, ar, (100 + fl) * (1 + T.at[r, "impuesto" + ("_despues" if "despues" in ga else "")]) - 100 - fl - ar]
    filas = [(r, extra(r, "ga")) for r in pick] + [(f"{r}, desde enero", extra(r, "ga_despues")) for r in pick + espera if T.at[r, "vence"]]
    s("costo", f"Cien dólares de fábrica terminan costando de {num(100 + min(sum(z) for _, z in filas))} a {num(100 + max(sum(z) for _, z in filas))}", G.leyenda(568, 262, ["Flete y seguro", "Arancel", "IVA de importación"], [SERIE[2], SERIE[1], SERIE[0]], 60)
      + G.apiladas(128, 330, 1664, filas, "Barras apiladas: cuánto se suma a cada 100 dólares pagados al proveedor", colores=[SERIE[2], SERIE[1], SERIE[0]], alto=50, paso=76, izq=440, der=170, total=lambda z: f"+{num(z)}", dentro=lambda z: num(z, 1)),
      "Flete: INE, promedio del rubro. Arancel oficial 2026, menos los 5 puntos del DS 5646. IVA: 14,94%. Cálculo propio.",
      "El IVA se recupera como crédito si se vende con factura. No están el despachante, el almacén ni el transporte dentro del país. Con carga chica el flete sale más caro que este promedio.")

    # 11. Arancel cero
    z = t[t["vence"]].assign(d=lambda q: q["impuesto_despues"] - q["impuesto"]).sort_values("d", ascending=False)
    x0, w, m = 420, 1000, .36
    d, q = "", ""
    for a in (.1, .2, .3):
        d += f'<line x1="{x0 + w * a / m:.0f}" y1="0" x2="{x0 + w * a / m:.0f}" y2="{len(z) * 56}" stroke="{LINEA}" stroke-width="2"/>'
        q += p(128 + x0 + w * a / m, 262, pct(a), 24, SUAVE, alinea="center")
    for i, r in enumerate(z.itertuples()):
        y, a, b = i * 56 + 28, x0 + w * r.impuesto / m, x0 + w * r.impuesto_despues / m
        d += f'<line x1="{a:.1f}" y1="{y}" x2="{b:.1f}" y2="{y}" stroke="{GRIS}" stroke-width="8"/><circle cx="{a:.1f}" cy="{y}" r="11" fill="{TINTA}"/><circle cx="{b:.1f}" cy="{y}" r="11" fill="{ACENTO}"/>'
        q += p(128 + x0 - 24, 300 + y - 17, r.rubro, 26, ancho=390, alinea="right", peso=600 if r.rubro in ver else 400) + p(128 + b + 24, 300 + y - 17, f"{pct(r.impuesto)} a {pct(r.impuesto_despues)}", 26, peso=600)
    s("arancel", f"El 31 de diciembre sube el impuesto en {len(z)} rubros", svg(128, 300, 1664, len(z) * 56, d, "Impuestos de importación hoy y desde enero, por rubro") + q + G.leyenda(1430, 850, ["Hoy", "Desde enero"], [TINTA, ACENTO]),
      "Arancel oficial 2026 y decretos 5516 y 5518. No encontramos prórroga hasta el 28-12-2026.", "Es lo primero que hay que confirmar en la Gaceta Oficial antes de cotizar. Si hay prórroga, laptops, televisores y llantas mejoran. El ranking ya usa el impuesto más alto, así que no estamos contando con esa ayuda.")

    # 12. Riesgos
    cab = {"vence": "Vence el arancel cero", "un_pais": "Depende de un país", "una_aduana": "Entra por una aduana", "informal": "Entra sin declarar", "baila_mucho": "Sube y baja mucho", "cae": "Cayó en 3 meses"}
    filas = "".join(f"<tr><td><b>{r}</b></td><td>{T.at[r, 'riesgo']}</td>" + "".join('<td style="background:#F3C9B5;font-weight:600">Sí</td>' if T.at[r, k] else "<td>No</td>" for k in cab) + "</tr>" for r in ver)
    s("riesgos", "Los cuatro propuestos tienen un aviso de riesgo o ninguno", f'<table class="tabla" style="top:270px;font-size:26px"><tr><th style="width:21%">Rubro</th><th style="width:10%">Riesgo</th>' + "".join(f'<th style="width:11.5%">{x}</th>' for x in cab.values()) + f"</tr>{filas}</table>",
      "Cálculo propio. Dos avisos o más es riesgo alto. «Entra sin declarar» es un juicio nuestro a partir de estudios publicados.", "No están los riesgos que no pudimos medir: el dólar, los bloqueos de ruta, la competencia fuera de internet y que un proveedor falle. Tienen que salir en la validación.")

    # 13. Canales
    e = pd.read_excel(AQUI / "libros" / "14_Canales_de_mayoristas.xlsx", sheet_name="Estimación")
    c = ""
    for i, (gr, tit) in enumerate((("Trae al cliente", "Qué trae al cliente"), ("Cierra la venta", "Dónde se cierra la venta"))):
        q = e[e["Qué hace el canal"] == gr].sort_values("Estimado", ascending=False)
        rango = {r.Estimado: f"{pct(r.Estimado)} ({num(100 * r.Mínimo)} a {num(100 * r.Máximo)})" for r in q.itertuples()}
        corto = lambda n: n.replace("Cliente fijo, recomendación o paso por la zona", "Cliente fijo o de paso").replace("Vendedor que visita o llama", "Vendedor que visita").replace("Televisión, radio, vallas o volantes", "Televisión, radio, vallas").replace("Google, mapa o página", "Google o página")
        c += p(128 + i * 848, 262, tit, 32, ancho=700, peso=600) + G.barras(128 + i * 848, 330, 816, [(corto(r.Canal), r.Estimado) for r in q.itertuples()], f"Barras: {tit.lower()}, estimación", alto=34, paso=66, izq=310, der=210, maximo=.5, texto=lambda z, m=rango: m[z], resalta=[corto(q["Canal"].iloc[0])])
    s("canales", "El mayorista vende por trato directo, no por anuncios", c, "Estimación propia con prensa, tesis, 939 mayoristas y comentarios de redes. Entre paréntesis, mínimo y máximo.",
      "Esto es lo menos firme de la presentación: es una estimación con rangos anchos. Sirve para presupuestar: bombas y rodamientos necesitan un vendedor en la calle antes que publicidad.")

    # 14. Qué tan firme
    cajas = [("Firme", "Lo leímos directo de la fuente", ["Cuánto entra, de dónde y por qué aduana", "Aranceles y documentos que se piden", "Qué meses se busca más cada rubro"]), ("A medias", "Sirve para comparar, no como cifra exacta", ["Cuánto se busca en Google: es un índice", "Precios y tiendas: solo las que están en línea", "TikTok: una sola lectura, 252 tiendas"]), ("No lo sabemos", "Para esto es la validación", ["Cuánto margen queda con un proveedor real", "Quién domina fuera de internet", "Cuántas unidades se venden por mes"])]
    s("firmeza", "Sabemos el tamaño del mercado, no el margen", "".join(f'<div class="caja" style="left:{128 + i * 565}px;top:270px;width:533px;height:520px;gap:22px"><p class="n">{a}</p><h3>{b}</h3>' + "".join(f"<p>{x}</p>" for x in q) + "</div>" for i, (a, b, q) in enumerate(cajas)),
      "Intentamos calcular el margen con datos públicos y no sirve: la aduana mezcla piezas sueltas con productos terminados.", "Decirlo aquí evita la pregunta incómoda después. Si alguien pregunta cuánto vamos a ganar, la respuesta honesta es que todavía no se sabe, y que contestarlo es justo lo que se pide financiar.")

    # 15. Plan
    pasos = [("1. Cotizar", "Tres proveedores por rubro, con precio puesto en Bolivia y arancel de enero.", "Seguir si queda un margen de [__]% o más"), ("2. Comparar en la calle", "Precio de venta en ferias, ferreterías y tiendas para los mismos modelos.", "Seguir si vendemos [__]% más barato o con mejor servicio"), ("3. Traer una muestra", "Un pedido chico de los rubros que pasaron, con factura y trámite completo.", "Seguir si se vende en [__] días")]
    c = "".join(f'<div class="caja" style="left:{128 + i * 580}px;top:290px;width:504px;height:400px"><h3>{a}</h3><p>{b}</p><p style="color:#B23F0F;font-weight:600">{q}</p></div>' + (f'<x-connector x1="{128 + i * 580 + 512}" y1="490" x2="{128 + (i + 1) * 580 - 8}" y2="490" style="color:{ACENTO};border-width:4px"></x-connector>' if i < 2 else "") for i, (a, b, q) in enumerate(pasos))
    s("plan", "Tres pasos, y en cada uno se puede parar", c + '<p style="position:absolute;left:128px;top:750px;width:1500px;margin:0;font-family:\'Space Grotesk\',Arial,sans-serif;font-size:40px;line-height:1.3;font-weight:600">Decisión: ¿aprobamos hasta [US$ __] para los pasos 1 y 2, y volvemos con los resultados antes del 3?</p>',
      "Los umbrales entre corchetes los fija el comité.", "Conviene que el comité fije los umbrales antes de ver las cotizaciones. Así la decisión de seguir o parar no depende del entusiasmo del momento.", "")

    # Anexo
    an_ = "Anexo. "
    s("todo", an_ + "Los 67 rubros, por lo que se importa", G.mosaico(128, 220, 1664, 710, [(r.rubro, r.importado / 1e6) for r in t.itertuples()], "Mapa de áreas: cada rectángulo es un rubro y su tamaño es lo importado", lambda n: ACENTO if n in pick else TINTA if T.at[n, "importado"] > 5.5e7 else "#41645F" if T.at[n, "importado"] > 2e7 else GRIS, lambda z: f"US$ {num(z)} M"),
      f"INE, {corte}, millones de dólares. En naranja, los cuatro propuestos. Los más chicos van sin nombre: están en el libro 17.", "Sirve para contestar «¿y por qué no tal rubro?». El detalle de los 67 está en el libro 17.")
    o = duckdb.sql(f"select despai, sum(fro) / 1e6 v from {INE} where {W} and {donde(D, t['rubro'])} group by 1 order by 2 desc").df()
    partes = [(limpia(r.despai), r.v) for r in o.head(5).itertuples()] + [("Los demás países", o["v"].iloc[5:].sum())]
    col, so = [ACENTO, TINTA, "#41645F", PLOMO, GRIS, LINEA], o["v"].sum()
    s("origen", an_ + f"China pone el {pct(partes[0][1] / so)} de los 67 rubros", G.torta(180, 270, 620, partes, "Torta: país de origen de los 67 rubros", col)
      + "".join(f'<div style="position:absolute;left:960px;top:{292 + i * 98}px;width:26px;height:56px;border-radius:4px;background:{c}"></div>' + p(1010, 296 + i * 98, n, 32, ancho=420, peso=600) + p(1792, 296 + i * 98, f"{pct(z / so)}, US$ {num(z)} millones", 30, SUAVE, 440, "right") for i, ((n, z), c) in enumerate(zip(partes, col))), f"INE, país de origen, {corte}.", "País de origen es dónde se fabricó, no desde dónde salió el último camión. Lo chino que pasa por Iquique está contado como chino.")
    sube = g[(g["ceros"] < .05) & (g["nivel"] >= B.PISO)].sort_values("cambio", ascending=False)
    fi = [(r, z) for r, z in sube["cambio"].head(10).items()]
    s("suben", an_ + "Lo que más subió en Google en un año", G.barras(128, 270, 1664, fi, "Barras: cambio de las búsquedas en un año", alto=36, paso=62, izq=520, der=160, texto=lambda z: f"+{pct(z)}" if z > 0 else pct(z).replace("-", "−"), resalta=pick),
      "Google Trends, Bolivia. Últimos 12 meses contra los 12 anteriores. Motos eléctricas también sube, pero desde casi cero.", "Más búsquedas puede ser más compra, pero también noticias o dudas. Probamos si anuncia importaciones y anuncia poco: está en el libro 18.")
    dp = ["Santa Cruz", "La Paz", "Cochabamba", "Tarija", "Oruro", "Potosí", "Chuquisaca", "Beni", "Pando"]
    fd = [r for r in pick + espera + ["Motos a combustión", "Aire acondicionado", "Perfumes"] if g.at[r, "deptos"]]
    s("departamentos", an_ + "Dónde pesa más cada rubro entre lo que se busca", G.calor(128, 270, 1664, [(r, [(g.at[r, "deptos"].get(q) or 0) for q in dp]) for r in fd], dp, "Tabla de colores: peso de cada rubro en las búsquedas de cada departamento", texto=lambda z: num(z) if z else "", tope=130, alto=62),
      "Google Trends, últimos 5 años. 100 es el departamento donde ese rubro pesa más; no es cantidad de gente. Vacío: sin dato.", "Santa Cruz y La Paz pueden tener más búsquedas en total aunque otro departamento marque 100. Es el peso del rubro en cada lugar.")
    ti = D["tiendas"]
    ti = ti[(ti["mezcla"] == "") & (ti["nivel"] >= B.PISO)].head(11)
    s("tiendas", an_ + "Las tiendas y ferias que más se buscan por su nombre", G.barras(128, 270, 1664, [(r.nombre, r.nivel) for r in ti.itertuples()], "Barras: búsquedas de tiendas en Google", alto=34, paso=57, izq=420, der=160, resalta=["Shein", "AliExpress", "Alibaba"]),
      "Google Trends, Bolivia, 12 meses. Llantas = 100. En naranja, las que traen directo del exterior.", "Quien busca una tienda por su nombre ya decidió dónde mirar. Las páginas del exterior compiten con cualquier importador en producto liviano.")
    k = pd.read_excel(AQUI / "libros" / "11_TikTok.xlsx", sheet_name="Qué se mira")
    k = k[k["Videos"] >= 20].sort_values("Vistas del video del medio", ascending=False).head(11)
    s("tiktok", an_ + "Qué se mira en TikTok de las tiendas bolivianas", G.barras(128, 270, 1664, list(zip(k["Tipo de producto"], k["Vistas del video del medio"])), "Barras: vistas del video del medio por tipo de producto", alto=34, paso=57, izq=520, der=160),
      "Lectura propia de 252 tiendas, diciembre de 2026. Vistas del video del medio, con 20 videos o más por tipo.", "Es una sola lectura. Las vistas no son ventas.")
    aut = {"Eléctricos": "Autos eléctricos", "Híbridos enchufables": "Autos híbridos enchufables", "Híbridos sin enchufe": "Autos híbridos sin enchufe"}
    mm = list(range(fin - 33, fin + 1))
    an12 = {n: [K.suma(D["s"][r], f_) / 1e6 for f_ in mm] for n, r in aut.items()}
    tope, c, colr = max(map(max, an12.values())) * 1.08, "", [ACENTO, TINTA, PLOMO]
    for (n, z), cc in zip(an12.items(), colr):
        c += G.lineas(210, 280, 1160, 560, mm, z, f"{n}: últimos 12 meses en cada mes", cc, tope=tope, area=False)[0]
        c += p(1392, 280 + 560 * (1 - z[-1] / tope) - 32, n, 28, ancho=400, peso=600) + p(1392, 280 + 560 * (1 - z[-1] / tope) + 2, f"US$ {num(z[-1])} M, {z[-1] / z[-13] - 1:+.0%} en un año", 24, SUAVE, 400)
    c += "".join(p(196, 280 + 560 * (1 - a / tope) - 16, str(a), 24, SUAVE, alinea="right") for a in (0, 25, 50, 75)) + p(210, 852, dmy(mm[0]), 24, SUAVE) + p(1370, 852, dmy(fin), 24, SUAVE, alinea="right") + p(128, 236, "Millones de US$, suma de 12 meses", 24, SUAVE, 600)
    s("electricos", an_ + "Los autos eléctricos son la ola más grande", c, "INE, valor en frontera. Cada punto suma los 12 meses anteriores.", "No está en la propuesta por capital, repuestos y servicio. Las motos eléctricas son la versión chica de la misma ola.")
    mo = pd.read_excel(AQUI / "libros" / "13_Motos_y_autos_electricos.xlsx", sheet_name="Motos por departamento")
    mo = mo.sort_values("2025", ascending=False)
    s("motos", an_ + "Santa Cruz tiene casi la mitad de las motos con placa", G.barras(128, 270, 1664, [(r[0], r[1]) for r in mo[["Departamento", "2025"]].itertuples(index=False)], "Barras: motos con placa por departamento, 2025", alto=40, paso=68, izq=300, der=200, resalta=["Santa Cruz"]),
      "Registro de vehículos publicado por el INE, 2025. Solo motos con placa.", "En Beni, Pando y Potosí hay más hogares con moto que motos con placa: ahí el mercado de repuestos es mayor de lo que se ve.")
    return L


def escribir(carpeta):
    D = datos()
    L = laminas(D)
    r = Path(carpeta) / "project"
    (r / "slides").mkdir(parents=True, exist_ok=True)
    for id_, h in L:
        (r / "slides" / f"{id_}.html").write_text(h)
    (r / "deck.css").write_text(CSS)
    fam = lambda n, w: {"family": n, "href": f"https://fonts.googleapis.com/css2?family={n.replace(' ', '+')}:wght@{w}&display=swap"}
    sec = {"s1": {"description": "Qué se pide y por qué estos cuatro rubros", "start": "portada"}, "s2": {"description": "La demanda: qué se importa, qué se busca y cuándo", "start": "mercado"}, "s3": {"description": "La elección, su costo y sus riesgos", "start": "rutas"}, "s4": {"description": "Cómo se vende, qué no sabemos y qué se decide", "start": "canales"}, "s5": {"description": "Anexo con más gráficos", "start": "todo"}}
    (r / "deck.json").write_text(json.dumps({"v": 5, "createdOnFiles": {"v": 1, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}, "lists": "css", "format": {"v": 1, "shared": ["project/deck.css"]}, "title": "Qué importar en Bolivia: comité de inversión", "order": [i for i, _ in L], "cover": "portada", "sections": sec,
        "faces": {"space-grotesk": fam("Space Grotesk", "300..700"), "inter": fam("Inter", "400;600")}, "designSystems": []}, ensure_ascii=False, indent=1))
    print(len(L), "láminas;", "propone", D["pick"], "| en espera", D["espera"], "| con trámite", D["pide"])


def prueba():
    import re
    D = datos()
    L = laminas(D)
    assert len(D["pick"]) == 4 and all(D["T"].at[r, "entrada"] == "Sin documento extra" and D["T"].at[r, "riesgo"] != "Alto" for r in D["pick"])
    assert len({i for i, _ in L}) == len(L)
    for i, h in L:
        assert h.count("<section") == h.count("</section>") == 1 and "nan" not in re.sub(r"<[^>]+>", " ", h).lower().split(), i
        assert min(map(int, re.findall(r"font-size:(\d+)px", h)), default=24) >= 24, i
        x = [(int(a), int(b), int(c)) for a, b, c in re.findall(r'class="l" style="left:(-?\d+)px;top:(-?\d+)px;width:(\d+)px', h)]
        assert all(a >= 100 and a + c <= 1830 and b < 930 for a, b, c in x), (i, [q for q in x if q[0] < 100 or q[0] + q[2] > 1830 or q[1] >= 930])
    print("prueba: bien")


if __name__ == "__main__":
    prueba() if sys.argv[1] == "prueba" else escribir(sys.argv[1])
