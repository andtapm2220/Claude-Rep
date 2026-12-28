"""Gráficos para láminas de 1920 × 1080: dibujo en SVG y palabras como texto editable encima. Los usa comite.py.

  python graficos.py prueba
"""
import html
import math

TINTA, SUAVE, GRIS, LINEA, FONDO, ACENTO, PLOMO = "#10312E", "#48605C", "#B9C5C1", "#DCE4E0", "#F6F8F6", "#D9541E", "#7F918C"
SERIE = ["#00897A", "#E2622A", "#3E6FD0", "#E0A100", "#C2578F"]      # orden comprobado con el validador de paletas: vecinos distinguibles con daltonismo
E = html.escape


def num(x, d=0):
    return f"{x:,.{d}f}".replace(",", "§").replace(".", ",").replace("§", ".")


def pct(x, d=0):
    return num(100 * x, d) + "%"


def p(x, y, t, tam=24, color=TINTA, ancho=None, alinea="left", peso=400, clase="l"):
    """Palabra puesta en x, y. Con `right`, x es el borde derecho; con `center`, el centro."""
    ancho = ancho or max(40, round(len(t) * tam * .62) + 8)
    izq = x - (ancho if alinea == "right" else ancho / 2 if alinea == "center" else 0)
    return f'<p class="{clase}" style="left:{izq:.0f}px;top:{y:.0f}px;width:{ancho:.0f}px;font-size:{tam}px;color:{color};text-align:{alinea};font-weight:{peso}">{E(t)}</p>'


def svg(x, y, w, h, dentro, dice):
    return f'<svg style="position:absolute;left:{x}px;top:{y}px" width="{w}" height="{h}" viewBox="0 0 {w} {h}" aria-label="{E(dice)}">{dentro}</svg>'


def rect(x, y, w, h, c, r=0, extra=""):
    return f'<rect x="{x:.1f}" y="{y:.1f}" width="{max(w, 0):.1f}" height="{max(h, 0):.1f}" rx="{r}" fill="{c}" {extra}/>'


def cinta(x0, a0, x1, a1, g, c, op):
    m = (x0 + x1) / 2
    return f'<path d="M{x0:.1f} {a0:.1f} C{m:.1f} {a0:.1f} {m:.1f} {a1:.1f} {x1:.1f} {a1:.1f} L{x1:.1f} {a1 + g:.1f} C{m:.1f} {a1 + g:.1f} {m:.1f} {a0 + g:.1f} {x0:.1f} {a0 + g:.1f} Z" fill="{c}" fill-opacity="{op}"/>'


def sankey(x, y, w, h, capas, flujos, dice, resalta=(), unidad=lambda v: num(v), izq=260, der=300, aire=22):
    """`capas`: listas de nombres, de izquierda a derecha. `flujos`: {(capa, origen, destino): valor}. Cada cinta mide lo que vale."""
    ent = lambda i, n: sum(v for (k, _, b), v in flujos.items() if k == i - 1 and b == n)
    sal = lambda i, n: sum(v for (k, a, _), v in flujos.items() if k == i and a == n)
    val = {(i, n): max(ent(i, n), sal(i, n)) for i, c in enumerate(capas) for n in c}
    tot = max(sum(val[i, n] for n in c) for i, c in enumerate(capas))
    esc = (h - aire * (max(map(len, capas)) - 1)) / tot
    X = [izq + (w - izq - der - 20) * i / (len(capas) - 1) for i in range(len(capas))]
    pos, s, t = {}, "", ""
    for i, c in enumerate(capas):
        y0 = (h - sum(val[i, n] for n in c) * esc - aire * (len(c) - 1)) / 2
        for n in c:
            pos[i, n] = y0
            y0 += val[i, n] * esc + aire
    a0, a1 = dict(pos), dict(pos)
    for (i, a, b), v in sorted(flujos.items(), key=lambda f: (f[0][0], capas[f[0][0]].index(f[0][1]), capas[f[0][0] + 1].index(f[0][2]))):
        on = a in resalta or b in resalta
        s += cinta(X[i] + 20, a0[i, a], X[i + 1], a1[i + 1, b], v * esc, ACENTO if on else PLOMO, .45 if on else .28)
        a0[i, a] += v * esc
        a1[i + 1, b] += v * esc
    for (i, n), y0 in pos.items():
        alto = val[i, n] * esc
        s += rect(X[i], y0, 20, max(alto, 2), ACENTO if n in resalta else TINTA)
        en, c = y + y0 + alto / 2 - 30, f"{unidad(val[i, n])}"
        if i == 0:
            t += p(x + X[i] - 16, en, n, 26, ancho=izq - 16, alinea="right", peso=600) + p(x + X[i] - 16, en + 31, c, 24, SUAVE, izq - 16, "right")
        else:
            t += p(x + X[i] + 34, en, n, 26, ancho=der, peso=600) + p(x + X[i] + 34, en + 31, c, 24, SUAVE, der)
    return svg(x, y, w, h, s, dice) + t


