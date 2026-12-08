# Installeert de DoC-app als Windows-dienst met NSSM (https://nssm.cc).
# Uitvoeren als beheerder vanuit de hoofdmap van de repository.
param(
    [string]$Nssm = "C:\Tools\nssm\nssm.exe",
    [int]$Port = 8000
)
$ErrorActionPreference = "Stop"
$backend = (Resolve-Path backend).Path
$python = Join-Path $backend ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) { throw "Maak eerst de virtuele omgeving aan (zie deploy\windows\README.md)" }

& $Nssm install DocApp $python "-m uvicorn app.main:app --host 0.0.0.0 --port $Port"
& $Nssm set DocApp AppDirectory $backend
& $Nssm set DocApp DisplayName "DoC-app"
& $Nssm set DocApp Start SERVICE_AUTO_START
& $Nssm set DocApp AppStdout (Join-Path $backend "logs\docapp.log")
& $Nssm set DocApp AppStderr (Join-Path $backend "logs\docapp.log")
New-Item -ItemType Directory -Force (Join-Path $backend "logs") | Out-Null
& $Nssm start DocApp
Write-Host "Dienst DocApp gestart op poort $Port"
