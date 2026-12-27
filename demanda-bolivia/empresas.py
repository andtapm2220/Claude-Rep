"""Datos públicos por empresa: SEPREC (base empresarial), SENAPI (marcas), ASFI (emisores) y contexto.

  python empresas.py                    todo
  python empresas.py seprec senapi      solo esas (seprec, senapi, asfi, contexto)
  python empresas.py prueba             prueba corta, sin red

Deja los archivos bajados en datos/empresas/crudo/ (no se vuelven a bajar) y las tablas en
datos/empresas/*.parquet. Necesita pdfplumber y el programa pdftotext (poppler-utils).
No se bajan (26-12-2026): la Gaceta Electrónica de Comercio (gacetadecomercio.gob.bo) pide sus datos a
servicios.seprec.gob.bo, que no está en la red permitida; appweb.asfi.gob.bo corta la conexión.
De personas naturales no guarda nada que las nombre: el titular queda como "PERSONA NATURAL".
"""
import io
import re
import subprocess
import sys
import zipfile
from pathlib import Path
from urllib.parse import unquote, urljoin

import pandas as pd

from scraper import Sitio

SALIDA = Path(__file__).parent / "datos" / "empresas"
CRUDO = SALIDA / "crudo"
MAUFORONDA = Path(__file__).resolve().parents[2] / "mauforonda"     # clones junto al proyecto
SEPREC = "https://www.seprec.gob.bo/index.php/datos/"
SENAPI = "https://www.senapi.gob.bo/gacetas"
ASFI = "https://www.asfi.gob.bo/la/boletines-estadisticos-mercado-valores-%d"
MESES = "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split()
DEPARTAMENTOS = {"La": "La Paz", "Santa": "Santa Cruz", "Cochabamba": "Cochabamba", "Tarija": "Tarija",
                 "Oruro": "Oruro", "Potosí": "Potosí", "Chuquisaca": "Chuquisaca", "Beni": "Beni", "Pando": "Pando"}
# Palabras que delatan a una empresa o entidad. Ante la duda, el titular se trata como persona.
EMPRESA = set("""SA SRL LTDA LTD LIMITADA LIMITED INC LLC GMBH AG BV NV CO COMPANY CORP CORPORATION CORPORACION
SPA SAS SAC SAB CV PLC PTE PTY SARL SL AB OY KG EIRELI SOCIEDAD COMPAÑIA COMPAÑÍA FUNDACION FUNDACIÓN ASOCIACION
ASOCIACIÓN COOPERATIVA UNIVERSIDAD INDUSTRIA INDUSTRIAS EMPRESA LABORATORIO LABORATORIOS GROUP HOLDING HOLDINGS
BANCO IMPORTADORA DISTRIBUIDORA KABUSHIKI KAISHA TRADING INTERNATIONAL""".split())

_sitios = {}


def pedir(url):
    host = url.split("/")[2]
    if host not in _sitios:
        _sitios[host] = Sitio(url, intentos=1)
    r = _sitios[host].get(url)
    r.raise_for_status()
    return r


def bajar(url):
    destino = CRUDO / re.sub(r"[^\w.-]+", "_", unquote(url).split("/")[-1])
    if not destino.exists():
        CRUDO.mkdir(parents=True, exist_ok=True)
        parcial = destino.with_suffix(".tmp")
        parcial.write_bytes(pedir(url).content)
        parcial.replace(destino)
    return destino


def guardar(nombre, filas):
    if not filas:
        raise ValueError(f"{nombre}: no salió ninguna fila (¿cambió el formato?)")
    d = pd.DataFrame(filas)
    SALIDA.mkdir(parents=True, exist_ok=True)
    d.to_parquet(SALIDA / f"{nombre}.parquet", index=False)
    print(f"{nombre}: {len(d)} filas en {SALIDA / nombre}.parquet")
    return d


def numero(texto):
    return int(texto.replace(".", ""))


# --- SEPREC ---

def por_departamento(palabras, cuantos):
    """En un gráfico de barras, suma los `cuantos` números más cercanos en altura a cada departamento."""
    nombres = [p for p in palabras if p["x0"] < 150 and p["text"] in DEPARTAMENTOS and p["top"] > 480]
    numeros = [p for p in palabras if re.fullmatch(r"\d{1,3}(\.\d{3})*", p["text"]) and p["top"] > 480]
    salida = {}
    for n in nombres:
        cerca = sorted((abs(p["top"] - n["top"]), numero(p["text"])) for p in numeros)[:cuantos]
        if len(cerca) == cuantos and cerca[-1][0] <= 35:
            salida[DEPARTAMENTOS[n["text"]]] = sum(v for _, v in cerca)
    return salida


