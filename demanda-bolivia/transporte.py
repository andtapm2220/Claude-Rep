"""Transporte interdepartamental: qué empresas salen, por qué ruta, a qué hora y dónde reciben carga.

    python transporte.py          lee las páginas públicas y guarda datos/transporte/{salidas,sucursales}.parquet
    python transporte.py prueba

Salidas: páginas de rutas de Tickets Bolivia (varias empresas) y la portada de Trans Copacabana S.A.
Sucursales: Trans Copacabana S.A. y Trans Copacabana MEM.
No consulta el rastreo de encomiendas: pide el número de guía de cada cliente y es información suya.
"""
import datetime as dt
import re
import sys
import time

import pandas as pd
import requests
from bs4 import BeautifulSoup

from scraper import AGENTE, AQUI, PAUSA

DATOS = AQUI / "datos" / "transporte"
TB = "https://www.ticketsbolivia.com.bo/"
TCSA = "https://transcopacabanasa.com.bo/"
MEM = "https://www.transcopacabanamem1.com/boleterias"
BOLIVIA = set("""atocha camargo cobija cochabamba copacabana cotagaita el_alto ixiamas la_paz oruro potosi puerto_quijarro robore rurrenabaque samaipata
san_borja san_ignacio_de_velasco san_jose_de_chiquitos san_matias santa_cruz sucre tarija tiwanaku trinidad tupiza uyuni viacha villamontes
villazon vitichi yacuiba bermejo guayaramerin riberalta""".split())
# Pasajeros registrados de enero a noviembre de 2021 (preliminar), copiado del informe de la ATT
ATT = "https://www.att.gob.bo/sites/default/files/archivos_listados_pdf/2022-08-09/Estad%C3%ADsticas%20Sectoriales%20de%20Transportes%20y%20Servicio%20Postal%20-%202021.pdf"
TERMINALES = {"Cochabamba": 2008076, "Santa Cruz": 1379030, "Oruro": 945892, "La Paz": 649643, "Sucre": 513500, "Potosí": 431732,
              "Yacuiba": 309247, "Trinidad": 193214, "Tarija": 140208, "Cobija": 2606}
# Septiembre de 2026, tras quitar la subvención al diésel. Declaración del director de la ATT a El Diario: cambio de las salidas y alza de tarifas
DIARIO = "https://www.eldiario.net/portal/2026/09/23/las-salidas-de-buses-y-la-afluencia-de-pasajeros-bajan-en-50-en-terminales/"
SEPTIEMBRE = {"Cochabamba": ("casi −50%", "hasta 80%"), "La Paz": ("cerca de −30%", "30% a 40%"), "Santa Cruz": ("−35%", "40%"), "Tarija": ("−30%", "10% a 20%"),
              "Sucre": ("regular", "20% a 25%")}
MESES = "Enero Febrero Marzo Abril Mayo Junio Julio Agosto Septiembre Octubre Noviembre Diciembre".split()
HORA = r"\d{1,2}:\d{2}"


def pagina(url):
    r = requests.get(url, headers={"User-Agent": AGENTE}, timeout=40)
    r.raise_for_status()
    r.encoding = "utf-8"
    return r.text


def texto(h):
    return re.sub(r"\s+", " ", BeautifulSoup(h, "lxml").get_text(" ")).strip()


def ciudad(s):
    return s.replace("_", " ").title().replace("Potosi", "Potosí").replace(" De ", " de ")


def salidas_tb(h, origen, destino, url):
    """La tabla trae Empresa | Salida | Llegada. '20:30 PM' es 20:30."""
    for f in BeautifulSoup(h, "lxml").select("tr"):
        c = [x.get_text(" ", strip=True) for x in f.find_all("td")]
        if len(c) >= 2 and (m := re.match(HORA, c[1])):
            yield dict(empresa=c[0], origen=ciudad(origen), destino=ciudad(destino), salida=m[0].zfill(5), fuente="Tickets Bolivia", url=url)


def salidas_tcsa(t):
    for bloque in re.findall(r"SALIDAS TODOS LOS DÍAS DESDE (.*?)(?:COMPRE SU PASAJE|$)", t):
        origen, resto = re.match(r"([A-ZÁÉÍÓÚÑ ]+?) (?=[A-ZÁÉÍÓÚ][a-zé])(.*)", bloque).groups()
        for destino, horas in re.findall(rf"([A-ZÁÉÍÓÚ][a-záéíóú]+(?: [A-Z][a-z]+)?): ((?:{HORA}[ –-]*)+)", resto):
            for x in re.findall(HORA, horas):
                yield dict(empresa="Trans Copacabana S.A.", origen=origen.title(), destino=destino.replace("Potosi", "Potosí"), salida=x.zfill(5), fuente="Página de la empresa", url=TCSA)


def sucursales_tcsa(h):
    """Las pestañas van en el mismo orden que las ciudades del menú."""
    b = BeautifulSoup(h, "lxml")
    for a in b.select("[href^='#'], [data-bs-target], [data-target]"):
        meta = a.get("data-bs-target") or a.get("data-target") or a.get("href")
        caja = b.find(id=meta[1:]) if len(meta) > 1 else None
        if caja:
            for t in caja.find_all("h5"):
                d = re.search(r"Dirección: ?(.+?) ?Teléfonos", t.parent.get_text(" ", strip=True))
                if d:
                    yield dict(empresa="Trans Copacabana S.A.", ciudad=a.get_text(" ", strip=True), oficina=t.get_text(" ", strip=True), direccion=d[1], servicio="Pasajes, carga y encomiendas", url=TCSA + "sucursales")


