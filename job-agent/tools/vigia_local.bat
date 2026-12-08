@echo off
rem Tarea programada de Windows: vigía desde la PC (ver tools\vigia_local.py)
cd /d "%~dp0.."
".venv-vigia\Scripts\python.exe" tools\vigia_local.py --push >> state\vigia_local.log 2>&1
