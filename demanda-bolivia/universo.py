"""Universo de comercios de Bolivia: lo visible en Overture Maps y lo estimado con el Censo 2024.

Uso:  python universo.py            (baja Overture solo si hay version nueva)
      python universo.py --prueba   (prueba corta, sin internet)

DATO = leido de una fuente; CALCULO = sale de datos; SUPUESTO = elegido por nosotros (cambiable).
No se guardan telefonos ni correos y no se visita ningun sitio de negocios.
"""
import os, re, sys
from pathlib import Path
from urllib.parse import urlsplit

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

AQUI = Path(__file__).resolve().parent
SALIDA = AQUI / "datos" / "universo"
CENSO = Path(os.environ.get("ATLAS", AQUI.parent.parent / "mauforonda" / "atlasurbano")) / "datos"
S3 = "https://overturemaps-us-west-2.s3.us-west-2.amazonaws.com/"

# SUPUESTOS: (bajo, central, alto). Cambiarlos aqui.
SUP = {
    "sin_ficha": (0.50, 0.75, 1.00),   # comercio por persona en manzanos sin ficha, respecto a los con ficha
    "menudeo": (0.75, 0.85, 0.92),     # parte de "venta, y reparacion de vehiculos" que es comercio al publico
    "por_negocio": (2.5, 1.7, 1.3),    # personas ocupadas por negocio o puesto (menos personas = mas negocios)
    "rural": (0.10, 0.20, 0.35),       # comercio por persona del rural disperso, respecto a lo amanzanado
}
POB_PAIS = 11_365_333  # SUPUESTO externo: poblacion Censo 2024 (INE), no verificada por este script
CONURBACIONES = {  # SUPUESTO: que municipios forman cada ciudad
    "Area La Paz - El Alto": ["Nuestra Señora De La Paz", "El Alto", "Viacha"],
    "Area Santa Cruz": ["Santa Cruz De La Sierra", "Warnes", "La Guardia", "Cotoca", "El Torno", "Porongo"],
    "Area Cochabamba": ["Cochabamba", "Sacaba", "Quillacollo", "Colcapirhua", "Tiquipaya", "Vinto", "Sipesipe"],
}
# Paginas que no son dominio propio (redes, enlaces, acortadores, mercados, sitios gratis)
NO_PROPIO = set("""facebook instagram fb whatsapp wa tiktok youtube youtu twitter x linkedin pinterest telegram t
 linktr linkin beacons bio taplink campsite lnk bit tinyurl goo cutt rebrand ow is
 google goo business page sites blogspot wordpress wixsite wix weebly webnode jimdo jimdofree godaddysites
 square myshopify negocio ueniweb canva carrd yolasite webs kyte principalwebsite treinta sumerlabs atom netlify vercel
 odoo marea vercatalogo ola placeweb company callbell jimdosite share web mitiendanube acortar pency walink w g
 hotmail gmail outlook simplesite glideapp glide linko flow pages vymaps wikipedia threads olistshops catalog-st www
 mercadolibre mercadolivre amazon ebay aliexpress alibaba shein temu olx desertcart ubuy linio
 pedidosya yaigo booking tripadvisor foursquare waze apple spotify""".split())
# Marcas y cadenas extranjeras evidentes (lista corta hecha a mano: SUPUESTO)
MARCAS = set("""adidas nike puma reebok samsung lg sony huawei xiaomi motorola apple dell hp lenovo epson canon nikon
 toyota nissan suzuki hyundai kia chevrolet ford volkswagen renault mitsubishi mazda honda yamaha bmw audi volvo jeep
 peugeot mercedes mercedes-benz scania hino isuzu jac foton changan greatwall haval chery bosch makita dewalt stihl
 herbalife natura avon yanbal omnilife belcorp esika tupperware oriflame amway fuxion
 zara hm levis levi tommy lacoste guess skechers crocs converse vans newbalance underarmour columbia thenorthface
 bata loccitane swarovski pandora rolex casio goodyear michelin bridgestone pirelli shell castrol mobil
 sherwin-williams sherwin 3m siemens schneider-electric philips whirlpool mabe electrolux oster myhbl ashleyfurniture tous
 ferragamo mango ducati benetton armaniexchange hugoboss aldoshoes purificaciongarcia hihonor honor kryolan opple autel
 totto leonisa coronabrazil gamaitaly
 coca-cola cocacola pepsi nestle unilever starbucks mcdonalds burgerking subway dhl fedex westernunion kavak""".split())
