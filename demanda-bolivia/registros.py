"""Quién vende, registra o importa qué, según fuentes públicas de Bolivia.

  python registros.py                  ATT y AGEMED
  python registros.py att resueltos    solo esas fuentes
  python registros.py sicoes 5         convocatorias de SICOES, 5 minutos
  python registros.py prueba           prueba corta, sin internet

Guarda en datos/registros/*.parquet. Usa Sitio de scraper.py: respeta robots.txt, pausa 1 s y se
detiene ante 401, 403, 405 o verificaciones. No pasa captchas. No guarda NIT/CI, contactos ni
nombres de personas naturales.

SICOES no entra en la corrida normal: su robots.txt responde 403 y pide decisión del dueño.

Fuentes:
  att        equipos homologados (marca y modelo; el solicitante solo está en PDF escaneados)
  resueltos  contratos resueltos de SICOES desde 2025 (único listado abierto con proveedor y monto)
  sicoes     procesos vigentes y adjudicados de SICOES (sin proveedor ni monto: eso pide captcha)
  agemed     listas de registros sanitarios aprobados (con empresa), precios 2022 y empresas BPM/BPA.
             La disponibilidad LINAME (rep.agemed) pide a repbk.agemed.gob.bo, que no está permitido
"""
import datetime as dt
import html
import io
import re
import sys
import time
from pathlib import Path
from urllib.parse import urljoin

import pandas as pd

from scraper import Bloqueado, Sitio

DATOS = Path(__file__).parent / "datos" / "registros"
MINUTOS = 10
DIAS = 30          # ventana inicial de adjudicaciones de SICOES
RESUELTOS_DESDE = "01/01/2025"
SICOES = "https://www.sicoes.gob.bo"
ATT = "https://api.att.gob.bo/numequip/index.php/person/equipos_homologados"
# Solo se guarda el nombre si es claramente una persona jurídica; lo dudoso cuenta como persona natural.
JURIDICA = re.compile(r"\b(S\.?\s?R\.?\s?L|LTDA|LIMITADA|SOCIEDAD|COOPERATIVA|FUNDACI[OÓ]N|"
                      r"ASOCIACI[OÓ]N ACCIDENTAL|S\.\s?A\.\s?M|S\.\s?A)\b|\bSA\W*$", re.I)


def limpio(x):
    if x is None or str(x) == "None":
        return None
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", str(x))).split()) or None


def proveedor(nombre):
    n = limpio(nombre) or ""
    if "%" in n or re.search("INTEGRANTE", n, re.I):     # asociación: cada integrante se juzga por separado
        cola = re.split(r"INTEGRANTES?\s*:?", n, flags=re.I)[-1]
        partes = [p for p in re.split(r"(?:-\s*)?[\d.,]+\s*%", cola) if p.strip(" -;,")]
        return "ASOCIACION ACCIDENTAL: " + "; ".join(proveedor(p.strip(" -;,")) for p in partes)
    return n if JURIDICA.search(n) and "UNIPERSONAL" not in n.upper() else "PERSONA NATURAL"


def guardar(nombre, filas, clave):
    """Suma a lo ya guardado; si una clave se repite queda la versión nueva."""
    ruta = DATOS / f"{nombre}.parquet"
    d = pd.DataFrame(filas).assign(bajado=f"{dt.datetime.now(dt.timezone.utc):%Y-%m-%d}")
    if ruta.exists():
        d = pd.concat([pd.read_parquet(ruta), d])
    d = d.drop_duplicates(clave, keep="last")
    DATOS.mkdir(parents=True, exist_ok=True)
    d.to_parquet(ruta, index=False)
    return d


# --- ATT ---

def filas_att(texto):
    for tr in re.findall(r"<tr\b.*?</tr>", texto, re.S):
        c = re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)
        if len(c) == 7:
            pdf = re.search(r'href="([^"]+)"', c[4])
            yield dict(numero=int(limpio(c[0])), tipo=limpio(c[1]), marca=limpio(c[2]), modelo=limpio(c[3]),
                       resolucion=limpio(c[4]), vence=limpio(c[5]), condicion=limpio(c[6]),
                       url_resolucion="https://api.att.gob.bo" + pdf[1] if pdf else None)


