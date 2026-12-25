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
- En Bolivia, Multicenter e IC Norte usan VTEX. [Leído en código] Falta probar si dan el número real o un tope fijo. [Sin verificar]
- Si es real, la baja diaria aproxima las ventas, descontando reposiciones.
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
| INE, base de importaciones | Un archivo por año, de 1992 a octubre de 2026, sin registro. Falta abrirlos: están en `nube.ine.gob.bo`, sin permiso de red todavía. [Página](https://www.ine.gob.bo/index.php/estadisticas-economicas/comercio-exterior/importaciones-bases-de-datos/) |
| UN Comtrade | Funciona gratis y sin registro, anual y mensual. Limita consultas seguidas: hay que hacer pausas |
| Common Crawl | No respondió en dos intentos |
| Hipermaxi directo | Redirige a `www.hipermaxi.com`, sin permiso de red. No urge: mauforonda ya lo baja a diario |

**Primera brecha espejo: celulares (HS 851713), 2024**
- Siete países declaran haber exportado a Bolivia 13,84 millones de dólares. [Leído, suma propia]
- Bolivia declara haber importado 11,05 millones FOB. [Leído]
- Los socios declaran 25% más. [Cálculo] No es una medida de contrabando: influyen la reexportación (Hong Kong está entre los siete), el tránsito, las fechas y la clasificación.
- No comparo unidades: las de Bolivia son estimadas por Comtrade.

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
| Importaciones | Por código arancelario | Por confirmar en la base del INE | Fuentes probadas, falta conectarlas |
| Unidades vendidas | Estimadas | Estimadas | Depende de probar el stock |
| Ventas y ganancias de la empresa | No | No | No salen del scraping |

## Pendiente

- Abrir la base de importaciones del INE y ver su detalle.
- Probar `AvailableQuantity` en Multicenter e IC Norte, y leer sus términos de uso.
- Asignar marca a los 33 mil productos de Hipermaxi, que no la publica.
- Celulares y audífonos: Multicenter tiene 151 y Hipermaxi 30 por nombre, incluidos accesorios. Hacen falta tiendas de tecnología.
- Recibir de Fernando los datos que faltan para definir el HTML.