GENERICOS_2 = {"com", "net", "org", "gob", "gov", "edu"}


def dominio(url):
    """Dominio propio de una direccion web, o None si es red social, enlace, mercado, etc."""
    url = (url or "").strip().lower()
    try:
        host = urlsplit(url if "//" in url else "//" + url).hostname or ""
    except ValueError:
        return None
    p = host.removeprefix("www.").strip(".").split(".")
    if len(p) < 2 or p[-1].isdigit():
        return None
    n = 3 if len(p) > 2 and len(p[-1]) == 2 and p[-2] in GENERICOS_2 else 2
    d = p[-n:]
    if d[0] in NO_PROPIO or d[0] in MARCAS or "gob" in d or "edu" in d:
        return None
    if len(d[-1]) == 2 and d[-1] != "bo" and not (d[-1] in ("co", "io") and n == 2):
        return None  # dominio de otro pais
    return ".".join(d)


RED = re.compile(r"(?:^|//|\.)(facebook|fb|instagram|tiktok)\.com/@?([^/?#\s]+)", re.I)


def redes(urls):
    """Paginas publicas del negocio en Facebook, Instagram y TikTok, como 'red/cuenta'."""
    cuentas = {(m[1].lower().replace("fb", "facebook"), m[2].lower()) for u in urls or [] if (m := RED.search(u or ""))}
    return sorted(f"{r}/{c}" for r, c in cuentas if c not in ("profile.php", "pages", "p", "reel", "share", "groups", "marketplace"))


def limpiar(nombre):
    """Quita correos y numeros largos (telefonos) que a veces vienen dentro del nombre."""
    return re.sub(r"\S+@\S+|\+?\d[\d \-]{5,}\d", "", nombre or "").strip()


def bajar():
    """Baja la ultima version de Overture (recuadro de Bolivia). Si ya esta, no hace nada."""
    import requests, pyarrow.dataset as ds, pyarrow.compute as pc, pyarrow.fs as fs
    r = requests.get(S3, params={"list-type": 2, "prefix": "release/", "delimiter": "/"}, timeout=60)
    r.raise_for_status()
    version = sorted(x for x in re.findall(r"<Prefix>([^<]+/)</Prefix>", r.text) if x != "release/")[-1]
    destino = SALIDA / "lugares.parquet"
    if destino.exists() and (pq.read_schema(destino).metadata or {}).get(b"version") == version.encode() \
            and "redes" in pq.read_schema(destino).names:
        print("Overture al dia:", version)
        return pd.read_parquet(destino), version
    print("Bajando Overture", version, "(tarda varios minutos)", flush=True)
    extra = {}
    if os.environ.get("HTTPS_PROXY"):
        extra["proxy_options"] = os.environ["HTTPS_PROXY"]
    ca = os.environ.get("SSL_CERT_FILE") or "/root/.ccr/ca-bundle.crt"
    if os.path.exists(ca):
        extra["tls_ca_file_path"] = ca
    s3 = fs.S3FileSystem(anonymous=True, region="us-west-2", **extra)
    d = ds.dataset(f"overturemaps-us-west-2/{version}theme=places/type=place/", filesystem=s3, format="parquet")
    caja = ((pc.field("bbox", "xmin") > -69.7) & (pc.field("bbox", "xmax") < -57.4)
            & (pc.field("bbox", "ymin") > -22.95) & (pc.field("bbox", "ymax") < -9.6))
    t = d.to_table(columns=["names", "taxonomy", "basic_category", "addresses", "websites", "socials", "confidence", "bbox"],
                   filter=caja)
    filas = []
    for x in t.to_pylist():
        j = ((x["taxonomy"] or {}).get("hierarchy") or []) + [None, None]
        dir_ = (x["addresses"] or [{}])[0]
        dom = next(filter(None, map(dominio, x["websites"] or [])), None)
        filas.append((limpiar((x["names"] or {}).get("primary")), j[0], j[1], x["basic_category"],
                      dir_.get("country"), x["bbox"]["xmin"], x["bbox"]["ymin"], x["confidence"], dom,
                      redes((x["socials"] or []) + (x["websites"] or []))))
    df = pd.DataFrame(filas, columns="nombre grupo rubro rubro_fino pais lon lat confianza dominio redes".split())
    SALIDA.mkdir(parents=True, exist_ok=True)
    tabla = pa.Table.from_pandas(df, preserve_index=False)
    pq.write_table(tabla.replace_schema_metadata({**tabla.schema.metadata, b"version": version.encode()}), destino)
    return df, version