def sucursales_mem(t):
    ciudades = "Cochabamba|La Paz|Santa Cruz|Sucre|Potosí|Oruro|El Alto|Tarija"
    t, actual = t[t.rfind("OFICINAS", 0, t.find("Cómo llegar")) + 8:], ""
    for x in re.split(r"Cómo llegar", t):
        if m := re.match(rf"\s*({ciudades}) (?=Boletería|Oficina)", x):
            actual, x = m[1], x[m.end():]
        if m := re.match(r"\s*((?:Boletería|Oficina)[^.]*?)(?:\. | (?=Zona |Av\.))(.+?)\.? ?((?:Recepción|Venta)[^:]*?)\.? *Cel", x):
            yield dict(empresa="Trans Copacabana MEM", ciudad=actual, oficina=m[1], direccion=m[2], servicio=m[3], url=MEM)


def serie_ine(codigo, columnas):
    """Primera hoja de un cuadro mensual del INE: una fila por mes (AAAA-MM); los totales anuales se saltan."""
    d = pd.read_parquet(AQUI / "datos" / "ine" / "celdas" / f"{codigo}.parquet")
    p = d[d["hoja"] == d["hoja"].iloc[0]].pivot(index="fila", columns="columna", values="valor")
    anio, filas = None, {}
    for r in p.itertuples(index=False):
        a = re.sub(r"\(p\)", "", str(r[0])).strip()
        if re.match(r"(19|20)\d\d", a):
            anio = a[:4]
        elif anio and a in MESES:
            filas[f"{anio}-{MESES.index(a) + 1:02d}"] = list(r[1:len(columnas) + 1])
    return pd.DataFrame.from_dict(filas, orient="index", columns=columnas).apply(pd.to_numeric, errors="coerce")


def leer():
    DATOS.mkdir(parents=True, exist_ok=True)
    rutas = sorted(set(re.findall(r"pasajes-en-bus/([a-z_]+)-([a-z_]+)\.php", pagina(TB + "panel-de-informacion.php"))))
    rutas = [r for r in rutas if r[0] in BOLIVIA or r[1] in BOLIVIA]
    filas, fallas = list(salidas_tcsa(texto(pagina(TCSA)))), []
    for i, (o, d) in enumerate(rutas, 1):
        url = f"{TB}pasajes-en-bus/{o}-{d}.php"
        try:
            filas += salidas_tb(pagina(url), o, d, url)
        except requests.RequestException as e:
            fallas.append(f"{o}-{d}: {type(e).__name__}")
        if i % 50 == 0:
            print(f"{i}/{len(rutas)} rutas, {len(filas)} salidas", flush=True)
        time.sleep(PAUSA)
    if len(fallas) > len(rutas) / 10:
        sys.exit(f"{len(fallas)} de {len(rutas)} rutas fallaron {fallas[:3]}: se conserva la lectura anterior")
    s = pd.DataFrame(filas).drop_duplicates()
    s["nacional"] = s["origen"].isin({ciudad(x) for x in BOLIVIA}) & s["destino"].isin({ciudad(x) for x in BOLIVIA})
    o = pd.DataFrame([*sucursales_tcsa(pagina(TCSA + "sucursales")), *sucursales_mem(texto(pagina(MEM)))]).drop_duplicates()
    for d, n in ((s, "salidas"), (o, "sucursales")):
        d.assign(leido=dt.date.today().isoformat()).to_parquet(DATOS / f"{n}.parquet", index=False)
    print(f"{len(rutas)} rutas revisadas, {len(fallas)} con falla {fallas[:5]}; {len(s)} salidas de {s['empresa'].nunique()} empresas; {len(o)} sucursales")


def prueba():
    t = "SALIDAS TODOS LOS DÍAS DESDE SANTA CRUZ Cochabamba: 8:30 – 19:00 La Paz: 14:00 COMPRE SU PASAJE AQUÍ SALIDAS TODOS LOS DÍAS DESDE POTOSÍ La Paz: 21:30 COMPRE SU PASAJE"
    assert [(x["origen"], x["destino"], x["salida"]) for x in salidas_tcsa(t)] == [
        ("Santa Cruz", "Cochabamba", "08:30"), ("Santa Cruz", "Cochabamba", "19:00"), ("Santa Cruz", "La Paz", "14:00"), ("Potosí", "La Paz", "21:30")]
    h = "<table><tr><th>Empresa</th></tr><tr><td>El Dorado</td><td>20:30 PM</td><td>03:30 AM</td></tr></table>"
    assert [(x["empresa"], x["salida"], x["destino"]) for x in salidas_tb(h, "la_paz", "potosi", "")] == [("El Dorado", "20:30", "Potosí")]
    m = "OFICINAS OFICINAS La Paz Boletería. Av. Uruguay, Caseta 2A. Venta de Pasajes Cel.: 1 Cómo llegar Oficina Central. Zona X, N° 592. Recepción y entrega de encomiendas. Cel.: 2 Cómo llegar"
    assert [(x["ciudad"], x["oficina"], x["servicio"]) for x in sucursales_mem(m)] == [("La Paz", "Boletería", "Venta de Pasajes"), ("La Paz", "Oficina Central", "Recepción y entrega de encomiendas")]
    assert sum(TERMINALES.values()) == 6573148      # el total que publica la ATT
    print("prueba: bien")


if __name__ == "__main__":
    prueba() if sys.argv[1:] == ["prueba"] else leer()