def leer_seprec(ruta, url):
    import pdfplumber
    filas = []
    with pdfplumber.open(ruta) as pdf:
        textos = [(p.extract_text() or "").replace("(cid:415)", "ti").replace("(cid:417)", "tí") for p in pdf.pages]
        todo = "\n".join(textos)
        m = re.search(r"Al mes de (\w+) de (\d{4})", todo)
        total = re.search(r"de las ([\d.]+) unidades", todo)
        if not m or not total:
            return []
        corte = f"{m[2]}-{MESES.index(m[1].lower()) + 1:02d}"

        def fila(dimension, nombre, valor):
            filas.append(dict(corte=corte, dimension=dimension, nombre=nombre, unidades=valor, url=url))

        fila("total", "Bolivia", numero(total[1]))
        for pagina, texto in zip(pdf.pages, textos):
            if "Base Empresarial según departamento" in texto:
                for n, v in por_departamento(pagina.extract_words(), 1).items():
                    fila("departamento", n, v)
            elif "grupo etario según departamento" in texto:       # calculado: adultos + jóvenes
                for n, v in por_departamento(pagina.extract_words(), 2).items():
                    fila("departamento_sumando_edades", n, v)
            elif "ACTIVIDAD" in texto and "TOTAL" in texto:
                suelto = None                                      # número en la línea de arriba del nombre
                for linea in texto.split("ACTIVIDAD", 1)[1].split("TOTAL")[0].splitlines():
                    m = re.fullmatch(r"(.*?)\s*([\d.]+)\s+\d+,\d%", linea.strip())
                    if m and m[1]:
                        fila("actividad", m[1], numero(m[2]))
                    elif m:
                        suelto = numero(m[2])
                    elif suelto and linea.strip():
                        fila("actividad", linea.strip(), suelto)
                        suelto = None
    return filas


def seprec():
    enlaces = re.findall(r'href="([^"]+Informacion-ESTADISTICA-WEB(?!-NUEVAS|-RENOV)[^"]*\.pdf)"', pedir(SEPREC).text)
    filas = []
    for url in dict.fromkeys(enlaces):
        nuevas = leer_seprec(bajar(url), url)
        if not nuevas:
            print(f"seprec: no pude leer {url}")
        filas += nuevas
    d = pd.DataFrame(filas).drop_duplicates(["corte", "dimension", "nombre"], keep="last")
    for corte, g in d.groupby("corte"):
        total = g[g.dimension == "total"].unidades.iloc[0]
        for dim in ("departamento", "departamento_sumando_edades", "actividad"):
            suma = g[g.dimension == dim].unidades.sum()
            if suma != total:
                print(f"seprec {corte}: '{dim}' suma {suma} y el total publicado es {total}")
    guardar("seprec", d.sort_values(["corte", "dimension"]).to_dict("records"))


# --- SENAPI ---

def anonimizar(titular, marca):
    palabras = re.findall(r"\w+", titular.upper().replace(".", "").replace("/", ""))
    if EMPRESA & set(palabras):
        return titular, marca
    propias = {p for p in palabras if len(p) > 3}
    if propias & set(re.findall(r"\w+", marca.upper())):
        marca = "(omitida: nombra al titular)"
    return "PERSONA NATURAL", marca