def att():
    ruta = DATOS / "att_homologados.parquet"
    if ruta.exists() and time.time() - ruta.stat().st_mtime < 7 * 86400:
        print("att: ya bajado hace menos de 7 días")
        return
    r = Sitio(ATT).get(ATT)
    r.raise_for_status()
    filas = list(filas_att(r.content.decode("utf-8", "replace")))
    if not filas:
        raise ValueError("la página no trae la tabla esperada")
    print(f"att: {len(guardar('att_homologados', filas, ['numero']))} equipos")


# --- SICOES ---

class Sicoes(Sitio):
    """La consulta que hace el portal público al abrir una pantalla y al cambiar de página."""

    def __init__(self):
        super().__init__(SICOES)        # robots.txt responde 403: no hay reglas que leer
        r = self.get("/portal/index.php")
        self.token = re.search(r'id="token"[^>]*value="(\w+)"', r.text)[1]

    def formulario(self, ruta, marca, **params):
        """Valores por defecto del formulario de búsqueda, tal como lo envía la página."""
        h = self.get(ruta, **params, token=self.token).text
        f = next(x for x in re.findall(r"<form\b.*?</form>", h, re.S) if marca in x)
        datos = {}
        for etiqueta in re.findall(r"<input\b[^>]*>", f):
            a = dict(re.findall(r'([\w-]+)="?([^"\s>]*)', etiqueta))
            tipo = a.get("type")
            if a.get("name") and tipo not in ("submit", "button") and (
                    tipo not in ("radio", "checkbox") or re.search(r"\bchecked\b", etiqueta)):
                datos[a["name"]] = a.get("value", "on" if tipo in ("radio", "checkbox") else "")
        for nombre in re.findall(r"""<select\b[^>]*name=["']([^"']+)""", f):
            datos[nombre] = ""
        return datos

    def pagina(self, datos, operacion, numero):
        url = self.base + "/portal/contrataciones/operacion.php"
        if not self.robots.can_fetch(url, self.sesion.headers["User-Agent"]):
            raise Bloqueado("robots.txt no permite la consulta")
        time.sleep(max(0, self.ultima + self.pausa - time.monotonic()))
        r = self.sesion.post(url, timeout=60, allow_redirects=False,
                             headers={"X-Requested-With": "XMLHttpRequest"},
                             data={**datos, "operacion": operacion, "autocorrector": "", "nroRegistros": 10,
                                   "draw": numero, "start": 0, "length": 10, "captcha": ""})
        self.ultima = time.monotonic()
        if r.status_code != 200:
            raise Bloqueado(f"{r.status_code} en operacion.php")
        d = r.json()
        if d.get("codigoError"):
            raise Bloqueado(f"la consulta devolvió codigoError {d['codigoError']}")
        # Los nombres de las claves cambian en cada respuesta; el orden es el de las columnas de la tabla.
        return [list(x.values()) for x in d.get("data") or []], int(d.get("recordsTotal") or 0)


def fila_proceso(v):
    if len(v) not in (12, 14):     # 14 si se piden fecha de adjudicación y departamento
        raise ValueError(f"SICOES cambió sus columnas: {len(v)}")
    # v[9:12] son archivos, formularios (con captcha) y ficha: no se guardan.
    f = dict(cuce=limpio(v[0]), entidad=limpio(v[1]), tipo=limpio(v[2]), modalidad=limpio(v[3]),
             objeto=limpio(v[4]), subasta=limpio(v[5]), fecha_publicacion=limpio(v[6]),
             fecha_presentacion=limpio(v[7]), estado=limpio(v[8]), fecha_adjudicacion=None, departamento=None)
    if len(v) == 14:
        f.update(fecha_adjudicacion=limpio(v[12]), departamento=limpio(v[13]))
    return f


def fila_resuelto(v):
    if len(v) != 11:
        raise ValueError(f"SICOES cambió sus columnas: {len(v)} en vez de 11")
    return dict(proveedor=proveedor(v[1]), entidad=limpio(v[2]), cuce=limpio(v[3]), objeto=limpio(v[4]),
                monto_bs=limpio(v[5]), fecha_suscripcion=limpio(v[6]), fecha_resolucion=limpio(v[7]),
                causante=limpio(v[8]), causal=limpio(v[9]))