def torta(x, y, d, partes, dice, colores, hueco=.58):
    """`partes`: [(nombre, valor)]. Las palabras van aparte, en la leyenda que arma la lámina."""
    tot, a, s, r, q = sum(v for _, v in partes), -math.pi / 2, "", d / 2, d / 2 * hueco
    for (_, v), c in zip(partes, colores):
        b = a + 2 * math.pi * v / tot
        P = lambda ang, rr: f"{r + rr * math.cos(ang):.2f} {r + rr * math.sin(ang):.2f}"
        g = int(b - a > math.pi)
        s += f'<path d="M{P(a, r)} A{r} {r} 0 {g} 1 {P(b, r)} L{P(b, q)} A{q} {q} 0 {g} 0 {P(a, q)} Z" fill="{c}" stroke="{FONDO}" stroke-width="4"/>'
        a = b
    return svg(x, y, d, d, s, dice)


def barras(x, y, w, filas, dice, alto=34, paso=64, izq=360, der=170, maximo=None, resalta=(), texto=lambda v: num(v), color=PLOMO):
    """`filas`: [(nombre, valor)]. Barras acostadas, una por fila."""
    m, largo, s, t = maximo or max(v for _, v in filas), w - izq - der, "", ""
    for i, (n, v) in enumerate(filas):
        on, b = n in resalta, max(largo * v / m, 2)
        s += rect(izq, i * paso, b, alto, ACENTO if on else color, 4)
        t += p(x + izq - 18, y + i * paso + alto / 2 - 17, n, 26, ancho=izq - 18, alinea="right", peso=600 if on else 400) + p(x + izq + b + 14, y + i * paso + alto / 2 - 17, texto(v), 26, ancho=der + largo - b - 14, peso=600)
    return svg(x, y, w, len(filas) * paso, s, dice) + t


def apiladas(x, y, w, filas, dice, colores=SERIE, alto=46, paso=74, izq=360, der=150, maximo=None, total=lambda v: num(v), dentro=lambda v: num(v), minimo=58):
    m, largo, s, t = maximo or max(sum(v) for _, v in filas), w - izq - der, "", ""
    for i, (n, vs) in enumerate(filas):
        x0 = izq
        t += p(x + izq - 18, y + i * paso + alto / 2 - 17, n, 26, ancho=izq - 18, alinea="right", peso=600)
        for v, c in zip(vs, colores):
            b = largo * v / m
            s += rect(x0, i * paso, b - 2, alto, c)
            if b > minimo:
                t += p(x + x0 + b / 2, y + i * paso + alto / 2 - 16, dentro(v), 24, TINTA if c in ("#E0A100", GRIS, "#E2622A") else "#FDFEFD", b - 4, "center", 600)
            x0 += b
        t += p(x + x0 + 14, y + i * paso + alto / 2 - 18, total(sum(vs)), 28, ancho=der, peso=600)
    return svg(x, y, w, len(filas) * paso, s, dice) + t


def leyenda(x, y, nombres, colores=SERIE, aire=44):
    t = ""
    for n, c in zip(nombres, colores):
        a = round(len(n) * 24 * .55) + 10
        t += f'<div style="position:absolute;left:{x}px;top:{y + 5}px;width:22px;height:22px;border-radius:4px;background:{c}"></div>' + p(x + 34, y, n, 24, SUAVE, a)
        x += 34 + a + aire
    return t


