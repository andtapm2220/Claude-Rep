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

if (-not (Test-Path $py)) {
    Log "creando .venv-vigia"
    if (Get-Command uv -ErrorAction SilentlyContinue) {
        uv venv -q .venv-vigia 2>&1 | Out-Null
        uv pip install -q --python $py -r requirements.txt 2>&1 | Out-Null
    } else {
        $base = Get-Command py -ErrorAction SilentlyContinue
        if (-not $base) { $base = Get-Command python -ErrorAction SilentlyContinue }
        if (-not $base) { Log "ERROR: no hay Python ni uv en esta PC"; exit 1 }
        & $base.Source -m venv .venv-vigia
        & $py -m pip install -q -r requirements.txt 2>&1 | Out-Null
    }
}

& $py tools\vigia_pc.py --push 2>&1 | Out-File -FilePath $log -Append -Encoding utf8
Log "fin (código $LASTEXITCODE)"