def censo():
    """Manzanos (geometria) y resumen por municipio. DATO del Censo 2024 via atlasurbano."""
    m = pd.read_parquet(CENSO / "manzanos.parquet", columns=["departamento", "municipio", "codigo", "geometry"])
    p = pd.read_parquet(CENSO / "poblacion.parquet")
    f = pd.read_parquet(CENSO / "fichas.parquet").set_index("codigo")
    suma = lambda pref: f[[c for c in f.columns if c.startswith(pref)]].sum(axis=1)
    v = pd.DataFrame({
        "comercio": suma("actividad_comercio_"), "ocupados": suma("actividad_"),
        "agro": suma("actividad_agricultura_"), "propia": suma("ocupacion_cuentapropia_"),
        "superior": suma("educacion_superior_"), "internet": f["tics_internet"],
        "viv_ocup": f["viviendatipo_personaspresentes"]})
    t = m.drop(columns="geometry").merge(p, on="codigo").merge(v, left_on="codigo", right_index=True, how="left")
    t["pob_ficha"] = t.personas.where(t.comercio.notna(), 0)
    g = t.groupby(["departamento", "municipio"])
    r = g[["personas", "viviendas", "pob_ficha"] + list(v.columns)].sum()
    r["manzanos"] = g.size()
    return m, r.reset_index()


def ubicar(lugares, manzanos, max_grados=0.01):
    """Municipio de cada lugar: el del manzano mas cercano (hasta ~1 km). CALCULO."""
    import shapely
    arbol = shapely.STRtree(shapely.from_wkb(manzanos.geometry.values))
    i, j = arbol.query_nearest(shapely.points(lugares.lon, lugares.lat), max_distance=max_grados, all_matches=False)
    out = lugares.copy()
    for c in ("departamento", "municipio"):
        col = np.full(len(out), None, dtype=object)
        col[i] = manzanos[c].values[j]
        out[c] = col
    return out


def modelar(r):
    """Predice comercios VISIBLES en Overture por municipio; valida dejando fuera un departamento cada vez."""
    from sklearn.ensemble import HistGradientBoostingRegressor
    from sklearn.linear_model import PoissonRegressor
    from sklearn.metrics import mean_poisson_deviance
    from sklearn.model_selection import LeaveOneGroupOut
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    pob, pf = r.personas.clip(lower=1), r.pob_ficha.clip(lower=1)
    X = pd.DataFrame({
        "log_pob": np.log(pob), "pob_por_manzano": r.personas / r.manzanos,
        "comercio": r.comercio / pf, "agro": r.agro / pf, "propia": r.propia / pf,
        "superior": r.superior / pf, "internet": r.internet / r.viv_ocup.clip(lower=1)}).fillna(0)
    y, tasa = r.visibles.values, r.visibles / pob
    peso = pob / pob.mean()

    def glm():
        return make_pipeline(StandardScaler(), PoissonRegressor(alpha=1e-3, max_iter=2000)), "poissonregressor__sample_weight"

    def gbm():
        return HistGradientBoostingRegressor(loss="poisson", max_depth=2, learning_rate=0.03,
                                             max_iter=200, min_samples_leaf=20, random_state=0), "sample_weight"

    preds = {"solo poblacion": np.zeros(len(r)), "Poisson lineal": np.zeros(len(r)), "gradient boosting": np.zeros(len(r))}
    for ent, pru in LeaveOneGroupOut().split(X, y, r.departamento):
        preds["solo poblacion"][pru] = y[ent].sum() / pob.values[ent].sum() * pob.values[pru]
        for nombre, hacer in (("Poisson lineal", glm), ("gradient boosting", gbm)):
            mod, arg = hacer()
            mod.fit(X.iloc[ent], tasa.iloc[ent], **{arg: peso.iloc[ent]})
            preds[nombre][pru] = mod.predict(X.iloc[pru]) * pob.values[pru]
    nulo = mean_poisson_deviance(y, np.full(len(y), y.mean()))
    grande = y >= 50
    met = pd.DataFrame([{
        "modelo": n, "desviacion_poisson": mean_poisson_deviance(y, p + 1e-9),
        "explicada_vs_media": 1 - mean_poisson_deviance(y, p + 1e-9) / nulo,
        "error_abs_medio": np.abs(y - p).mean(),
        "error_rel_mediano_munis_50mas": np.median(np.abs(p[grande] - y[grande]) / y[grande]),
        "total_predicho_sobre_observado": p.sum() / y.sum()} for n, p in preds.items()])
    mejor = met.sort_values("desviacion_poisson").modelo.iloc[0]
    pred = preds[mejor]
    # intervalo 80% empirico: como se reparte observado/predicho fuera de muestra
    q = np.quantile((y[grande] + 0.5) / (pred[grande] + 0.5), [0.1, 0.9])
    return pred, q, met, mejor, int(grande.sum())