def mosaico(x, y, w, h, partes, dice, color, texto):
    """Mapa de áreas: cada rectángulo mide lo que vale. Reparto de Bruls, Huizing y Van Wijk."""
    partes = sorted(partes, key=lambda q: -q[1])
    esc, s, t, X, Y, W, H = w * h / sum(v for _, v in partes), "", "", 0.0, 0.0, float(w), float(h)
    while partes:
        lado, fila = min(W, H), []
        peor = lambda f: max(max(lado**2 * v * esc / (z := sum(q[1] for q in f) * esc)**2, z**2 / (lado**2 * v * esc)) for _, v in f)
        while partes and (not fila or peor(fila + [partes[0]]) <= peor(fila)):
            fila.append(partes.pop(0))
        g, o = sum(v for _, v in fila) * esc / lado, 0
        for n, v in fila:
            k = v * esc / g
            a, b, c, d = (X, Y + o, g, k) if W >= H else (X + o, Y, k, g)
            s += rect(a, b, c - 3, d - 3, color(n), 3)
            o += k
            for tam in (30, 26, 24):
                pal = max(n.split(), key=len)
                renglones = math.ceil(len(n) * tam * .58 / max(c - 28, 1))
                if len(pal) * tam * .62 < c - 28 and (renglones * tam * 1.15 + 34) < d - 16:
                    tinta = "#FDFEFD" if color(n) != GRIS else TINTA
                    t += f'<p class="b" style="left:{x + a + 12:.0f}px;top:{y + b + 8:.0f}px;width:{c - 24:.0f}px;font-size:{tam}px;color:{tinta};font-weight:600">{E(n)}<br><span style="font-weight:400">{E(texto(v))}</span></p>'
                    break
        X, Y, W, H = (X + g, Y, W - g, H) if W >= H else (X, Y + g, W, H - g)
    return svg(x, y, w, h, s, dice) + t


def calor(x, y, w, filas, columnas, dice, izq=330, alto=58, texto=None, tope=2.2):
    """Tabla de colores: un solo tono, más oscuro es más. `filas`: [(nombre, [valores])], 1 = mes normal."""
    a, s, t = (w - izq) / len(columnas), "", ""
    for j, c in enumerate(columnas):
        t += p(x + izq + a * (j + .5), y, c, 24, SUAVE, a, "center")
    for i, (n, vs) in enumerate(filas):
        t += p(x + izq - 18, y + 44 + i * alto + alto / 2 - 18, n, 26, ancho=izq - 18, alinea="right", peso=600)
        for j, v in enumerate(vs):
            k = max(0, min(1, (v - .5) / (tope - .5)))
            mez = lambda u, z: round(u + (z - u) * k)
            c = "#%02X%02X%02X" % (mez(0xE9, 0xB8), mez(0xEF, 0x3E), mez(0xEC, 0x0E))
            s += rect(izq + j * a, 44 + i * alto, a - 4, alto - 4, c, 3)
            if texto:
                t += p(x + izq + a * (j + .5) - 2, y + 44 + i * alto + alto / 2 - 18, texto(v), 24, "#FDFEFD" if k > .55 else TINTA, a, "center")
    return svg(x, y, w, 44 + len(filas) * alto, s, dice) + t


def lineas(x, y, w, h, anios, vs, dice, color=ACENTO, desde=0, tope=None, area=True):
    m = tope or max(vs) * 1.15
    P = [(w * i / (len(vs) - 1), h - h * (v - desde) / (m - desde)) for i, v in enumerate(vs)]
    d = " L".join(f"{a:.1f} {b:.1f}" for a, b in P)
    s = f'<line x1="0" y1="{h - 1}" x2="{w}" y2="{h - 1}" stroke="{GRIS}" stroke-width="2"/>' + (f'<path d="M0 {h} L{d} L{w} {h} Z" fill="{color}" fill-opacity=".12"/>' if area else "")
    s += f'<path d="M{d}" fill="none" stroke="{color}" stroke-width="4" stroke-linejoin="round"/><circle cx="{P[-1][0] - 6:.1f}" cy="{P[-1][1]:.1f}" r="8" fill="{color}"/>'
    return svg(x, y, w, h, s, dice), P


def prueba():
    import re
    s = sankey(0, 0, 1000, 500, [["a", "b"], ["c"], ["d", "e"]], {(0, "a", "c"): 3, (0, "b", "c"): 1, (1, "c", "d"): 2, (1, "c", "e"): 2}, "x")
    altos = [float(v) for v in re.findall(r'<rect[^>]*height="([\d.]+)"', s)]
    assert abs(altos[0] / altos[1] - 3) < .01 and abs(altos[2] - altos[0] - altos[1]) < .2, altos        # lo que entra es lo que sale
    m = mosaico(0, 0, 1000, 600, [(str(i), i + 1) for i in range(20)], "x", lambda n: GRIS, str)
    r = [tuple(map(float, q)) for q in re.findall(r'<rect x="([\d.]+)" y="([\d.]+)" width="([\d.]+)" height="([\d.]+)"', m)]
    assert len(r) == 20 and abs(sum((c + 3) * (d + 3) for *_, c, d in r) / 6e5 - 1) < .001 and max(a + c for a, _, c, _ in r) <= 1000 and max(b + d for _, b, _, d in r) <= 600
    assert num(1234.5, 1) == "1.234,5" and pct(.256) == "26%"
    print("prueba: bien")


if __name__ == "__main__":
    prueba()
