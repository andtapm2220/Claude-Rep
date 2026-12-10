# Vigía desde la PC: lo ejecuta la tarea programada "JobAgent Vigia PC" (ver instalar_vigia_pc.ps1).
# Prepara su propio Python la primera vez y luego corre tools\vigia_pc.py --push. Registro en state\vigia_pc.log
$ErrorActionPreference = "Continue"
$jobAgent = Split-Path -Parent $PSScriptRoot
Set-Location $jobAgent
$log = Join-Path $jobAgent "state\vigia_pc.log"
$py = Join-Path $jobAgent ".venv-vigia\Scripts\python.exe"
$env:UV_SYSTEM_CERTS = "1"          # red del trabajo con inspección TLS
$env:PYTHONIOENCODING = "utf-8"

function Log($m) { Add-Content -Path $log -Value ("{0:yyyy-MM-dd HH:mm} {1}" -f (Get-Date), $m) -Encoding utf8 }

# Sin internet no hay nada que hacer (la tarea vuelve a intentar en 2 horas)
if (-not (Test-Connection -ComputerName github.com -Count 1 -Quiet -ErrorAction SilentlyContinue)) {
    try { Invoke-WebRequest -Uri "https://github.com" -Method Head -TimeoutSec 15 -UseBasicParsing | Out-Null }
    catch { Log "sin internet; se omite"; exit 0 }
}

$uv = Get-Command uv -ErrorAction SilentlyContinue
if (-not (Test-Path $py)) {
    Log "creando .venv-vigia"
    if ($uv) {
        uv venv -q .venv-vigia 2>&1 | Out-File -FilePath $log -Append -Encoding utf8
    } else {
        $base = Get-Command py -ErrorAction SilentlyContinue
        if (-not $base) { $base = Get-Command python -ErrorAction SilentlyContinue }
        if (-not $base) { Log "ERROR: no hay Python ni uv en esta PC"; exit 1 }
        & $base.Source -m venv .venv-vigia 2>&1 | Out-File -FilePath $log -Append -Encoding utf8
    }
}
# Si faltan librerías (instalación cortada o requirements nuevos) se instalan, y el error queda en el registro.
# (09-12-2026: en la laptop la instalación falló en silencio y cada corrida terminaba en "No module named requests")
& $py -c "import requests, yaml, bs4, curl_cffi" 2>$null
if ($LASTEXITCODE -ne 0) {
    Log "instalando librerías"
    if ($uv) { uv pip install -q --python $py -r requirements.txt 2>&1 | Out-File -FilePath $log -Append -Encoding utf8 }
    else {
        & $py -m ensurepip -q 2>&1 | Out-Null
        & $py -m pip install -q --disable-pip-version-check -r requirements.txt 2>&1 | Out-File -FilePath $log -Append -Encoding utf8
    }
    & $py -c "import requests, yaml, bs4" 2>$null
    if ($LASTEXITCODE -ne 0) { Log "ERROR: no se pudieron instalar las librerías (ver líneas de arriba)"; exit 1 }
}

& $py tools\vigia_pc.py --push 2>&1 | Out-File -FilePath $log -Append -Encoding utf8
Log "fin (código $LASTEXITCODE)"

# Facebook (tools/facebook_local.py) cada 6 horas como máximo: más seguido gatilla el límite de Facebook.
# Antes se corría a mano y quedaba días sin actualizar (última vez 08-12-2026).
$marca = Join-Path $jobAgent "state\facebook_ultima.txt"
$toca = -not (Test-Path $marca) -or ((Get-Date) - (Get-Item $marca).LastWriteTime).TotalHours -ge 6
if ($toca) {
    & $py -c "import facebook_gql_scraper" 2>$null
    if ($LASTEXITCODE -ne 0) {
        Log "instalando facebook-gql-scraper"
        if ($uv) { uv pip install -q --python $py facebook-gql-scraper 2>&1 | Out-File -FilePath $log -Append -Encoding utf8 }
        else { & $py -m pip install -q --disable-pip-version-check facebook-gql-scraper 2>&1 | Out-File -FilePath $log -Append -Encoding utf8 }
    }
    Set-Content -Path $marca -Value (Get-Date -Format s)
    & $py tools\facebook_local.py --push 2>&1 | Out-File -FilePath $log -Append -Encoding utf8
    Log "facebook fin (código $LASTEXITCODE)"
}
