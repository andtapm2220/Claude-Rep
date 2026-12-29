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
python precios.py                              # historial de precios de cinco cadenas e índice propio
python catalogo.py                             # catálogo limpio y mismo producto unido entre tiendas
python transporte.py                           # transportadoras: salidas por ruta y oficinas de carga
node uyustus_google.js [eloysalmon]             # Google Maps en la Uyustus, Calatayud y Buenos Aires, o en la Eloy Salmón (antes: python uyustus.py mapa [eloysalmon])
python uyustus.py [eloysalmon]                 # une Google, Facebook, OpenStreetMap y directorios; estima cuántas tiendas faltan
python tiktok.py                               # seguidores, videos y vistas de las tiendas en TikTok; retoma si se corta. Después: python excel.py tiktok
python cruce.py muestra                       # 30 uniones de empresas al azar, para revisar a mano
python vehiculos.py prueba                     # motos y autos eléctricos: aduana, unidades, placas y censo
python marcas.py medir                         # marcas: cuántas se reconocen y qué tan bien calza el reparto
python fichas.py                               # una ficha por empresa, con todos los registros
python canales.py leer                         # portada de cada mayorista: qué canales muestra
python canales.py empleos                      # avisos de empleo de Trabajópolis; los de Trabajito, con senales.py empleo
python contrabando.py bajar                    # lo que los socios declaran venderle a Bolivia y aranceles; Comtrade tiene cupo diario
python contrabando.py vecinos                  # precios de tiendas de Argentina, Perú y Brasil
python contrabando.py                          # las cuentas; con "prueba", la prueba
python cadena.py bajar                         # precio por kilo de lo chino en Bolivia, Perú, Brasil y Argentina (Comtrade)
python cadena.py                               # de China a la tienda: las cuentas; con "prueba", la prueba
python ranking.py bajar                        # precio por unidad que cobró China (Comtrade)
python ranking.py                              # ranking de rubros con sus riesgos; con "prueba", la prueba
python busquedas.py bajar                      # Google Trends de rubros, tiendas y categorías (unos 25 min; si se corta, retoma)
python busquedas.py sugerir                    # lo que Google completa al escribir
python busquedas.py                            # qué se busca, al lado de lo que se importa; con "prueba", la prueba
python excel.py                                # los dieciocho libros de Excel, en libros/
python comite.py CARPETA                       # láminas para el comité de inversión; con "prueba", la prueba
sh rehacer.sh                                  # ventas, precios, catálogo, fichas, libros y buscador, en orden y sin red
python buscador.py                             # arma los datos de la página web/index.html
python -m http.server -d web                   # abre el buscador en http://localhost:8000
python prueba_scraper.py                       # prueba con tiendas ficticias
```

`requirements.txt` trae las versiones probadas y lo que hace falta aparte de pip. Los precios diarios y el IPC se leen de copias de `github.com/mauforonda/precios` y `github.com/mauforonda/indicadores_economicos`, en `../../mauforonda/`.

Los datos quedan en `datos/`, que no se sube al repo.

## Los libros de Excel (entrega principal)

Procedimiento completo, con la parte hecha en la PC: [PROCEDIMIENTO.md](PROCEDIMIENTO.md).

`python excel.py` arma dieciocho libros en `libros/` en unos dos minutos, con lo que haya en `datos/`. La página web queda como alternativa: al usuario le resultó difícil de navegar.

| Libro | Hojas |
|---|---|
| `1_Productos.xlsx` | Productos, Comparar precios, Más vendidos, Cambios, Tiendas |
| `2_Precios_mes_a_mes.xlsx` | Hipermaxi, Farmacorp, Multicenter, Fidalga (archivo de Mauricio Foronda) |
| `3_Importaciones.xlsx` | Por rubro, por producto y mes, por producto y país, por año desde 2004, embarques desde Perú y Paraguay, desde Chile |
| `4_Empresas.xlsx` | Empresas, Balances, Medicamentos, Registros sanitarios, Equipos homologados, Marcas nuevas, Quién contrata, Comercios por municipio |
| `5_Digicorp_y_competencia.xlsx` | Competidores, Productos y precios, Por marca, Por categoría, Importación de sus rubros, Mayoristas de tecnología, Mapa de empresas parecidas, Fichas de los grandes, Mayoristas parecidos afuera |
| `6_Marcas.xlsx` | Marcas, Marcas por rubro (con importación estimada), Marca en cada tienda, Por país |
| `7_Proveedores.xlsx` | Quién le vende a quién, Por empresa boliviana, Por proveedor, Se ofrecen a Bolivia, Proveedores peruanos, De dónde viene cada rubro, Fuentes probadas |
| `8_Transporte.xlsx` | Por ruta, Por empresa, Horarios, Oficinas de carga, Carretera por mes, Avión por mes, Terminales, Vehículos |
| `9_Uyustus.xlsx` | Tiendas, Por rubro y calle, Galerías, Cuántas faltan, Precios en TikTok, Tamaño de la feria |
| `10_Eloy_Salmon.xlsx` | Tiendas, Por rubro y calle, Galerías, Cuántas faltan, Precios en redes, Qué se sabe de la calle |
| `11_TikTok.xlsx` | Qué se mira, Videos, Precios, Marcas, Tiendas |
| `12_Cruce.xlsx` | Todo junto por producto, marca, empresa y departamento, y si las fuentes coinciden entre sí |
| `13_Motos_y_autos_electricos.xlsx` | Cuánto entra, Mes a mes, De dónde vienen, Por dónde entran, Motos por departamento y municipio, Motos que entran y con placa, Marcas, Precios, Videos, Qué se sabe |

**Los libros están conectados (desde el 27-12-2026):** `cruce.py` une cada empresa que aparece en tiendas, mapa, Uyustus, Eloy Salmón, registros, TikTok, tecnología y proveedores, y los libros 1, 4, 5, 7, 9, 10, 11, 12 y 13 toman de ahí "También aparece en", seguidores, marcas y proveedores (`cruce.OTRAS`). [Cálculo] El 2 dice dónde está hoy más barato ese producto, el 3 incluye motos y autos por tipo de motor, el 6 dice quién trae la marca y cuánto se la ve en TikTok, el 7 suma las marcas de motos y autos, y el 12 suma autos eléctricos y placas de motos por departamento. El 8 no tiene con qué cruzarse por empresa. El orden importa: 11, 6, 4 y al final 12. El 14 no depende de los otros.

El color del encabezado separa leído (azul), cálculo (verde) y supuesto (naranja). `python excel.py prueba` compara filas y totales con los datos y, si está LibreOffice, recalcula tres libros y revisa que cada fórmula dé lo que dice.

**Tamaño del mercado en línea:** ECDB estima 834 millones de dólares para 2025 ([ficha de Bolivia](https://ecdb.com/resources/sample-data/market/bo/all)). [Leído; es un modelo de ellos y no se pudo comprobar]

**Digicorp:** su catálogo (5.275 productos) se lee de la API pública de su página, sin precio ni stock porque piden cuenta de cliente. [Leído] Esos mismos códigos aparecen con precio en otras tiendas: `dahuabolivia.com` vende el 72% del catálogo y `securitysystemsbolivia.com` el 56%. En total 3.355 productos de Digicorp tienen precio en otra tienda. [Cálculo, `marcas.cruzar`: misma marca y mismo código; 16 de 16 pares revisados a mano estaban bien]

**Marcas (`marcas.py`):** usa la marca que declara la tienda y, si falta, la busca en el nombre (acierta 98% donde se puede comprobar). El país en `marcas_origen.csv` es el de la marca, puesto a mano. [Supuesto] La importación por marca reparte el valor del INE según el peso de la marca en las tiendas; ese peso calza con 75% del reparto de unidades mínimas en 17 tiendas, contra 55% de repartir por igual; en bolivianos, 70% contra 50%. [Supuesto medido]

**Proveedores (`proveedores.csv`):** vínculos entre un proveedor del exterior y una empresa boliviana, cada uno con la frase que lo prueba y su enlace. Salen de prospectos de la ASFI, fichas de embarques de Panjiva, una muestra de aduana de julio de 2018 (Seair: da la marca, no el vendedor) y noticias. `proveedores_fuentes.csv` dice qué se probó y qué respondió. No es la lista completa: ninguna fuente gratuita publica los embarques a Bolivia con el nombre del comprador.

**Empresas parecidas a Digicorp:** `competidores.csv` trae 263, con áreas, ciudades, marcas, lo que dice la fuente y su enlace. [Leído] El tipo (mayorista, importador, tienda, integrador) es criterio propio. [Cálculo] 122 salen solo de un buscador o directorio. [Sin verificar] `competidores_fichas.csv` tiene los datos de los grandes y `mayoristas_exterior.csv`, 14 empresas similares de otros países.

**Uyustus y Eloy Salmón (`uyustus.py`):** negocios de la Uyustus, la Calatayud, la Buenos Aires y la Eloy Salmón, de Google Maps, Overture (páginas de Facebook), OpenStreetMap y directorios. [Leído] Se unen por nombre y cercanía; el rubro sale del nombre y la categoría. [Cálculo] Cuántas faltan se estima por la repetición entre dos listas (Chapman), de dos formas: Google contra Facebook tiende a quedarse corta porque se parecen; Google y Facebook contra directorios tiende a pasarse porque algunos listan tiendas cerradas. [Supuesto] Ninguna es un tope ni un piso demostrado: si se pasó por alto 1 de cada 10 repetidas, lo estimado baja cerca de 10%. Donde el cálculo da menos que lo ya visto (la Eloy Salmón sobre la calle: 188 contra 209), el libro pone "No alcanza". Los puestos de feria sin ficha no entran. Se descartan las páginas de Facebook cuyo punto cae en la zona pero cuya dirección nombra otro barrio. Otra zona se agrega en `ZONAS`, con sus archivos `<zona>_leido.csv`, `<zona>_precios.csv`, `<zona>_contexto.csv` y `<zona>_rubros.txt`.

**Motos y autos eléctricos (`vehiculos.py`):** importación del INE en valor y kilos, vehículos con placa por municipio (RUAT/INE, hasta 2025) y hogares con moto del censo 2024. [Leído] Las unidades salen de dividir los kilos entre el peso por vehículo que declaran los países vendedores a la ONU. [Supuesto] Control: entre 2024 y junio de 2026 el cálculo da 4.600 a 5.100 eléctricos e híbridos enchufables, y OLACDE sube 4.220 en circulación. `vehiculos_marcas.csv`, `vehiculos_precios.csv` y `vehiculos_hechos.csv` traen cada dato con su frase y enlace; la columna `nota` avisa lo que falta comprobar. El país de la marca está puesto a mano. [Supuesto] La cifra de prensa de 15,4 millones de dólares en eléctricos para 2025 deja fuera la tracción en las cuatro ruedas (partida 87038010); con ella son 25,3.

**Canales de los mayoristas (`canales.py`, libro 14):** visita una vez la portada de cada empresa con página y anota si muestra local, WhatsApp, redes, carrito y código de anuncios. [Leído] Le suma a dónde mandan al cliente los mayoristas en sus videos de TikTok. [Cálculo] La comparación con las demás tiendas es solo entre tiendas en línea, y dice si la diferencia puede ser casualidad (Fisher, 19 comparaciones). El reparto de la venta por canal sale de `canales_supuestos.csv`, con mínimo, medio y máximo, y cada fuente de afuera está en `canales_fuentes.csv`. [Supuesto] En Bolivia nadie publica ese reparto. Se contrastó con pistas públicas, y ninguna mide ventas: `canales_evidencia.csv` (prensa y tesis, una fila por afirmación), `canales_portadas.csv` (portadas de TikTok miradas a ojo), `canales_comentarios.csv` (conteos de comentarios de YouTube, lectura única del 27-12-2026, pista débil), los videos que cada tienda deja fijos (`fijados()`) y los avisos de empleo (`python canales.py empleos`, después de `senales.py empleo`).

**Contrabando (`contrabando.py`, libro 15):** cinco pruebas propias y lo publicado, cada cosa con su confianza. [Leído] Comisos de las memorias de la Aduana, estimaciones ajenas, productos y normas en `contrabando_*.csv`; anexos de los DS 5516 y 5518 en `arancel_cero.csv`; ventas a Bolivia declaradas por los socios (Comtrade), aranceles 2022 (WITS), siete tiendas de países vecinos. [Cálculo] Importación con y sin arancel cero (2019 a 2026), socios contra Bolivia, hogares con moto o auto contra placas, kilos de diésel, precio aquí contra allá. [Supuesto] La hoja "Nuestra suma" (unos 1.600 millones de dólares al año, entre 600 y 2.400) mezcla años y cifras de gremios; no incluye ropa, calzado, llantas ni juguetes. Una brecha entre fuentes no es contrabando por sí sola. Pendiente: confirmar si se prorroga el arancel cero que vence el 31-12-2026.

**De China a la tienda (`cadena.py`, libro 16):** qué hacen en cada etapa, en qué se diferencia la vía irregular y en qué punto la ven los datos. [Leído] `cadena_etapas.csv` (estudios y prensa), `cadena_casos.csv` (casos de autoridades), `cadena_redes.csv`; valor y peso de lo chino en 400 códigos (Comtrade, 2019 y 2024). [Cálculo] Dólares por kilo que declara Bolivia contra Perú y contra lo que China dice que cobró, con químicos, acero y máquinas como control; relación con el arancel; meses de entrada; qué dicen los videos de TikTok. [Supuesto] El valor que faltaría declarar (entre 96 y 378 millones de dólares al año). Describe el mercado: no señala tiendas ni dice rutas.

**Ranking de productos (`ranking.py`, libro 17):** ordena los rubros importados por tamaño, interés (Google 15 puntos, TikTok 10), importación por tienda, impuestos y crecimiento, con seis avisos de riesgo al lado. [Leído] INE, tiendas, TikTok y `arancel_2026.csv` (Arancel de Importaciones 2026, MEFP: tasa de enero y de marzo, documento exigido y quién lo da). [Cálculo] Puntos de 0 a 100 por pieza; prueba con 11 años: crecer no anuncia crecer, bailar mucho sí anuncia moverse mucho. [Supuesto] Los pesos (se cambian en la hoja Pesos), la homologación de la ATT y cuáles entran mucho sin declarar. El margen no entra en el puntaje porque los códigos de aduana mezclan piezas y productos; para eso está la hoja Calculadora. Pendiente: actualizar si sale prórroga del arancel cero (vence el 31-12-2026).

**Búsquedas en Google (`busquedas.py`, libro 18):** qué busca la gente desde Bolivia en 67 rubros y 21 tiendas, con las palabras de `busquedas_terminos.csv`. [Leído] Google Trends (semanas desde 2022, departamentos, lo más buscado y lo que sube) y el autocompletado. [Cálculo] Google da un índice por pedido de cinco; se ponen todos en una escala encadenando comparaciones, con llantas = 100. Nueve rubros comparados directo dan lo mismo, con menos de 1% de diferencia. [Supuesto] Las palabras de cada rubro; la columna `mezcla` avisa dónde entra otra cosa (recetas, tareas, cómo usar lo que ya se tiene: una quinta parte o más de lo que se escribe), y en el ranking esos rubros pueden restar pero no sumar. No son cantidades: para eso hace falta el Planificador de palabras clave de Google Ads con cuenta propia. Google responde 429 de a ratos: el lector va a un pedido cada 3 segundos, espera y retoma.

**Presentación para el comité (`comite.py`, `graficos.py`):** dibuja las láminas directo de los datos (flujos, tortas, barras, mapas de calor). Los cuatro rubros propuestos salen de una regla: los primeros del ranking sin documento extra, sin gran capital y sin riesgo alto. Lo que va entre corchetes lo llena quien presenta.

**TikTok (`tiktok.py`):** lee sin cuenta las tiendas de `tiktok_cuentas.csv`, que salieron de los enlaces en sus páginas web y del buscador. De cada una, seguidores y los 9 a 13 videos que TikTok deja incrustar (los fijados y los recientes); de cada video, vistas, me gusta, comentarios, compartidos, guardados y el texto escrito encima, donde suele estar el precio. [Leído] El tipo de producto y la marca se buscan en el texto. [Cálculo] La publicidad pagada la dice TikTok en algunos videos. [Leído] En otros es sospecha: 20.000 vistas o más con menos de 10 reacciones por mil; lo normal en estas cuentas es de 17 a 55. [Supuesto; la regla sola encuentra la mitad de los que TikTok marca] El tipo de producto acertó cerca de 85% en 42 videos revisados; casi la mitad queda sin tipo. Cada corrida se agrega en `datos/tiktok/`: desde la segunda, el libro muestra cuánto creció cada video y cada cuenta. TikTok responde 429 de a ratos al pedir cuentas: el lector va a una cada 8 segundos, espera 25 si le frenan y se detiene si insiste. Se borran teléfonos, correos y personas etiquetadas. Vistas no son ventas.

**Transporte (`transporte.py`):** salidas por ruta y empresa (Tickets Bolivia y Trans Copacabana S.A.), oficinas de carga de las dos Trans Copacabana, índices del INE y pasajeros por terminal de la ATT (2021, lo último hallado). Ninguna empresa publica cuántas encomiendas lleva ni sus tarifas por kilo. El rastreo por número de guía no se recorre: es información de cada cliente. El índice "carga: llegadas" del INE no sigue a las importaciones por carretera (correlación −0,52 en 34 meses, sin combustibles), así que no se usa para estimarlas. [Cálculo] Sus pasajeros tampoco recogen la caída de 30% a 50% que la ATT reportó en septiembre de 2026.

**Desde una PC:** `leer_desde_mi_pc.bat` (Windows, doble clic) lee las 12 tiendas que cortan la conexión a la nube y deja `resultado.zip`. No incluye las que respondieron "no permitido". Corrido el 26-12-2026 desde una laptop: solo abrió `makita.bo` (673 productos, todos con precio 0: catálogo sin precios). Las otras 11 tampoco abrieron desde la laptop, así que salir de la nube no alcanza; falta ver si abren en un navegador.

**Dismac:** 0 productos. Su sitio responde 405 a todo y no se fuerza. No hay catálogo en PDF ni otra página que publique sus precios completos.

## Tiendas: lectura completa del 26-12-2026

Después se sumaron 14 tiendas de seguridad y tecnología, y se releyeron 12 que estaban cortadas en 500 fichas. El catálogo limpio quedó en 298.255 productos de 305 tiendas. [Leído] `scraper.py` tiene tres recetas nuevas: `odoo` (la tienda en línea de Odoo), `digicorp` y `listado` (páginas a medida). La tabla de abajo es de la primera lectura.

456 tiendas en `tiendas.csv` (21 anteriores y 437 halladas con `descubrir.py`, sin repetir). Primera lectura completa. [Leído]

| Plataforma | Tiendas | Con productos | Productos | Segundos por tienda (mediana) |
|---|---|---|---|---|
| Shopify | 41 | 40 | 79.476 | 5 |
| WooCommerce | 222 | 218 | 141.190 | 13 |
| VTEX | 6 | 6 | 31.669 | 55 |
| Sin API conocida | 138 | 52 | 11.740 | 127 |
| Magento (Dismac, 405) | 1 | 0 | 0 | |
| No abrieron | 48 | 0 | 0 | |
| **Total** | **456** | **316** | **264.075** | |

- Con al menos un precio mayor que cero: 258 tiendas y 221.937 productos. Las otras 58 son catálogos sin precio.
- Las más grandes: `finilager.bo` (rodamientos y filtros) 58.948, Farmacorp 16.750, `libreriayachaywasi.com` 14.074, Amarket 11.738, Multicenter 10.585.
- Varias tiendas declaran la moneda equivocada: precios que parecen bolivianos figuran como USD. [Sin depurar]

**Bajas:** un producto se da por retirado si faltó en una lectura completa o si su ficha responde que ya no existe (404 o 410). Si falla una página, una ficha o un sitemap, la lectura es incompleta y no anota bajas. Solo corre una lectura a la vez.

**Frecuencia:** se ajusta sola. Empieza en 24 horas; si hubo cambios de precio o stock, la espera baja a la mitad; si no, sube 1,5 veces. Entre 6 y 72 horas, y nunca menos de 24 en las que se leen página por página. Un número en `cada_horas` de `tiendas.csv` la deja fija. Si una tienda no dio nada tres veces seguidas, espera siete veces más. `python scraper.py` lee solo las que ya cumplieron su plazo.

**Ventas por ranking:** `python ventas.py ranking`. WooCommerce ordena "más vendidos" por ventas acumuladas y, en los empates, por id de mayor a menor. Cada subida de id marca un grupo que vendió menos, así que contar grupos desde el final da un piso de unidades vendidas por producto desde que abrió la tienda. Cuenta los pedidos registrados en el sistema de la tienda, incluso los que esperan pago. [Cálculo; regla verificada en el código de WooCommerce]
Lectura del 26-12-2026, con las reglas del 27: 104 de 218 tiendas, 8.643 productos vendidos y un piso de 71.960 unidades. [Cálculo] Quedan fuera las que no ordenan por ventas, las que se leyeron incompletas (entre ellas `libreriairbe.com`, que sola sumaba 109.844) y unas 20 cuyo orden no se distingue de uno al azar: si los ids bajan muchas veces seguidas, el desempate está funcionando y el orden es de ventas; si no, no se puede saber. Los productos más vendidos son los más subestimados, porque el piso cuenta escalones, no unidades. No multiplicar por el precio: `bgamer.pro` lo infla en lo agotado.

**De piso a unidades:** `python ventas.py estimar`. Busca la curva de ventas que daría el mismo piso y completa la punta del ranking. Sale en `datos/ventas_por_producto.parquet`. Primera corrida: 28 tiendas con estimado, 41.547 unidades contra un piso de 35.994; 104 con piso. No estima si hay menos de 30 productos vendidos, más de 0,15 escalones por producto, un alto de más de 3 veces el piso o un ranking incompleto: ahí queda solo el piso.

Validación contra `bgamer.pro`, que publica "En total N vendidos" (142 productos, 26-12-2026) [Leído contra cálculo]:

| Puesto | Error mediano del piso | Error mediano del central | Suma central / real |
|---|---|---|---|
| 1 a 20 | 41% | 15% | 1,16 |
| 21 a 80 | 8% | 5% | 1,02 |
| 81 en adelante | 0% | 0% | 1,00 |

La curva se eligió con tiendas simuladas, no con esta. Es una sola tienda real. Cuánto falla depende de cómo se repartan las ventas, y eso no se sabe. `python ventas.py simular` lo mide con 60 tiendas inventadas por forma: [Cálculo]

| Forma de las ventas | Sesgo del total | Error mediano | El `alto` cubre lo real |
|---|---|---|---|
| La que se ajusta (lognormal) | −1% | 3% | 64% |
| Lognormal con 1% de superventas | −9% | 9% | 32% |
| Pareto | −11% | 11% | 42% |
| Zipf | −28% | 28% | 0% |

El `alto` no es un intervalo de confianza.

**Ritmo mensual: descartado.** Dividir lo acumulado entre los meses desde la publicación dio 14 veces lo real. Se comprobó con `python ventas.py historial`, que lee el contador de `bgamer.pro` en copias públicas: 162 productos con dos lecturas separadas por 60 días o más, de agosto a diciembre de 2026: 41 unidades vendidas y 139 productos sin ninguna venta. El ritmo solo sale de comparar dos lecturas. El acumulado estimado sí se confirma: 5,5% por encima del último contador archivado. [Cálculo]

**Mismo producto en varias tiendas:** `python productos.py`. Une por marca y modelo: 311 productos con precio en 2 o más tiendas, 27 tiendas. En la mediana, la tienda más cara cobra 51% más que la más barata. También delata monedas equivocadas: `micronetbolivia.com` declara bolivianos con precios que son 0,11 de los demás. [Cálculo]

**Ventas por stock:** `python ventas.py`. 43 tiendas muestran unidades que parecen reales. Una baja entre dos lecturas se cuenta como venta; una subida, como reposición. Es un piso: también puede ser un traslado o un ajuste.

**Tiendas sin API:** se lee una página por producto, con pausa de 1 segundo, hasta 500 fichas o 10 minutos por tienda. Los catálogos más grandes se recorren por partes, un tramo distinto cada día. Es lento y puede quedar incompleto; la bitácora lo marca con `completo=False`.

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

## Tamaño del mercado y su error

`mercado.py`: consumo aparente = producción + importación - exportación. Supuestos al inicio del script. [Cálculo contra cantidades publicadas por el INE]

| Producto | Error mediano |
|---|---|
| Cemento (comprueba la producción: casi no se importa) | 1,1% sin importación; 2,9% con ella |
| Diésel / gasolina | 5% / 4% (gasolina quedó 9 a 14% corta desde 2021) |
| Vehículos / motos, calibrados con años previos | 13% / 16% (vehículos falló 59% en 2017) |
| Reparto por departamento | 20 a 23% en la mediana, pero se pasa mucho en Beni (+122% a +194%), Pando (+80% a +131%) y Potosí (+58% a +77%) |

Celulares y audífonos no se pueden validar: no hay ventas reales publicadas. Celulares inteligentes 2025: 97 mil unidades registradas (kilos / 0,336) contra 1,4 a 3,0 millones según usuarios y años que dura un equipo. [Supuesto]

## Quién importa qué

`importadores.py`. Ninguna fuente conectada nombra al importador boliviano; se deduce cruzando nombres.

| Fuente | Qué trae [Leído] |
|---|---|
| Perú, SUNAT, semanal | 30.589 líneas a Bolivia, 183 M USD, casi todo de septiembre a diciembre de 2026. Exportador, descripción, kilos y valor. Solo quedan publicadas unas 10 semanas |
| Paraguay, mensual | Noviembre de 2026: 4.684 líneas, 197 M USD. Marca, sin empresas |
| Aduana de Bolivia | 62 operadores certificados, 32 importadores. No dice qué importan |

El cruce vincula 0,33 M USD con 7 empresas. El reparto de medicamentos entre empresas (`estimar`) es un supuesto sin validar.

Piden captcha o no traen el dato: manifiestos de Matarani, Ilo, Callao y Chile.

## Universo de comercios

`universo.py` une los lugares de Overture Maps (diciembre de 2026) con el Censo 2024 por manzano.

| Medida | Cifra | Tipo |
|---|---|---|
| Comercios visibles en Overture | 18.650 | [Leído] |
| Ocupados en comercio y reparación de vehículos, Censo 2024 | 894.829 | [Leído] |
| Empresas de comercio registradas, SEPREC, noviembre de 2025 | 137.267 de 398.131 | [Leído] |
| Negocios de comercio en el país | 510 mil, entre 291 mil y 769 mil | [Cálculo con supuestos] |

- El censo cuenta a la gente donde vive, no donde tiene el negocio: El Alto sale con más negocios que La Paz.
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
| ATT | 8.798 equipos homologados: marca, modelo, vencimiento | Conectada. No se halló al solicitante: en una muestra de 18 PDF, ninguno lo nombra |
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

- La moneda es la que declara la página, y a veces está mal: hay tiendas que venden en bolivianos y dicen USD. En Shopify la lista de productos no la trae: hasta el 27-12-2026 se asumían bolivianos y seis tiendas en dólares salían 11 veces más baratas; ahora se le pregunta a la página.
- `micoca-cola.bo` publica centavos: Vital de 2 litros figura en 700 y en las demás tiendas cuesta 8. `catalogo.py` lo corrige. [Supuesto]

**Para correrlas seguido** hace falta un lugar fijo: esta nube se apaga sola. La red ya está abierta.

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

## El buscador

`web/index.html` busca un producto, una marca o una empresa. `sh rehacer.sh` lo arma junto con los libros, en orden y sin red, desde los datos ya bajados. Cada paso tiene `prueba`. Los datos salen en `web/datos/` (unos 65 MB), que no se suben al repo.

| Dato | Producto | Empresa | Tipo |
|---|---|---|---|
| Precio por tienda | Sí | Mediana y comparación con las demás | Leído; dólares pasados a Bs al paralelo |
| Unidades vendidas, mínimo | En 104 tiendas | Sí | Cálculo |
| Unidades vendidas, estimación | En 28 tiendas | Sí | Supuesto |
| Existencias | Donde la tienda las muestra | Sí | Leído |
| Importación | Del rubro, no del producto | No | Leído; el vínculo con el rubro es supuesto |
| Registros, marcas, balances, contratos | No | Sí | Leído |
| Historial de precios | Hipermaxi desde julio de 2024; Fidalga, Farmacorp y Multicenter desde junio de 2025 | No | Leído |

**Limpieza de `catalogo.py`:** quita 20 páginas de muestra o cursos, corrige la moneda de 19 tiendas, junta las sucursales de ardunel y las tallas de un mismo zapato, repara textos mal codificados y descarta códigos de barras con dígito verificador inválido.

**Unión del mismo producto:** en 100 grupos al azar revisados a ojo el 27-12-2026, 96 bien, 1 mal y 3 dudosos (`catalogo_muestra.csv`). [Revisión propia] No se une un pack con la unidad, una tinta o repuesto con su equipo, ni dos precios que difieren más de 3 veces, salvo que coincida el código de barras. Los sabores siguen pudiendo fallar. El parecido mínimo de nombres (0,80) es un supuesto: `catalogo.py medir` no alcanza a comprobarlo. Unas tres de cada cuatro uniones son entre Farmacorp y Amarket, que publican casi el mismo catálogo a casi el mismo precio.

**Precio verificado:** en 109 tiendas se abrió la página de un producto al azar y en 105 aparecía el precio guardado. [Leído, 26-12-2026] Es una prueba blanda: busca el número en la página, no su etiqueta.

En las uniones con Hipermaxi, 42 de 45 estaban bien.

**Control de ventas con datos reales:** `python ventas.py contador` lee el contador de `bgamer.pro` y lo compara con lo calculado. El 26-12-2026, en 675 productos: 11.747 unidades reales, 9.986 de mínimo (nunca superó al real) y 12.259 estimadas. En los 20 más vendidos la estimación falla 15% en la mediana, casi siempre hacia arriba; del puesto 101 al 300 el mínimo sumó exactamente lo real. Es una sola tienda.

**Historial e índice de precios:** `precios.py` usa el archivo diario de Mauricio Foronda (github.com/mauforonda/precios, doi 10.5281/zenodo.25583114, CC BY 4.0: hay que citarlo). De agosto de 2024 a noviembre de 2026 los alimentos y bebidas de Hipermaxi subieron 31,2% y el índice de alimentos del INE, 49,8%. [Cálculo contra leído] No son comparables uno a uno: el propio da el mismo peso a cada producto y casi todo es envasado; el INE pesa según el gasto, y las carnes, que subieron 63% en Hipermaxi hasta diciembre, pesan más.

**Diferencia de precio entre tiendas:** mediana de lo que cobra de más la tienda más cara, solo productos disponibles y en bolivianos. Teclados y mouse 82% (52 productos), audífonos 52% (16), leche 6% (55).

**Rubros:** 58, asignados por palabras del nombre. En una muestra de 45, 41 estaban bien. Tres de cada cuatro productos quedan sin rubro.

## Pendiente

- Unir marcas y empresas: hoy la empresa se une con su tienda solo por el dominio web.
- Decidir dónde corre a diario. Sin eso no se acumula histórico.
- Depurar `tiendas_bo.csv` y `tiendas_com.csv`.
- Asignar marca a los 33 mil productos de Hipermaxi, que no la publica.
- Celulares y audífonos: Multicenter tiene 151 y Hipermaxi 30 por nombre, incluidos accesorios. Ya se sumaron Tecnogamer, Crazystore, Compraderas y Fulltec.
