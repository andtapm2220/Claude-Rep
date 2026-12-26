"""Facebook, Instagram y TikTok por las vías permitidas: datos abiertos y la conexión oficial de Meta.

  python redes.py mapa                  negocios con página en cada red, por ciudad y rubro (de Overture Maps)
  python redes.py interes               público interesado por producto y departamento (publicos_meta.csv)
  python redes.py instagram CUENTA...   seguidores, publicaciones y precios que publican otras cuentas de empresa
  python redes.py prueba                prueba corta, sin internet

"instagram" usa la consulta oficial Business Discovery: pide una cuenta de empresa propia de Instagram.
Sus credenciales van en las variables INSTAGRAM_ID e INSTAGRAM_TOKEN, nunca en el código.
No se extraen Marketplace, grupos ni perfiles: sus reglas lo prohíben y hay datos personales.
"""
import datetime as dt
import os
import re
import sys
import time
from pathlib import Path

import pandas as pd
import requests

AQUI = Path(__file__).parent
SALIDA = AQUI / "datos" / "redes"
CAMPOS = "username,followers_count,media_count,media.limit(50){timestamp,like_count,comments_count,permalink,caption}"
PRECIO = re.compile(r"\bbs\.?\s*(\d{1,3}(?:[.,]\d{3})+|\d+)(?:[.,]\d{1,2})?\b|\b(\d{1,3}(?:[.,]\d{3})+|\d+)(?:[.,]\d{1,2})?\s*bs\b", re.I)


def precio(texto):
    """Primer precio en bolivianos que aparece en el texto, sin centavos; None si no hay."""
    m = PRECIO.search(texto or "")
    return int(re.sub(r"\D", "", m[1] or m[2])) if m else None


def mapa():
    d = pd.read_parquet(AQUI / "datos" / "universo" / "comercios.parquet")
    d["redes"] = d["redes"].map(list)
    f = d.explode("redes").dropna(subset=["redes"])
    f[["red", "cuenta"]] = f["redes"].str.split("/", n=1, expand=True)
    f = f.drop(columns=["redes", "lon", "lat"]).drop_duplicates(["red", "cuenta"])
    SALIDA.mkdir(parents=True, exist_ok=True)
    f.to_parquet(SALIDA / "negocios.parquet", index=False)
    print(f"{len(d)} comercios; cuentas distintas por red: {f['red'].value_counts().to_dict()}")
    for c in ("municipio", "rubro"):
        print(f.pivot_table(index=c, columns="red", values="cuenta", aggfunc="count", fill_value=0)
              .sort_values("facebook", ascending=False).head(10).to_string(), "\n")


def interes():
    d = pd.read_csv(AQUI / "publicos_meta.csv")
    d["centro"] = (d["personas_desde"] + d["personas_hasta"]) / 2
    d = d.merge(d[d["interes"] == "todos"][["fecha", "lugar", "edad", "centro"]], on=["fecha", "lugar", "edad"], suffixes=("", "_todos"))
    d["porcentaje"] = (d["centro"] / d["centro_todos"] * 100).round(1)
    print(d[d["interes"] != "todos"][["fecha", "lugar", "interes", "personas_desde", "personas_hasta", "porcentaje"]].to_string(index=False))
    print("Rangos: estimación de Meta (cuentas, no personas ni ventas). Porcentaje: cálculo propio sobre el centro del rango.")


def filas_instagram(b, hoy):
    base = dict(cuenta=b["username"], seguidores=b.get("followers_count"), publicaciones=b.get("media_count"), leido=hoy)
    return [dict(base, fecha=m["timestamp"][:10], me_gusta=m.get("like_count"), comentarios=m.get("comments_count"),
                 url=m["permalink"], precio_bs=precio(m.get("caption"))) for m in b.get("media", {}).get("data", [])]


def instagram(*cuentas):
    if not (os.environ.get("INSTAGRAM_ID") and os.environ.get("INSTAGRAM_TOKEN")):
        sys.exit("Faltan INSTAGRAM_ID e INSTAGRAM_TOKEN de tu cuenta de empresa")
    filas = []
    for c in cuentas:
        if not re.fullmatch(r"[\w.]{1,30}", c):
            print(f"{c}: nombre de cuenta no válido")
            continue
        r = requests.get(f"https://graph.facebook.com/{os.environ['INSTAGRAM_ID']}", timeout=60,
                         params=dict(fields=f"business_discovery.username({c}){{{CAMPOS}}}"),
                         headers={"Authorization": f"Bearer {os.environ['INSTAGRAM_TOKEN']}"})
        if r.ok:
            filas += filas_instagram(r.json()["business_discovery"], f"{dt.date.today()}")
        else:
            print(f"{c}: {r.status_code} {r.json().get('error', {}).get('message', '')}"[:200])
        time.sleep(1)
    if filas:
        SALIDA.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(filas).to_parquet(SALIDA / f"instagram_{dt.datetime.now():%Y%m%dT%H%M%S}.parquet", index=False)
    print(f"{len(filas)} publicaciones leídas")


def prueba():
    assert precio("Audífonos a Bs. 1.250,50 con envío") == 1250 and precio("solo 89 bs") == 89 and precio("Modelo 2026") is None
    f = filas_instagram(dict(username="x", followers_count=5, media_count=1, media=dict(data=[dict(
        timestamp="2026-12-01T10:00:00+0000", like_count=3, permalink="u", caption="Bs 100")])), "2026-12-26")
    assert f[0]["precio_bs"] == 100 and f[0]["fecha"] == "2026-12-01" and "caption" not in f[0]
    print("prueba: bien")


if __name__ == "__main__":
    ordenes = dict(mapa=mapa, interes=interes, instagram=instagram, prueba=prueba)
    orden, *resto = sys.argv[1:] or [""]
    if orden not in ordenes or (orden == "instagram") != bool(resto):
        sys.exit(__doc__)
    ordenes[orden](*resto)
