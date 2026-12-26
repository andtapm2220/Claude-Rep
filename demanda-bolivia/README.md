# Buscador de productos y empresas: técnicas y viabilidad

Revisado el 26-12-2026. Estrellas y fechas: API de GitHub ese día.
Etiquetas: **[Leído]** de la fuente, **[Cálculo]** propio, **[Supuesto]** o **[Sin verificar]**.

## ¿Se puede scrapear todo internet?

No. No hay una lista completa de páginas, mucho está tras un login y el resto cambia a diario. Ni los buscadores lo tienen entero.
Lo que sí se puede es cubrir casi todo lo útil para una pregunta, con tres capas:

1. **Lo ya descargado por otros:** Common Crawl, Wayback Machine y repos con histórico.
2. **Lo estructurado:** las API internas de las tiendas, que devuelven JSON.
3. **Lo que falta:** un scraper propio, sitio por sitio.

## Técnicas, de la más barata a la más cara

Regla: usar la primera que funcione.

| # | Técnica | Cuándo sirve | Herramientas en GitHub |
|---|---|---|---|
| 1 | Reusar datos ya bajados | Siempre, antes de programar | `commoncrawl/cc-pyspark`, `lc/gau`, `xnl-h4ck3r/waymore`, `bitdruid/python-wayback-machine-downloader` |
| 2 | API oficial | Comercio exterior, productos con código de barras | `uncomtrade/comtradeapicall`, `openfoodfacts/openfoodfacts-python` |
| 3 | API de la plataforma de la tienda | Una receta sirve para miles de tiendas de cualquier país | Shopify: `/products.json`. VTEX: `/api/catalog_system/pub/products/search` |
| 4 | API interna del sitio | La web o la app carga datos por JSON | `mitmproxy/mitmproxy`, `alufers/mitmproxy2swagger` |
| 5 | Datos incrustados en el HTML | La página trae JSON-LD o microdatos para Google | `scrapinghub/extruct` |
| 6 | Sitemap y HTML | No hay JSON | `scrapy/scrapy`, `apify/crawlee-python`, `adbar/trafilatura` (texto y noticias) |
| 7 | Navegador automático | El contenido solo aparece con JavaScript | Playwright, `unclecode/crawl4ai` |
| 8 | Extracción con IA | Sitios muy distintos entre sí, pocas páginas | `ScrapeGraphAI/Scrapegraph-ai`, `firecrawl/firecrawl` |
| 9 | PDF | Boletines oficiales | `pdfplumber` (así lo hace `juanp-oroza/oap-precios`) |
| 10 | Vigilar cambios | Saber cuándo algo cambia | `dgtlmoon/changedetection.io` |

Todo lo anterior solo junta datos. Para el buscador falta unir el mismo producto entre tiendas: `moj-analytical-services/splink`.

Lista más completa: `lorien/awesome-web-scraping`. Ejemplo de otro país: `badlogic/heissepreise` (Austria), un archivo por supermercado, casi todos por API interna.

**Descartado:** resolver captchas, navegadores "indetectables" y rotación de proxies. Hay mucho en GitHub, pero sirve para saltarse verificaciones que el sitio puso a propósito.

## El stock: la señal más cercana a ventas

- Las tiendas VTEX pueden devolver `AvailableQuantity`, unidades disponibles. Lo usan scrapers de varios países. [Leído en código]
- En Bolivia, Multicenter e IC Norte usan VTEX. Multicenter, Yuth y Roho solo muestran escalones, no unidades (ver abajo).
- En las demás tiendas solo queda la presencia: si el producto desaparece del catálogo, es posible quiebre de stock.

## Histórico que ya existe para Bolivia

| Fuente | Contenido [Leído] | Licencia |
|---|---|---|
| `mauforonda/precios` | Precio diario. Hipermaxi en 3 ciudades desde 28-07-2024; Farmacorp, Fidalga y Multicenter desde junio de 2025 | Datos CC BY 4.0, código MIT |
| `mauforonda/transitabilidad-bolivia` | Bloqueos y cortes de ruta desde agosto de 2020 | Datos CC BY 4.0, código MIT |
| `intikpo/precios-bolivia` | Hipermaxi por sucursal y Farmacorp, 2026 | Sin licencia: pedir permiso |
| `juanp-oroza/oap-precios` | Precio mayorista de 51 productos agropecuarios en 10 ciudades, 2026 | Datos CC BY 4.0, código MIT |
| `thomasriveros/robust-cpi-bolivia` | Inflación estimada con precios web, comparada con el INE | Sin licencia: pedir permiso |

