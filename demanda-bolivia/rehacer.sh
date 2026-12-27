#!/bin/sh
# Rehace todo lo que sale de los datos ya bajados, en orden y sin red. Uso: sh rehacer.sh
set -e
cd "$(dirname "$0")"
for paso in "ventas.py estimar" precios.py catalogo.py fichas.py excel.py buscador.py "excel.py prueba" "buscador.py prueba"; do
    echo "== $paso"
    ${PYTHON:-python} -W ignore $paso
done
