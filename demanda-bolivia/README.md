# Buscador de productos y empresas: técnicas y viabilidad

Revisado el 25-12-2026. Estrellas y fechas: API de GitHub ese día.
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

**Descartado:** resolver captchas, navegadores "indetectables" y rotación de proxies. Hay mucho en GitHub, pero sirve para evadir bloqueos y el contexto del proyecto lo prohíbe.

## El stock: la señal más cercana a ventas

- Las tiendas VTEX pueden devolver `AvailableQuantity`, unidades disponibles. Lo usan scrapers de varios países. [Leído en código]
- En Bolivia, Multicenter e IC Norte usan VTEX. Multicenter solo muestra escalones, no unidades (ver abajo).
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
| Common Crawl | No respondió en dos intentos |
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
python importaciones.py bajar                  # INE y Aduana de Chile
python importaciones.py ficha 851713           # todo sobre un producto importado
python importaciones.py radar                  # lo que más sube
python importaciones.py brecha 2025            # países contra Bolivia
python prueba_scraper.py                       # prueba con tiendas ficticias
```

Los datos quedan en `datos/`, que no se sube al repo.

## Tiendas: primera corrida real, 25-12-2026

| Tienda | Plataforma | Productos | Nota |
|---|---|---|---|
| Farmacorp | Shopify | 16.770 | 87 segundos |
| Multicenter | VTEX | 10.642 | Con stock por escalones |
| Fidalga | Shopify | 879 | |
| Boliviamart | WooCommerce | 69 | |
| Plaza Vea (Perú) | VTEX | No bajado | Solo se probó que la reconoce |
| Dismac | Magento | 0 | Rechaza programas automáticos (405). No se insiste |
| Venbo | WooCommerce | 0 | El sitio no respondió (502) |
| IC Norte | VTEX | 0 | Falla su certificado; mauforonda tampoco lo lee desde el 24-09-2026 |

**Stock de Multicenter:** solo aparecen los valores 0, 1, 10, 100 y 99999. No son unidades exactas. Sirve para ver cuándo un producto baja de escalón, no para contar ventas.

## Importaciones

| Fuente | Detalle | Hasta | Estado |
|---|---|---|---|
| INE Bolivia | Mes, producto a 10 dígitos, origen, aduana, vía, peso y valor | Octubre de 2026 | Conectada |
| Aduana de Chile | Salidas con destino Bolivia, producto a 8 dígitos | Noviembre de 2026 | Conectada; 2025 viene en .rar y no se lee |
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

## Cómo llegar a 400 sitios

- No encontré una lista hecha. `mikeizbicki/ccTLD` tiene 468 direcciones de Bolivia, pero sobre todo de prensa y gobierno.
- Hay listados de sitios de compras más visitados en Bolivia en [Semrush](https://www.semrush.com/trending-websites/bo/retail) y [Ahrefs](https://ahrefs.com/websites/bolivia/shopping).
- [eju.tv](https://eju.tv/?p=4777365) cita 1.812 negocios de comercio electrónico en el país, según el Banco Mundial.
- Con la lista en un archivo, `clasificar` separa las que tienen API de las que necesitan trabajo aparte.
- Desde esta nube cada sitio exige un permiso de red. Para 400 hay que correrlo en GitHub Actions o en una computadora propia.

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
| Unidades vendidas | No por ahora | No por ahora | Multicenter solo da escalones de stock |
| Ventas y ganancias de la empresa | No | No | No salen del scraping |

## Pendiente

- Decidir dónde corre a diario. Sin eso no se acumula histórico.
- Leer los términos de uso de cada tienda; hasta ahora solo se respeta robots.txt.
- Armar la lista de 400 sitios.
- Abrir las bases de SUNAT desde una computadora.
- Asignar marca a los 33 mil productos de Hipermaxi, que no la publica.
- Celulares y audífonos: Multicenter tiene 151 y Hipermaxi 30 por nombre, incluidos accesorios. Hacen falta tiendas de tecnología.
- Recibir de Fernando los datos que faltan para definir el HTML.