def leer_gaceta(texto):
    """Fichas de la gaceta de signos distintivos. No lee direcciones ni apoderados."""
    seccion = ""
    bloques = re.split(r"NÚMERO DE PUBLICACIÓN", texto)
    for i, b in enumerate(bloques):
        if i:
            def buscar(patron):
                m = re.search(patron, b, re.S)
                return " ".join(m[1].split()) if m else ""
            cabeza = b.split("GENERO DEL SIGNO")[0]
            numero_pub = re.match(r"\s*(\d+)", cabeza)
            marca = " ".join(re.sub(r"^\s*\d+|NOMBRE DEL SIGNO", " ", cabeza).split())
            titular = buscar(r"FECHA DE SOLICITUD\s+[\d/]+(.*?)DIRECCIÓN DEL TITULAR").replace("NOMBRE DEL TITULAR", "").strip()
            clase = buscar(r"CLASE INTERNACIONAL\s+(\d+)")
            if numero_pub and titular and clase:
                titular, marca = anonimizar(titular, marca)
                yield dict(publicacion=int(numero_pub[1]), marca=marca, clase_niza=int(clase), titular=titular,
                           pais=buscar(r"PAÍS DEL TITULAR\s+([A-Z]{2})\b"), seccion=seccion,
                           genero=buscar(r"GENERO DEL SIGNO\s+(.*?)(?:TIPO DE SIGNO|\n)"),
                           tipo=buscar(r"TIPO DE SIGNO\s+(\S+)"),
                           fecha_solicitud=buscar(r"FECHA DE SOLICITUD\s+([\d/]+)"))
        for m in re.finditer(r"SECCIÓN\s+\d+\s+(\w+)\s+(\w+)", b):      # vale para las fichas que siguen
            seccion = f"{m[1]} {m[2]}".lower()


def senapi(cuantas=2):
    pagina = pedir(SENAPI).text
    enlaces = {int(n): urljoin(SENAPI, u) for u, n in re.findall(r'href="([^"]+/gaceta-(\d+)-signos-\d{8}\.pdf)"', pagina)}
    filas, ruta = [], SALIDA / "senapi_marcas.parquet"
    antes = pd.read_parquet(ruta) if ruta.exists() else pd.DataFrame(columns=["gaceta"])
    for n in sorted(enlaces)[-cuantas:]:
        if n in set(antes.gaceta):                  # ya leída: no se vuelve a bajar
            filas += antes[antes.gaceta == n].to_dict("records")
            continue
        pdf = bajar(enlaces[n])
        texto = subprocess.run(["pdftotext", "-layout", str(pdf), "-"], capture_output=True, text=True, check=True).stdout
        nuevas = list(leer_gaceta(texto))
        esperadas = texto.count("NÚMERO DE PUBLICACIÓN")
        print(f"gaceta {n}: {len(nuevas)} de {esperadas} fichas leídas")
        fecha = re.search(r"(\d{4})(\d\d)(\d\d)\.pdf", enlaces[n])
        filas += [dict(gaceta=n, fecha_gaceta="-".join(fecha.groups()), **f, url=enlaces[n]) for f in nuevas]
        pdf.unlink()      # el PDF trae nombres y direcciones de personas: no se conserva
    viejas = antes[~antes.gaceta.isin([f["gaceta"] for f in filas])]     # las anteriores no se pierden
    guardar("senapi_marcas", viejas.to_dict("records") + filas)


# --- ASFI ---

def leer_boletin(ruta):
    from python_calamine import CalamineWorkbook
    z = zipfile.ZipFile(ruta)
    libro = CalamineWorkbook.from_filelike(io.BytesIO(z.read(next(n for n in z.namelist() if n.endswith(".xlsx")))))
    hoja = lambda n: libro.get_sheet_by_name(n).to_python()
    nombres = {str(f[i + 1]).strip(): str(f[i]).strip() for f in hoja("ABREVIATURAS")
               for i in range(len(f) - 1) if f[i] and re.fullmatch(r"[A-Z]{3}\s*", str(f[i + 1]))}
    corte, filas = None, []
    for h in ("4", "5", "6", "7", "8", "9"):          # balances y resultados por empresa emisora
        codigos, cuadro = {}, ""
        for f in hoja(h):
            textos = [str(c).strip() for c in f if str(c).strip()]
            if not textos:
                continue
            if textos[0].startswith(("BALANCE", "ESTADO DE")):
                cuadro, codigos = ("balance" if textos[0].startswith("BALANCE") else "resultados"), {}
                continue
            m = re.match(r"AL \d+ DE (\w+) DE (\d{4})", textos[0])
            if m:
                corte = f"{m[2]}-{MESES.index(m[1].lower()) + 1:02d}"
                continue
            posibles = {i: str(c).strip() for i, c in enumerate(f) if re.fullmatch(r"\s*[A-Z]{3}\s*", str(c))}
            if len(posibles) > 1 and len(posibles) >= len(textos) - 1:
                codigos = posibles
                continue
            for i, c in codigos.items():
                if isinstance(f[i], float):
                    filas.append(dict(corte=corte, cuadro=cuadro, codigo=c, empresa=nombres.get(c, c),
                                      cuenta=textos[0], bs=f[i]))
    return filas