def ancla(r, k):
    """Negocios estimados en manzanos, escenario k (0 bajo, 1 central, 2 alto). CALCULO con SUPUESTOS."""
    por_persona = r.comercio / r.pob_ficha.clip(lower=1)
    # municipios sin ninguna ficha usan la tasa nacional
    por_persona = por_persona.where(r.pob_ficha > 0, r.comercio.sum() / r.pob_ficha.sum())
    ocupados = r.comercio + por_persona * (r.personas - r.pob_ficha) * SUP["sin_ficha"][k]
    return ocupados * SUP["menudeo"][k] / SUP["por_negocio"][k]


def rural(r, k):
    """Negocios fuera de manzanos (solo total pais). CALCULO con SUPUESTOS."""
    tasa = r.comercio.sum() / r.pob_ficha.sum()
    return (POB_PAIS - r.personas.sum()) * tasa * SUP["rural"][k] * SUP["menudeo"][k] / SUP["por_negocio"][k]


def main():
    lugares, version = bajar()
    manzanos, r = censo()
    bo = ubicar(lugares[lugares.pais == "BO"].reset_index(drop=True), manzanos)
    com = bo[bo.grupo == "shopping"].copy()
    com["rubro"] = com.rubro.fillna("sin_detalle")
    com[["departamento", "municipio", "rubro", "rubro_fino", "nombre", "lon", "lat", "confianza", "dominio", "redes"]] \
        .to_parquet(SALIDA / "comercios.parquet", index=False)
    clave = ["departamento", "municipio"]
    com.fillna({c: "(fuera de manzanos)" for c in clave}).assign(conf50=com.confianza >= 0.5) \
        .groupby(clave + ["rubro"]).agg(comercios=("conf50", "size"), con_confianza_50=("conf50", "sum")) \
        .reset_index().to_csv(SALIDA / "comercios_municipio_rubro.csv", index=False)

    # Dominios propios nuevos. Se descartan los que aparecen mas fuera de Bolivia que dentro (marcas de vecinos).
    ya = set(pd.read_csv(AQUI / "tiendas_bo.csv").sitio.str.lower().str.removeprefix("www."))
    fuera = lugares[lugares.pais != "BO"].dominio.value_counts()
    d = com.dropna(subset=["dominio"])
    dentro = d.dominio.map(bo.dominio.value_counts())
    d = d[~d.dominio.isin(ya) & ~(d.dominio.map(fuera).fillna(0) > dentro)]
    d = d.sort_values("confianza", ascending=False).drop_duplicates("dominio")
    d = d.assign(ciudad=d.municipio.fillna("(fuera de manzanos)"), rubro=d.rubro_fino.fillna(d.rubro),
                 confianza=d.confianza.round(2))
    d[["dominio", "nombre", "rubro", "ciudad", "confianza"]].to_csv(AQUI / "dominios_overture.csv", index=False)

    r = r.merge(com.groupby(clave).agg(visibles=("lon", "size"), visibles_conf50=("confianza", lambda s: (s >= .5).sum()))
                .reset_index(), on=clave, how="left").fillna({"visibles": 0, "visibles_conf50": 0})
    pred, q, met, mejor, n_q = modelar(r)
    r["modelo_visibles"], r["modelo_bajo"], r["modelo_alto"] = pred, pred * q[0], pred * q[1]
    for k, n in enumerate(("negocios_bajo", "negocios_central", "negocios_alto")):
        r[n] = ancla(r, k)
    r["cobertura_overture_central"] = r.visibles / r.negocios_central.clip(lower=1)
    r.round(3).to_csv(SALIDA / "estimacion_municipios.csv", index=False)

    cols = ["personas", "visibles", "visibles_conf50", "modelo_visibles", "negocios_bajo", "negocios_central", "negocios_alto"]
    filas = {m: r[r.municipio == m][cols].sum() for m in r.nlargest(10, "personas").municipio}
    for nombre, munis in CONURBACIONES.items():
        filas[nombre] = r[r.municipio.isin(munis)][cols].sum()
    filas["TOTAL en manzanos"] = r[cols].sum()
    pais = r[cols].sum()
    pais["personas"] = POB_PAIS
    sin_muni = com[com.municipio.isna()]
    pais["visibles"] += len(sin_muni)
    pais["visibles_conf50"] += (sin_muni.confianza >= .5).sum()
    pais["modelo_visibles"] = np.nan
    for k, n in enumerate(("negocios_bajo", "negocios_central", "negocios_alto")):
        pais[n] += rural(r, k)
    filas["TOTAL PAIS"] = pais
    tabla = pd.DataFrame(filas).T
    tabla["cobertura_pct"] = 100 * tabla.visibles / tabla.negocios_central
    tabla.round(1).to_csv(SALIDA / "estimacion_ciudades.csv", index_label="lugar")

    # Sensibilidad: que supuesto mueve mas el total del pais
    sens = []
    original = dict(SUP)
    for s, (b, c, a) in original.items():
        vals = []
        for v in (b, a):
            SUP[s] = (c, v, c)
            base = {k: (x[1], x[1], x[1]) for k, x in original.items() if k != s}
            SUP.update(base)
            vals.append(ancla(r, 1).sum() + rural(r, 1))
            SUP.update(original)
        sens.append((s, b, c, a, *vals))

    print("\nVersion Overture (DATO):", version)
    print(f"Lugares en Bolivia (DATO): {len(bo):,}; comercios: {len(com):,}; sin municipio: {len(sin_muni):,}")
    print(f"Censo en manzanos (DATO): {r.personas.sum():,.0f} personas, {r.pob_ficha.sum():,.0f} con ficha, "
          f"{r.comercio.sum():,.0f} ocupados en venta y reparacion de vehiculos")
    print(f"Dominios nuevos (CALCULO): {len(d):,} ({d.dominio.str.endswith('.bo').sum()} .bo)")
    print("\nVALIDACION del modelo de visibles (CALCULO; se deja fuera un departamento cada vez)")
    print(met.round(3).to_string(index=False))
    print(f"Elegido: {mejor}. observado/predicho, 80% de {n_q} municipios con 50+: {q[0]:.2f} a {q[1]:.2f}")
    print("\nESTIMACION (personas y visibles = DATO; modelo = CALCULO; negocios = CALCULO con SUPUESTOS)")
    print(tabla.round(1).to_string())
    print("\nSENSIBILIDAD del total pais (cambiando un supuesto a la vez)")
    print(pd.DataFrame(sens, columns=["supuesto", "bajo", "central", "alto", "total_con_bajo", "total_con_alto"])
          .round(2).to_string(index=False))


