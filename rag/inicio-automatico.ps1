# Crea la tarea de Windows que mantiene encendido el RAG: lo inicia al entrar a tu sesion
# y, si el proceso termina, lo vuelve a levantar en un maximo de 2 minutos.
# Quitarla:  Unregister-ScheduledTask AlmaDesign_RAG
param([string]$Nombre = "AlmaDesign_RAG")
$ErrorActionPreference = "Stop"
$raiz = Split-Path $PSScriptRoot -Parent
$python = Join-Path $PSScriptRoot ".venv\Scripts\pythonw.exe"
if (-not (Test-Path $python)) { throw "Falta $python. Instala primero el entorno (ver README)." }

$usuario = "$env:USERDOMAIN\$env:USERNAME"
$accion = New-ScheduledTaskAction -Execute $python -Argument "-m rag servir" -WorkingDirectory $raiz
$alEntrar = New-ScheduledTaskTrigger -AtLogOn -User $usuario
$alEntrar.Delay = "PT20S"
$vigilar = New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes 2)
$ajustes = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
$dueno = New-ScheduledTaskPrincipal -UserId $usuario -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName $Nombre -Action $accion -Trigger $alEntrar, $vigilar -Settings $ajustes `
    -Principal $dueno -Description "RAG local de la documentacion de Claude en http://127.0.0.1:8770" -Force | Out-Null
Start-ScheduledTask -TaskName $Nombre
Write-Output "Tarea $Nombre creada e iniciada."