def asfi():
    hoy = pd.Timestamp.today()
    filas = []
    for anio in (hoy.year - 1, hoy.year):
        pagina = pedir(ASFI % anio).text
        for u in dict.fromkeys(re.findall(r'href="([^"]+Trimestral[^"]+\.zip)"', pagina)):
            url = urljoin(ASFI, u)
            try:
                filas += [dict(**f, url=url) for f in leer_boletin(bajar(url))]
            except Exception as e:      # los boletines viejos pueden tener otra forma
                print(f"asfi: no pude leer {unquote(u)}: {type(e).__name__} {e}")
                antes = SALIDA / "asfi_emisores.parquet"      # lo que ya se había leído de ese boletín no se pierde
                filas += pd.read_parquet(antes).query("url == @url").to_dict("records") if antes.exists() else []
    guardar("asfi_emisores", filas)


# --- Contexto: dólar e inflación, desde las copias de github.com/mauforonda ---

def contexto():
    d = MAUFORONDA / "dolares" / "datos"
    ipc = MAUFORONDA / "indicadores_economicos" / "inflacion" / "datos" / "ine_ipc_general.csv"
    partes = []

    def serie(nombre, fechas, valores, fuente):
        partes.append(pd.DataFrame(dict(fecha=fechas, serie=nombre, valor=valores, fuente=str(fuente))))

    for lado in ("compra", "venta"):
        ruta = d / "binance" / f"{lado}.csv"
        x = pd.read_csv(ruta)
        x = x.assign(fecha=x.timestamp.str[:10]).groupby("fecha").vwap.median().dropna()   # calculado: mediana del día
        serie(f"usdt_paralelo_{lado}", x.index, x.values, ruta)
    for nombre, ruta in [("oficial_compra", d / "oficial" / "compra.csv"),
                         ("referencial_bcb_venta", d / "referencial_bcb" / "venta.csv")]:
        x = pd.read_csv(ruta)
        serie(nombre, x.timestamp.str[:10], x.value, ruta)
    x = pd.read_csv(ipc)
    serie("inflacion_mensual_pct", x.fecha, x.mensual, ipc)
    serie("inflacion_12m_pct", x.fecha, x["12_m"], ipc)
    guardar("contexto", pd.concat(partes).to_dict("records"))


def prueba():
    assert anonimizar("JUAN PEREZ MAMANI", "Pollos Mamani") == ("PERSONA NATURAL", "(omitida: nombra al titular)")
    assert anonimizar("Acme S.R.L.", "ACME")[0] == "Acme S.R.L."
    ficha = """SECCIÓN\n 1\n SOLICITADAS\n DENOMINATIVAS\nNÚMERO DE PUBLICACIÓN 7\nNOMBRE DEL SIGNO  SOL
GENERO DEL SIGNO  Marca Producto  TIPO DE SIGNO  Mixta
NÚMERO DE SOLICITUD 1 - 2026  FECHA DE SOLICITUD 01/02/2026
NOMBRE DEL TITULAR  MARIA QUISPE\nDIRECCIÓN DEL TITULAR  Calle 1\nPAÍS DEL TITULAR  BO\nCLASE INTERNACIONAL  30\n"""
    f, = leer_gaceta(ficha)
    assert (f["marca"], f["clase_niza"], f["titular"], f["seccion"]) == ("SOL", 30, "PERSONA NATURAL", "solicitadas denominativas")
    assert "QUISPE" not in str(f) and "Calle" not in str(f)
    ruta = SALIDA / "seprec.parquet"
    if ruta.exists():
        d = pd.read_parquet(ruta)
        u = d[d.corte == d.corte.max()]
        total = u[u.dimension == "total"].unidades.iloc[0]
        assert u[u.dimension == "actividad"].unidades.sum() == total
        assert u[u.dimension == "departamento_sumando_edades"].unidades.sum() == total
    print("prueba: bien")


if __name__ == "__main__":
    fuentes = {"seprec": seprec, "senapi": senapi, "asfi": asfi, "contexto": contexto, "prueba": prueba}
    fallas = 0
    for nombre in sys.argv[1:] or ["seprec", "senapi", "asfi", "contexto"]:
        try:
            fuentes[nombre]()
        except Exception as e:      # una fuente caída no frena a las demás
            print(f"{nombre}: FALLÓ: {type(e).__name__}: {e}")
            fallas += 1
    sys.exit(1 if fallas else 0)