def prueba():
    assert dominio("https://www.Tienda.com.bo/x") == "tienda.com.bo"
    assert dominio("mitienda.com") == "mitienda.com"
    for u in ("https://facebook.com/a", "https://linktr.ee/a", "https://wa.me/591", "http://x.wixsite.com/y",
              "https://tienda.com.ar", "https://www.samsung.com/bo", "https://impuestos.gob.bo", ""):
        assert dominio(u) is None, u
    assert dominio("https://abc.netlify.app") is None and dominio("https://x.kyte.site") is None
    assert redes(["https://www.facebook.com/123", "https://www.tiktok.com/@Tienda?x=1", "https://wa.me/591", None]) \
        == ["facebook/123", "tiktok/tienda"]
    assert limpiar("Ferreteria Sol 7012 3456 a@b.com") == "Ferreteria Sol"
    r = pd.DataFrame({"comercio": [100.0], "personas": [1000.0], "pob_ficha": [800.0]})
    assert ancla(r, 0).iloc[0] < ancla(r, 1).iloc[0] < ancla(r, 2).iloc[0]
    assert abs(ancla(r, 1).iloc[0] - (100 + 0.125 * 200 * .75) * .85 / 1.7) < 1e-9
    assert rural(r, 0) < rural(r, 1) < rural(r, 2)
    print("Prueba OK")


if __name__ == "__main__":
    prueba() if "--prueba" in sys.argv else main()
