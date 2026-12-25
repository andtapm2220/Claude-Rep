"""Prueba de concepto: ficha de una marca + cruce de abastecimiento con bloqueos.

Datos (CC BY 4.0, Mauricio Foronda), clonar antes:
  git clone --depth 1 https://github.com/mauforonda/precios
  git clone --depth 1 https://github.com/mauforonda/transitabilidad-bolivia
Uso: pip install duckdb pandas
     python prueba_concepto.py RUTA_PRECIOS RUTA_TRANSITABILIDAD [MARCA]
"""
import re
import sys

import duckdb

if len(sys.argv) < 3:
    sys.exit(__doc__)
precios, vias = sys.argv[1], sys.argv[2]
marca = sys.argv[3] if len(sys.argv) > 3 else "Pil"
c = duckdb.connect()

# Dato leído: catálogo y precios diarios de Hipermaxi La Paz (sucursal Achumani).
c.execute(f"""create table h as
  select fecha::date dia, id_producto::varchar id, precio::double precio, oferta, producto, categoria
  from read_csv('{precios}/data/hipermaxi/la_paz/20*.csv')
  join (select id_producto, producto, categoria
        from read_csv('{precios}/data/hipermaxi/productos.csv')) using (id_producto)""")

# Cálculo: la marca se busca como palabra en el nombre (Hipermaxi no publica marca).
patron = f"(^|[^A-Za-z]){re.escape(marca)}([^A-Za-z]|$)"
c.execute("create table m as select * from h where regexp_matches(producto, $1, 'i')", [patron])
if not c.sql("select count(*) from m").fetchall()[0][0]:
    sys.exit(f"Sin productos para '{marca}'")

# Índice encadenado: media geométrica de variaciones de productos presentes en dos meses seguidos.
print(f"== {marca} en Hipermaxi La Paz")
print(c.sql("""
with x as (select id, date_trunc('month', dia) mes, median(precio) p from m group by all),
v as (select mes, ln(p / lag(p) over w) d, date_diff('month', lag(mes) over w, mes) salto
      from x window w as (partition by id order by mes)),
i as (select mes, round(100 * exp(sum(avg(d)) over (order by mes)), 1) indice
      from v where salto = 1 group by mes),
n as (select date_trunc('month', dia) mes, count(distinct id) productos,
             round(100 * avg(oferta), 1) pct_oferta from m group by all)
select strftime(mes, '%Y-%m') mes, productos, pct_oferta, indice
from n left join i using (mes) order by mes""").df().to_string(index=False))

# Puntos con "no transitable por conflictos sociales" activos cada día.
# Supuesto: caja geográfica aproximada para La Paz y sus accesos por Oruro.
c.execute(f"""create table b as
  select distinct latitud::double lat, longitud::double lon, fecha_reporte::date ini,
         coalesce(fecha_fin::date, current_date) fin
  from read_csv('{vias}/data.csv', all_varchar=true) where estado like '%conflictos sociales%'""")
c.execute("""create table s as
  select date_trunc('week', dia) semana, avg(puntos) bloqueos, avg(lacteos) lacteos, avg(carnes) carnes
  from (select dia, count(distinct id) filter (where categoria like 'L%cteos%') lacteos,
               count(distinct id) filter (where categoria = 'Carnes') carnes from h group by dia)
  join (select x::date dia, count(distinct (lat, lon)) filter (where lat is not null) puntos
        from range(timestamp '2025-08-01', timestamp '2026-12-26', interval 1 day) r(x)
        left join b on x::date between ini and fin
             and lat between -18.2 and -14 and lon between -69.7 and -66.7 group by 1) using (dia)
  group by 1""")
print("\n== Bloqueos y productos listados en La Paz, promedio diario por semana")
print(c.sql("""select strftime(semana, '%Y-%m-%d') semana, round(bloqueos, 1) bloqueos,
  round(lacteos) lacteos, round(carnes) carnes from s
  where semana between '2026-04-20' and '2026-07-20' order by 1""").df().to_string(index=False))
con, sin = c.sql("""select corr(bloqueos, lacteos),
  corr(bloqueos, lacteos) filter (where semana not between '2026-05-04' and '2026-07-06') from s""").fetchall()[0]
print(f"\nCorrelación bloqueos-lácteos: {con:.2f} con el episodio, {sin:.2f} sin él")

# Verificación mínima: el catálogo no se vació por una falla de descarga.
total = c.sql("""select min(n) / max(n) from (select count(distinct id) n from h
  where dia between '2026-05-01' and '2026-07-31' group by dia)""").fetchall()[0][0]
assert total > 0.7, "El catálogo completo cayó: posible falla del scraper, no quiebre de stock"
print(f"Control: el catálogo total nunca bajó del {total:.0%} de su máximo en mayo-julio de 2026")
