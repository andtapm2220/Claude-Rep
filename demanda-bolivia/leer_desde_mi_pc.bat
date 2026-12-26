@echo off
rem Lee desde esta PC las tiendas que cortan la conexion a la nube. Doble clic y esperar.
rem Al final deja resultado.zip en esta misma carpeta.
cd /d "%~dp0"
set PYTHONUTF8=1
py -3 --version >nul 2>&1
if errorlevel 1 (
  echo Falta Python. Lo instalo; cuando termine, vuelve a abrir este archivo.
  winget install -e --id Python.Python.3.13
  pause
  exit /b 1
)
if not exist .venv\Scripts\python.exe py -3 -m venv .venv
.venv\Scripts\python -m pip install -q --disable-pip-version-check requests protego duckdb pandas pyarrow
if errorlevel 1 (
  echo No se pudieron instalar los componentes. Copia el error de arriba.
  pause
  exit /b 1
)
echo Leyendo 12 tiendas. Puede tardar unos 10 a 20 minutos. No cierres esta ventana.
.venv\Scripts\python scraper.py americanchemical.com.bo bubblegummers.bo coconut.com.bo consmart.com.bo digitalstore.com.bo hillerelectric.com.bo hogaryjardin.mainter.com.bo makita.bo manaco.com.bo portobello.com.bo productosdelimpieza.com.bo tiendaoutlet.aquarella.com.bo
.venv\Scripts\python -m zipfile -c resultado.zip datos
echo.
echo Listo. Sube resultado.zip al chat.
pause
