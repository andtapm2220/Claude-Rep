# Procedimiento: cómo se hicieron los Excel de Bolivia

Anotado el 29-12-2026. Cinco etapas: bajar datos públicos, limpiarlos, unirlos, analizarlos con estadística y comprobar el resultado.

**De dónde sale cada parte**
- **[Nube]**: hecho en este proyecto; el detalle está en `README.md` y se rehace con `rehacer.sh`. Son 18 libros.
- **[PC]**: hecho en la computadora de Fernando con los scripts 01 a 54. Esos scripts no están aquí: las cifras son las que reportó esa parte y aquí no se volvieron a calcular.

## Los Excel de la PC

| Libro | Qué contesta |
|---|---|
| TikTok_Bolivia_a_fondo | Quién crea, quién vende y qué se mira en TikTok |
| Modelo_que_importar | Qué productos se sostienen, crecen o caen, probado con el pasado |
| Tecnologia_que_importa_la_competencia_v2 | Qué trae la competencia y a quién le compra |
| Tiendas_estilo_Miranda | Una importadora de novedades y las tiendas que se le parecen |
| Oportunidades_Bolivia_2027_v3 | Dónde rinde trabajar o poner un negocio |

## 1. Obtener los datos

| Procedimiento | Dónde | Qué se hizo |
|---|---|---|
| Lectura de tiendas | Nube | La primera vuelta buscó en 456 tiendas y 316 dieron productos. El primer catálogo limpio tuvo 298.255 productos de 305 tiendas. Con las lecturas siguientes llegó a 323.654 productos y 662 sitios visitados, que es la cifra vigente |
| Datos oficiales | Nube y PC | Importaciones del INE (2014 a 2026), Comtrade, aduanas de Chile, Perú y Paraguay, ATT, AGEMED, ASFI, SENAPI y ZOFRI |
| Encuestas | PC | Encuesta de Hogares 2024 y 2025, y Encuesta Continua de Empleo 2026, del INE |
| TikTok | Nube y PC | La nube leyó 252 tiendas y 2.736 videos. La PC amplió a 729 cuentas y 4.153 videos: vistas, precios, voz, etiquetas y en vivos |
| Google | Nube | Trends en 67 rubros, en una misma escala (llantas = 100). Maps y Facebook para las calles comerciales |
| Existencias en vivo | PC | Lecturas repetidas de Miranda y 14 tiendas. La diferencia entre dos lecturas aproxima lo vendido; no distingue venta, traslado ni reposición |
| Cuidado al leer | Ambas | Pausas entre pedidos, detenerse si el sitio frena y no repetir lo ya leído |

## 2. Limpiar y unir

- **Unión de empresas y productos:** por nombre, marca, modelo o código. Las dudosas se revisaron a mano o quedaron marcadas.
- **Clasificación por palabras:** qué producto muestra un texto o video, con exclusiones para evitar errores, como «dental» dentro de «accidental».
- **Análisis de video [PC]:** cortes, movimiento de cámara y luz, cuadro por cuadro, en 232 videos.
- **Entregables:** Excel, PowerPoint y PDF generados por código.

## 3. Estadística

| Técnica | Dónde | Para qué | Resultado |
|---|---|---|---|
| Captura y recaptura (Chapman) | Nube | Cuántos negocios faltan en Uyustus y Eloy Salmón | En parte de la Eloy Salmón los datos no alcanzaron |
| Curva lognormal y simulación | Nube | Unidades vendidas según el orden de «más vendidos» | 15% de error mediano en los 20 primeros; probado en una sola tienda real |
| Consumo aparente | Nube | Tamaño del mercado: producción + importación − exportación | Error de 1 a 5% en cemento, diésel y gasolina; 13 a 16% en vehículos y motos |
| Comparación espejo | Nube | Lo que declara un país contra lo que declara el otro | Muestra brechas sin explicar; no prueba contrabando |
| Prueba de Fisher | Nube | Canales de los mayoristas contra otras tiendas en línea | Dice si la diferencia puede ser casualidad |
| Búsquedas contra importación | Nube | Si buscar más anuncia importar más | Casi nada: 0,07 de 1 |
| Puntajes ponderados | Ambas | Ordenar rubros y oportunidades | Los pesos son criterio propio y se pueden cambiar |
| Regresión de Mincer | PC | Cuánto ganaría un independiente como empleado | En 2026 gana más por su cuenta cerca del 48% sin estudios superiores y del 30% con ellos |
| Ajuste bayesiano, errores agrupados y control de falsos hallazgos | PC | Comparar rubros con muestras chicas | El orden de rubros se repite en 2026: correlación de 0,75 |
| Pissarides-Weber (gasto en comida) | PC | Ingreso no declarado | Frágil: cambia según el método |
| Árboles y regresión logística | PC | Qué importar, probado en 9 fechas pasadas | Crecer: acierta 37% contra 20% al azar. Caer: 50% contra 20%. Sostenerse: 79%, igual que la regla simple «grande y estable» |
| Correlación de Spearman | PC | TikTok contra búsquedas y ventas | Búsquedas: 0,51. Ventas: −0,01 |
| Comparación dentro de la misma cuenta | PC | Qué se asocia con más vistas | Es asociación, no causa |
| Prueba de azar por simulación | PC | Si lo que Miranda muestra en video se vende más | 7 de 9 contra 35%; muestra muy chica |

## 4. Comprobación

- Los scripts de la nube tienen una prueba ejecutable. En la PC, los libros principales tienen un verificador que rehace cifras desde la fuente.
- Hubo una auditoría de la estadística y el código, con sus correcciones.
- Lo que falló se descartó, como el ritmo mensual de ventas, que daba 14 veces lo real.

## 5. Qué tan firme es

- **Más firme:** importaciones del INE, precios leídos y vistas de TikTok.
- **Intermedio:** orden de rubros, tamaño de mercado y riesgo de caída.
- **Débil:** ventas por TikTok, reparto por canal, contrabando y lo de Miranda.
- **En general:** las tiendas no son un censo y casi todo muestra asociación, no causa.

## 6. Qué se puede mostrar y qué no

- Los libros de la nube salen de fuentes públicas.
- Este repositorio es público: aquí no van bases, libros ni cifras de fuentes de uso interno.
