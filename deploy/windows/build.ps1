# Bouwt de frontend en zet ze in de backend, zodat alles via een server draait.
# Uitvoeren vanuit de hoofdmap van de repository:  .\deploy\windows\build.ps1
$ErrorActionPreference = "Stop"
Push-Location frontend
npm ci
npm run build
Pop-Location
if (Test-Path backend\app\static) { Remove-Item -Recurse -Force backend\app\static }
Copy-Item -Recurse frontend\dist backend\app\static
Write-Host "Frontend gebouwd en gekopieerd naar backend\app\static"
