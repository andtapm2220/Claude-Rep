# Instala (o reinstala) la tarea programada "JobAgent Vigia PC" para el usuario actual. No necesita administrador.
# Corre tools\vigia_pc.ps1 cada 2 horas; si la PC estaba apagada o dormida, corre apenas se pueda.
# Uso:  powershell -ExecutionPolicy Bypass -File tools\instalar_vigia_pc.ps1
# Quitar: Unregister-ScheduledTask -TaskName "JobAgent Vigia PC" -Confirm:$false
$script = Join-Path $PSScriptRoot "vigia_pc.ps1"
$accion = New-ScheduledTaskAction -Execute "powershell.exe" `
    -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$script`""
$cuando = New-ScheduledTaskTrigger -Once -At (Get-Date).Date.AddHours(7) `
    -RepetitionInterval (New-TimeSpan -Hours 2) -RepetitionDuration (New-TimeSpan -Days 3650)
$ajustes = New-ScheduledTaskSettingsSet -StartWhenAvailable -RunOnlyIfNetworkAvailable -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 30) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName "JobAgent Vigia PC" -Action $accion -Trigger $cuando -Settings $ajustes `
    -Description "Baja las páginas de empleo que rechazan la nube y las sube al agente (job-agent/tools/vigia_pc.py)" -Force | Out-Null
Write-Host "Tarea 'JobAgent Vigia PC' instalada: corre cada 2 horas desde las 07:00. Primera corrida ahora..."
Start-ScheduledTask -TaskName "JobAgent Vigia PC"