`mauforonda/precios` suma unas 47 millones de filas y 84 mil productos por tienda [Cálculo], sin contar Ketal. No trae ventas ni stock.

## Fuentes oficiales probadas el 25-12-2026

| Fuente | Resultado [Leído] |
|---|---|
| INE, base de importaciones | Un archivo por año, de 1992 a octubre de 2026, sin registro. [Página](https://www.ine.gob.bo/index.php/estadisticas-economicas/comercio-exterior/importaciones-bases-de-datos/) |
| UN Comtrade | Funciona gratis y sin registro, anual y mensual. Limita consultas seguidas: hay que hacer pausas |
| Hipermaxi directo | Redirige a `www.hipermaxi.com`, sin permiso de red. No urge: mauforonda ya lo baja a diario |

**Primera brecha espejo: celulares (HS 851713), 2024**
- Siete países declaran haber exportado a Bolivia 13,84 millones de dólares. [Leído, suma propia]
- Bolivia declara haber importado 11,05 millones FOB. [Leído]
- Los socios declaran 25% más. [Cálculo] No es una medida de contrabando: influyen la reexportación (Hong Kong está entre los siete), el tránsito, las fechas y la clasificación.
- No comparo unidades: las de Bolivia son estimadas por Comtrade.

## Cómo se usa

```
pip install -r requirements.txt
python scraper.py                              # todas las tiendas de tiendas.csv
python scraper.py https://cualquier-tienda     # una tienda de cualquier país
python scraper.py clasificar lista.txt BO BOB  # revisa cientos de sitios de una vez
python descubrir.py buscar bo 12               # encuentra las tiendas de un país (bo, py, cl, pe...)
python descubrir.py lista dominios_overture.csv # tiendas .com de una lista de comercios
python descubrir.py historia bo 12             # sus precios de meses pasados
python ine.py bajar                            # todo lo que el INE enlaza en su web
python ine.py buscar cemento                   # cuadros del INE que hablan de algo
python universo.py                             # comercios por municipio, con rango
python redes.py mapa                           # negocios en Facebook, Instagram y TikTok
python registros.py                            # equipos homologados (ATT) y medicamentos (AGEMED)
python empresas.py                             # SEPREC, marcas (SENAPI), ASFI, dólar e inflación
python senales.py                              # empleo, ZOFRI y puertos
python importaciones.py bajar                  # INE y Aduana de Chile
python importaciones.py ficha 851713           # todo sobre un producto importado
python importaciones.py radar                  # lo que más sube
python importaciones.py brecha 2025            # países contra Bolivia
python prueba_scraper.py                       # prueba con tiendas ficticias
```

Los datos quedan en `datos/`, que no se sube al repo.

## Tiendas: corridas reales, 25 y 26-12-2026

| Tienda | Plataforma | Productos | Nota |
|---|---|---|---|
| Farmacorp | Shopify | 16.770 | 87 segundos |
| Amarket | Shopify | 11.650 | Supermercado |
| Multicenter | VTEX | 10.642 | Con stock por escalones |
| Yuth | VTEX | 8.816 | Con stock por escalones |
| Roho | VTEX | 5.825 | Con stock por escalones |
| Morales | Shopify | 4.352 | |
| Comercial López | WooCommerce | 1.099 | |
| Tecnogamer | WooCommerce | 979 | |
| Fidalga | Shopify | 879 | |
| Compraderas | WooCommerce | 616 | En dólares, según la tienda |
| Fulltec | WooCommerce | 564 | |
| Crazystore | WooCommerce | 393 | En dólares, según la tienda. Muestra unidades cuando quedan 1 o 2 |
| Compunegocios | WooCommerce | 311 | |
| Boliviamart | WooCommerce | 69 | |
| Tramontina | Odoo, sin API | 442 | Corrida de hasta 500 fichas |
| La Selva, Jobbi, Best | Sin API | 49, 8 y 7 | Prueba corta, de 1 a 2 minutos. Catálogo incompleto |
| Plaza Vea (Perú) | VTEX | No bajado | Solo se probó que la reconoce |
| Dismac | Magento | 0 | Rechaza programas automáticos (405). No se insiste |
| Venbo | WooCommerce | 0 | El sitio no respondió (502) |
| IC Norte | VTEX | 0 | Falla su certificado; mauforonda tampoco lo lee desde el 24-09-2026 |
| Hipermaxi | Propia | 0 | Pide verificación antibots. No se insiste; `mauforonda/precios` ya la publica |
| Ketal, Metropoli, Quick, Mercantil León | Sin identificar | 0 | No respondieron o dieron error |

**Total:** 63.471 productos en 18 tiendas. [Cálculo]

**Tiendas sin API:** se lee una página por producto, con pausa de 1 segundo, hasta 500 fichas o 10 minutos por tienda. Es lento y puede quedar incompleto; la bitácora lo marca con `completo=False`.

**Stock de Multicenter, Yuth y Roho:** solo aparecen los valores 0, 1, 10, 100 y 99999. No son unidades exactas. Sirve para ver cuándo un producto baja de escalón, no para contar ventas.

## Importaciones

| Fuente | Detalle | Hasta | Estado |
|---|---|---|---|
| INE Bolivia | Mes, producto a 10 dígitos, origen, aduana, vía, peso y valor | Octubre de 2026 | Conectada |
| Aduana de Chile | Salidas con destino Bolivia, producto a 8 dígitos | Noviembre de 2026 | Conectada |
| Comtrade | Lo que declara cada país, 6 dígitos | Chile y EE. UU. octubre de 2026, Brasil septiembre, Argentina junio, Perú abril de 2025, China diciembre de 2024 | Conectada en anual |
| SUNAT, Perú | Tiene una página de bases de regímenes definitivos | Sin revisar | Solo HTTP; no se puede abrir desde la nube |
| Comex Stat, Brasil | Base mensual | Sin revisar | Su certificado llega incompleto; se usa Comtrade |

Ninguna fuente gratuita encontrada dice **qué empresa** importó. Eso limita la ficha de empresa.

**Control:** el valor CIF de celulares de 2025 es idéntico en el INE y en Comtrade (4.788.707 dólares).

**Celulares (851713), valores FOB**

| Año | Países declaran enviar | Bolivia declara | Diferencia [Cálculo] |
|---|---|---|---|
| 2024 | 13,84 millones | 11,05 millones | +25% |
| 2025 | 11,79 millones | 4,73 millones | +149% |

En 2025 el mayor declarante fue Hong Kong, que reexporta: parte puede estar contada dos veces con China. No es una medida de contrabando.

**Países, 2025, millones de dólares FOB**

| País | Declara enviar a Bolivia | Bolivia declara como origen |
|---|---|---|
| China | 1.111 | 2.174 |
| Brasil | 1.312 | 1.341 |
| Chile | 1.026 | 721 |
| Perú | 643 | 712 |
| Argentina | 391 | 768 |
| EE. UU. | 348 | 461 |

China declara la mitad de lo que Bolivia recibe como chino. Una explicación posible es que parte se registre con destino a Chile o Perú. [Supuesto] Por eso no se puede seguir a China solo con lo que declara China.

**Salidas de Chile a Bolivia, enero a noviembre, millones de dólares FOB, sin tránsito:** 431,0 en 2024, 320,4 en 2025 y 516,6 en 2026.

## Universo de comercios

`universo.py` une los lugares de Overture Maps (diciembre de 2026) con el Censo 2024 por manzano.

| Medida | Cifra | Tipo |
|---|---|---|
| Comercios visibles en Overture | 18.650 | [Leído] |
| Ocupados en comercio y reparación de vehículos, Censo 2024 | 894.829 | [Leído] |
| Empresas de comercio registradas, SEPREC, noviembre de 2025 | 137.267 de 398.131 | [Leído] |
| Negocios de comercio en el país | 510 mil, entre 291 mil y 769 mil | [Cálculo con supuestos] |

- El supuesto que más pesa es cuánta gente trabaja en cada negocio: 1,7 en el centro, de 2,5 a 1,3 en los extremos. Solo ese mueve el total de 347 a 668 mil.
- El rango junta todos los supuestos bajos o todos los altos. No es un margen de error estadístico.
- Para calibrarlo hace falta contar negocios en la calle: unos 60 manzanos de piloto.
- `dominios_overture.csv` trae 1.681 sitios web de comercios que no estaban en la lista. [Sin verificar]

## Redes sociales

| Red | Qué hay | Cómo |
|---|---|---|
| Facebook | 18.045 páginas de comercios, por ciudad y rubro [Leído de Overture] | `redes.py mapa` |
| TikTok e Instagram | 259 y 245 cuentas de comercios. Faltan muchas: Overture casi no las recoge | `redes.py mapa` |
| Meta | Cuántas cuentas muestran interés por un producto, por departamento | `publicos_meta.csv`, `redes.py interes` |
| Instagram | Seguidores, publicaciones y precio que publica cada competidor | `redes.py instagram`, con la conexión oficial. Falta tu token; no se probó con cuentas reales |

**Interés en Meta, 26-12-2026, de 18 a 65 años.** Rangos leídos de Meta; porcentaje sobre todas las cuentas del lugar [Cálculo]

| Lugar | Smartphones | Auriculares |
|---|---|---|
| Bolivia | 2,7 a 3,2 millones (34%) | 334 a 393 mil (4,2%) |
| Santa Cruz | 0,96 a 1,1 millones (34%) | 151 a 178 mil (5,4%) |
| La Paz | 0,91 a 1,1 millones (33%) | 90 a 106 mil (3,2%) |
| Cochabamba | 0,62 a 0,73 millones (33%) | 74 a 87 mil (3,9%) |

Son cuentas, no personas ni ventas: una persona puede tener varias.

No se extraen Marketplace, grupos, perfiles ni videos de TikTok: sus reglas lo prohíben y hay datos personales.

## Registros, empresas y señales

| Fuente | Qué trae [Leído] | Estado |
|---|---|---|
| ATT | 8.798 equipos homologados: marca, modelo, vencimiento | Conectada. El solicitante solo está en PDF escaneados |
| SENAPI | 1.739 solicitudes de marca de octubre y noviembre de 2026; 188 empresas bolivianas | Conectada, dos gacetas |
| ASFI | Balances y resultados de 60 emisores, marzo y junio de 2026 | Conectada |
| SEPREC | Empresas por departamento, rubro y tipo, hasta noviembre de 2025 | Conectada |
| Dólar e inflación | Dólar paralelo y oficial diarios; inflación a noviembre de 2026 | Copia de mauforonda |
| Trabajito | 401 de 789 anuncios de empleo | Conectada, parcial |
| Puertos (ASP-B) | Toneladas por puerto, de 2023 a junio de 2026. Sin Iquique | Conectada |
| SICOES | Procesos sin ganador ni monto; contratos resueltos con proveedor y monto | Conectada. Quién gana cada proceso pide captcha: no se pasa |
| AGEMED | 3.912 registros sanitarios de 2026, 1.905 precios máximos (lista de 2022), 303 empresas certificadas | Conectada |
| ZOFRI | 39 boletines de ventas, de 2007 a septiembre de 2026 | Conectada, en PDF |
| Gaceta de Comercio | | Una dirección pidió verificación de Cloudflare. Sin datos |
| Trabajópolis | | No: sus términos lo prohíben sin permiso escrito |
| Google Trends | | Sin conectar. Por ahora a mano, con descarga CSV |
| SENASAG, Bolsa | | Bloquean o cortan la conexión |

## INE

`ine.py` lee los enlaces de descarga de las páginas del INE y del Censo, baja cada archivo una vez y convierte los Excel en una tabla donde se puede buscar.

**Corrida del 26-12-2026:** 2.207 de 2.260 archivos, 13,4 GB. Hay 1.560 libros de Excel convertidos y buscables. De los 53 que fallaron, 30 ya no existen (404).

## ZOFRI: lo que Iquique le vende a Bolivia

De enero a septiembre de 2026, ZOFRI vendió 4.008 millones de dólares CIF; el 32% al extranjero y, de eso, el 47% a Bolivia. [Leído]
Son unos **603 millones de dólares** a Bolivia, contra unos 460 en igual período de 2025. [Cálculo con porcentajes redondeados: entre 587 y 619]
Sus principales rubros de exportación son electrónica, ropa y automotriz. [Leído, para todos los destinos]

La Aduana de Chile registra 516,6 millones de salidas a Bolivia de enero a noviembre. Falta averiguar si esa cifra incluye a ZOFRI: si no la incluye, hay un flujo grande que hoy no sumamos.

## Cómo llegar a 400 sitios

`descubrir.py` busca en Common Crawl, una copia pública y mensual de la web. No visita las tiendas: baja solo el tramo del país en el índice (unos 35 MB por mes) y lee tres fichas archivadas por sitio.

| Resultado | Bolivia, 12 meses | Paraguay, 1 mes |
|---|---|---|
| Sitios con direcciones de producto | 636 | 870 |
| Parecen tiendas | 333 | 567 |
| Con precio legible | 196 | 385 |
| Vistas desde agosto de 2026 | 273 | |

La lista está en `tiendas_bo.csv`. Es automática y trae algunos falsos positivos, como un posgrado que vende por WooCommerce. [Sin depurar]

**Tiendas con `.com`:** `descubrir.py lista dominios_overture.csv` revisó 1.680 sitios de comercios, siempre en las copias. De 537 con páginas archivadas, 148 parecen tienda y 120 dan señal de ser bolivianas (81 con precio). Están en `tiendas_com.csv`.

**Total: 453 posibles tiendas**, 277 con precio legible. [Cálculo, sin depurar] "Boliviana" quiere decir precio en bolivianos, teléfono +591 o ciudad de Bolivia en la página. Se escapan algunas, como Farmacorp.

**Qué no ve:** las que solo venden por redes y las que no están en Overture ni usan `.bo`.

**Historia de precios:** de las mismas copias salen 4.532 precios de 1.803 productos en 196 tiendas, de enero a diciembre de 2026.
De los 907 productos con precio antes de junio y desde octubre, 137 subieron, 118 bajaron y 652 no cambiaron. [Cálculo] Que no cambien también puede significar que la tienda no actualiza su web.

**Cuidados con el precio archivado**

- La moneda es la que declara la página, y a veces está mal: hay tiendas que venden en bolivianos y dicen USD.
- `micoca-cola.bo` parece publicar centavos: una botella de 2 litros figura en 1300. [Supuesto]

**Para correr las 333 a diario** hace falta GitHub Actions o una computadora propia: desde esta nube cada sitio exige un permiso de red.

## Prueba de concepto

`prueba_concepto.py` usa solo los dos repos de mauforonda.

**Ficha de PIL, Hipermaxi La Paz [Cálculo]**
- Cartera de unos 140 productos.
- Precios 49% más altos que en julio de 2024. El último salto fue en octubre de 2026.
- En oferta el 17% de noviembre y el 16% de diciembre de 2026, contra 0% en octubre.

**Quiebre de junio de 2026 en La Paz [Cálculo]**

| Semana | Puntos bloqueados | Lácteos listados | Carnes listadas |
|---|---|---|---|
| 27 de abril | 6 | 538 | 85 |
| 18 de mayo | 27 | 457 | 71 |
| 8 de junio | 32 | 229 | 1 |
| 20 de julio | 0 | 480 | 65 |

Los bloqueos subieron la semana del 4 de mayo y los lácteos cayeron fuerte desde la del 18: unas dos semanas de aviso. PIL pasó de 145 a 77 productos, pero también cayeron sus competidores: fue abastecimiento, no demanda.

**Límites**
- Es un solo episodio. Sin él, la correlación semanal entre bloqueos y lácteos es casi cero.
- Una sola sucursal, Achumani. No representa a La Paz.
- La zona de bloqueos es una caja geográfica aproximada. [Supuesto]

## Qué podría mostrar el buscador

| Dato | Producto | Empresa | Estado |
|---|---|---|---|
| Precio, histórico y ofertas | Sí | Sí | Listo |
| Lanzamientos y retiros | Sí | Sí | Listo |
| Quiebres de stock | Sí | Sí | Listo, como señal indirecta |
| Comparación con competidores | Sí | Sí | Falta limpiar marcas |
| Importaciones | Por código arancelario | No: las fuentes no nombran al importador | Listo |
| Unidades vendidas | No por ahora | No por ahora | Las tiendas VTEX solo dan escalones de stock |
| Ventas y ganancias de la empresa | No | No | No salen del scraping |

## Pendiente

- Decidir dónde corre a diario. Sin eso no se acumula histórico.
- Depurar `tiendas_bo.csv` y `tiendas_com.csv`.
- Abrir las bases de SUNAT desde una computadora.
- Asignar marca a los 33 mil productos de Hipermaxi, que no la publica.
- Celulares y audífonos: Multicenter tiene 151 y Hipermaxi 30 por nombre, incluidos accesorios. Ya se sumaron Tecnogamer, Crazystore, Compraderas y Fulltec.
- Recibir de Fernando los datos que faltan para definir el HTML.
