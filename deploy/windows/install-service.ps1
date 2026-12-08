# Installeert de DoC-app als Windows-dienst met NSSM (https://nssm.cc).
# Uitvoeren als administrator vanuit de hoofdmap van de repository, bv.:
#   .\deploy\windows\install-service.ps1 -ServiceAccount "DOMEIN\gebruiker"
# Zonder -ServiceAccount draait de dienst als LocalSystem; dat werkt alleen als Python
# voor alle gebruikers geinstalleerd is.
param(
    [string]$Nssm = "C:\Tools\nssm\nssm.exe",
    [int]$Port = 8000,
    [string]$ServiceAccount = "",
    [string]$ServiceName = "DocApp"
)
$ErrorActionPreference = "Stop"
$backend = (Resolve-Path backend).Path
$python = Join-Path $backend ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) { throw "Maak eerst de virtuele omgeving aan (zie deploy\windows\README.md)" }
$logs = Join-Path $backend "logs"
New-Item -ItemType Directory -Force $logs | Out-Null

& $Nssm install $ServiceName $python "-m uvicorn app.main:app --host 0.0.0.0 --port $Port"
& $Nssm set $ServiceName AppDirectory $backend
& $Nssm set $ServiceName DisplayName "DoC-app"
& $Nssm set $ServiceName Start SERVICE_AUTO_START
& $Nssm set $ServiceName AppStdout (Join-Path $logs "docapp.log")
& $Nssm set $ServiceName AppStderr (Join-Path $logs "docapp.log")
& $Nssm set $ServiceName AppRotateFiles 1
& $Nssm set $ServiceName AppRotateBytes 10485760

if ($ServiceAccount) {
    $secure = Read-Host "Wachtwoord van $ServiceAccount" -AsSecureString
    $plain = [Runtime.InteropServices.Marshal]::PtrToStringBSTR([Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure))
    & $Nssm set $ServiceName ObjectName $ServiceAccount $plain
    $plain = $null
}

if (-not (Get-NetFirewallRule -DisplayName "DoC-app poort $Port" -ErrorAction SilentlyContinue)) {
    New-NetFirewallRule -DisplayName "DoC-app poort $Port" -Direction Inbound -Protocol TCP -LocalPort $Port -Action Allow -Profile Domain,Private | Out-Null
}

& $Nssm start $ServiceName
Write-Host "Dienst $ServiceName gestart op poort $Port"
