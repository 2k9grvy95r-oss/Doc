# Maakt de PostgreSQL-gebruiker en -databank voor de DoC-app aan en zet DATABASE_URL in backend\.env.
# Uitvoeren vanuit de hoofdmap van de repository. Wachtwoorden worden gevraagd en nergens getoond.
param(
    [string]$Psql = "C:\Program Files\PostgreSQL\19\bin\psql.exe",
    [string]$DbName = "docapp",
    [string]$DbUser = "docapp"
)
$ErrorActionPreference = "Stop"
function Read-Secret($prompt) {
    $s = Read-Host $prompt -AsSecureString
    [Runtime.InteropServices.Marshal]::PtrToStringBSTR([Runtime.InteropServices.Marshal]::SecureStringToBSTR($s))
}
$env:PGPASSWORD = Read-Secret "Wachtwoord van de PostgreSQL-beheerder (postgres)"
$appPw = Read-Secret "Kies een nieuw wachtwoord voor databankgebruiker $DbUser"
$quoted = $appPw.Replace("'", "''")
try {
    & $Psql -U postgres -h localhost -v ON_ERROR_STOP=1 -c "CREATE ROLE $DbUser LOGIN PASSWORD '$quoted';"
    if ($LASTEXITCODE -ne 0) { throw "Gebruiker $DbUser aanmaken mislukt (zie de fout hierboven)." }
    & $Psql -U postgres -h localhost -v ON_ERROR_STOP=1 -c "CREATE DATABASE $DbName OWNER $DbUser;"
    if ($LASTEXITCODE -ne 0) { throw "Databank $DbName aanmaken mislukt (zie de fout hierboven)." }
} finally {
    Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
}

$encoded = [Uri]::EscapeDataString($appPw)
$envFile = "backend\.env"
$line = "DATABASE_URL=postgresql+psycopg://${DbUser}:${encoded}@localhost:5432/$DbName"
$content = Get-Content $envFile | Where-Object { $_ -notmatch '^DATABASE_URL=' }
Set-Content $envFile (@($line) + $content)
Write-Host "Databank $DbName aangemaakt en DATABASE_URL in $envFile gezet."