def sicoes(minutos=MINUTOS * 2):
    """Convocatorias vigentes y procesos adjudicados o desiertos de los últimos DIAS días."""
    limite = time.monotonic() + float(minutos) * 60
    pantalla = "/portal/contrataciones/busqueda/convocatorias.php"
    hoy = dt.date.today()
    marca = DATOS / "adjudicados_completo.txt"     # fecha de la última vez que se leyó toda la ventana
    desde = dt.date.fromisoformat(marca.read_text()) - dt.timedelta(days=7) if marca.exists() else hoy - dt.timedelta(days=DIAS)
    criterios = dict(desiertaDesde=f"{desde:%d/%m/%Y}", desiertaHasta=f"{hoy:%d/%m/%Y}",
                     fechaAdjudicacionDespliegue="on", dptoDespliegue="on")
    ruta = DATOS / "sicoes_procesos.parquet"
    for vista, pestana, extra in (("vigentes", "Simple", {}), ("adjudicados", "Avanzada", criterios)):
        s = Sicoes()     # cada pantalla trae su propio token: una visita nueva por consulta
        formulario = {**s.formulario(pantalla, f'data-tipo="{pestana}"', tipo="convNacional"), **extra}
        n = 1
        if vista == "adjudicados" and not marca.exists() and ruta.exists():     # retomar lo que quedó a medias
            n = max(1, int((pd.read_parquet(ruta)["vista"] == vista).sum()) // 10 - 1)
        leidas, total, filas = (n - 1) * 10, 0, []
        try:
            while time.monotonic() < limite:
                pagina, total = s.pagina(formulario, "convNacional", n)
                filas += [dict(fila_proceso(v), vista=vista) for v in pagina]
                leidas, n = leidas + len(pagina), n + 1
                if len(filas) >= 500:
                    guardar("sicoes_procesos", filas, ["cuce"])
                    filas = []
                if len(pagina) < 10 or leidas >= total:
                    break
        finally:
            if filas:
                guardar("sicoes_procesos", filas, ["cuce"])
        if vista == "adjudicados" and total and leidas >= total:
            marca.write_text(f"{hoy}")
        print(f"sicoes {vista}: {leidas} leídos de {total}" + (f" (desde {desde})" if vista == "adjudicados" else ""))


def resueltos(minutos=MINUTOS * 2):
    limite = time.monotonic() + float(minutos) * 60
    s = Sicoes()
    datos = s.formulario("/portal/contrataciones/busqueda/contResueltos.php", 'id="formSimple"')
    marca = DATOS / "resueltos_completo.txt"     # solo existe si alguna vez se leyó todo
    datos["resolucionDesde"] = RESUELTOS_DESDE
    if marca.exists():                           # lo demás ya está: solo los últimos 90 días
        desde = dt.date.fromisoformat(marca.read_text()) - dt.timedelta(days=90)
        datos["resolucionDesde"] = f"{desde:%d/%m/%Y}"
    ruta, n = DATOS / "sicoes_resueltos.parquet", 1
    if not marca.exists() and ruta.exists():     # retomar lo que quedó a medias
        n = max(1, len(pd.read_parquet(ruta)) // 10 - 1)
    leidas, total, filas = (n - 1) * 10, n * 10 + 1, []
    clave = ["cuce", "proveedor", "fecha_resolucion", "monto_bs"]
    try:
        while leidas < total and time.monotonic() < limite:
            pagina, total = s.pagina(datos, "contResueltos", n)
            if not pagina:
                break
            filas += [fila_resuelto(v) for v in pagina]
            leidas += len(pagina)
            n += 1
            if len(filas) >= 500:
                guardar("sicoes_resueltos", filas, clave)
                filas = []
    finally:
        if filas:
            guardar("sicoes_resueltos", filas, clave)
    if leidas >= total:
        marca.write_text(f"{dt.date.today()}")
    print(f"resueltos: {leidas} leídos de {total} desde {datos['resolucionDesde']}")


AGEMED = "https://www.agemed.gob.bo/"
API_AGEMED = "https://apiwww.agemed.gob.bo"     # de aquí carga su contenido la página
# Páginas donde se publican los Excel y qué enlaces se toman de cada una.
LISTAS = {"circulares/contenido": r"comunicado/\d{4}/[^/]+\.xlsx$",
          "dtu/contenido": r"precios/ListaPreciosMedicamentos\d+\.xlsx$",
          "vigilanciacontrol/contenido": r"^archivos_vigilancia/BPM_BPA\.xlsx$"}


def raiz(nombre):
    """El nombre sin signos ni forma jurídica: 'Drogueria Inti S.A.' -> 'DROGUERIAINTI'."""
    n = re.sub(r"\b(S\.?R\.?L|LTDA|S\.?A)\b\.?", "", (nombre or "").upper())
    return re.sub(r"\W", "", n)


def titular(nombre, conocidas):
    """Como proveedor(), pero reconoce a una empresa escrita sin 'S.R.L.' si en otra fila sí lo trae."""
    p = proveedor(nombre)
    return conocidas.get(raiz(nombre), p) if p == "PERSONA NATURAL" else p


def tabla(hoja):
    """Filas como diccionarios; el encabezado es la fila que nombra a la empresa."""
    enc = None
    for f in hoja:
        c = [" ".join(str(x).split()) for x in f]
        if enc is None:
            if any(x.upper().startswith(("EMPRESA", "LABORATORIO")) for x in c) and sum(map(bool, c)) > 3:
                enc = [x.upper() for x in c]
        elif sum(map(bool, c)) > 2:
            yield dict(zip(enc, c))


def columna(f, *patrones):
    for p in patrones:
        for k, v in f.items():
            if re.search(p, k):
                return v or None


def filas_registro(hoja, nombre_hoja):
    for f in tabla(hoja):
        registro = columna(f, r"R\.S\.", "REGISTRO SANITARIO")
        empresa = columna(f, "^EMPRESA")
        if registro and empresa:      # las hojas de certificados y notificaciones no traen ambas
            yield dict(tipo=nombre_hoja.strip().upper(), registro=re.sub(r"\.0$", "", registro),
                       codigo=columna(f, "C[OÓ]DIGO.*PRODUCTO", "^$"), empresa=empresa,
                       tramite=columna(f, "TIPO DE SERVICIO"), fecha=columna(f, "^FECHA"), estado=columna(f, "^ESTADO"))


def filas_precios(hoja):
    for f in tabla(hoja):
        yield dict(registro=re.sub(r"\.0$", "", columna(f, "REG") or ""), generico=columna(f, "GEN[EÉ]RICO"),
                   comercial=columna(f, "COMERCIAL"), forma=columna(f, "^FORMA"),
                   concentracion=columna(f, "CONCENTRAC"), pais=columna(f, "PA[IÍ]S"),
                   presentacion=columna(f, "PRESENTAC"), empresa=columna(f, "^EMPRESA"),
                   precio_max_importador_bs=columna(f, "LABORATORIO NACIONAL"),
                   precio_max_farmacia_bs=columna(f, "FARMACIA"))


def filas_certificadas(hoja):
    for f in tabla(hoja):       # la dirección no se guarda
        yield dict(certificado=columna(f, "N[UÚ]MERO"), empresa=columna(f, "^EMPRESA"),
                   actividad=columna(f, "^ACTIVIDAD"), certificacion=columna(f, "^CERTIFICAC"),
                   linea=columna(f, "L[IÍ]NEA"), departamento=columna(f, "DEPARTAMENTO"),
                   desde=columna(f, "INICIAL"), hasta=columna(f, "FINAL"), estado=columna(f, "^ESTADO"))


def agemed():
    from python_calamine import CalamineWorkbook
    ruta = DATOS / "agemed_registros.parquet"
    if ruta.exists() and time.time() - ruta.stat().st_mtime < 7 * 86400:
        print("agemed: ya bajado hace menos de 7 días")
        return
    api, web = Sitio(API_AGEMED, intentos=1), Sitio(AGEMED, intentos=2)
    paginas = {x["cod"]: x["endpoint_v2"] for x in api.get("/api/v2/rutas").json()["data"]}
    registros, precios, certificadas = [], [], []
    for cod, patron in LISTAS.items():
        texto = api.get(paginas[cod]).json()["data"]["contenido"]
        enlaces = re.findall(r'href="([^"]+)"', texto)
        for enlace in dict.fromkeys(e for e in enlaces if re.search(patron, e.split("agemed.gob.bo/")[-1])):
            url = urljoin(AGEMED, enlace)
            r = web.get(url)
            if not r.ok:
                print(f"agemed: {r.status_code} en {url}")
                continue
            libro = CalamineWorkbook.from_filelike(io.BytesIO(r.content))
            for nombre in libro.sheet_names:
                hoja = libro.get_sheet_by_name(nombre).to_python()
                if cod == "circulares/contenido":
                    registros += [dict(f, url=url) for f in filas_registro(hoja, nombre)]
                elif cod == "dtu/contenido":
                    precios += [dict(f, url=url) for f in filas_precios(hoja)]
                else:
                    certificadas += [dict(f, url=url) for f in filas_certificadas(hoja)]
    conocidas = {}
    for f in certificadas + precios + registros:
        if proveedor(f["empresa"]) != "PERSONA NATURAL":
            conocidas.setdefault(raiz(f["empresa"]), proveedor(f["empresa"]))
    for f in certificadas + precios + registros:
        if (f["empresa"] or "").upper().startswith("TODAS"):     # "todas a nivel general": no es una empresa
            f["empresa"] = None
        else:
            f["empresa"] = titular(f["empresa"], conocidas)
    for nombre, filas, clave in (
            ("agemed_registros", registros, ["tipo", "registro", "codigo", "fecha", "tramite", "empresa"]),
            ("agemed_precios", precios, ["registro", "generico", "comercial", "presentacion", "empresa"]),
            ("agemed_certificadas", certificadas, ["certificado", "empresa", "linea", "desde"])):
        if not filas:
            print(f"agemed: {nombre} salió vacío (¿cambió el formato?)")
            continue
        d = guardar(nombre, filas, clave)
        print(f"{nombre}: {len(d)} filas, {(d['empresa'] == 'PERSONA NATURAL').sum()} sin razón social clara")


def prueba():
    assert proveedor("Constructora Andes S.R.L.") == "Constructora Andes S.R.L."
    a = proveedor('"AA X" Integrantes : ROJAS ANA - 50% OBRAS SUR S.R.L. - 50%')
    assert a == "ASOCIACION ACCIDENTAL: PERSONA NATURAL; OBRAS SUR S.R.L."
    assert proveedor("Juan Perez Mamani") == proveedor("Empresa Unipersonal Perez SRL") == "PERSONA NATURAL"
    celdas = ["1", "Radio", "ACME", "X1", '<a href="/numequip/uploads/a.pdf">a.pdf</a>', "2030-01-01", "Vigente"]
    f = next(filas_att("<tr>" + "".join(f"<td>{c}</td>" for c in celdas) + "</tr>"))
    assert f["marca"] == "ACME" and f["url_resolucion"].endswith("/a.pdf")
    r = fila_resuelto(["123", "Ana Rojas", "E", "C-1", "O", "10", "01/01/2026", "02/01/2026", "x", "y", ""])
    assert r["proveedor"] == "PERSONA NATURAL" and "123" not in r.values()
    hoja = [["LISTA"], ["Nº", "FECHA DE ATENCIÓN ", "EMPRESA", "CODIGO DE PRODUCTO", "N° R.S.", "ESTADO"],
            ["1", "2026-01-02", "DROGUERIA INTI", "NN", "93255.0", "APROBADO "]]
    g, = filas_registro(hoja, "MEDICAMENTOS")
    assert (g["registro"], g["codigo"], g["fecha"]) == ("93255", "NN", "2026-01-02")
    assert titular(g["empresa"], {raiz("Droguería INTI S.A.".replace("í", "i")): "DROGUERIA INTI S.A."}) == "DROGUERIA INTI S.A."
    assert titular("Juan Perez", {}) == "PERSONA NATURAL"
    print("prueba: bien")


def main(args):
    fuentes = dict(att=att, resueltos=resueltos, sicoes=sicoes, agemed=agemed, prueba=prueba)
    if args[:1] and args[0] in ("sicoes", "resueltos") and len(args) == 2 and args[1].replace(".", "").isdigit():
        return fuentes[args[0]](args[1])
    if set(args) - set(fuentes):
        sys.exit(f"Fuentes: {', '.join(fuentes)}")
    for nombre in args or ["att", "agemed"]:
        try:
            fuentes[nombre]()
        except Exception as e:     # una fuente caída no frena a las demás
            print(f"{nombre}: detenido. {type(e).__name__}: {e}"[:300])


if __name__ == "__main__":
    main(sys.argv[1:])
