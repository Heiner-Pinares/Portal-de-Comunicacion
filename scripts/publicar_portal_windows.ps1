param(
    [int]$Port = 8000,
    [string]$ListenAddress = "0.0.0.0"
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$Waitress = Join-Path $ProjectRoot ".venv\Scripts\waitress-serve.exe"

if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) { throw "No existe $Python. Cree el entorno virtual e instale requirements.txt." }
if (-not (Test-Path -LiteralPath $Waitress -PathType Leaf)) { throw "No existe Waitress. Ejecute .venv\Scripts\pip.exe install -r requirements.txt." }
if ($env:DJANGO_DEBUG -ne "0") { throw "Para publicar configure DJANGO_DEBUG=0 en la cuenta de servicio." }
if ([string]::IsNullOrWhiteSpace($env:DJANGO_SECRET_KEY)) { throw "Para publicar configure una DJANGO_SECRET_KEY larga y aleatoria." }
if ([string]::IsNullOrWhiteSpace($env:DJANGO_ALLOWED_HOSTS)) { throw "Para publicar configure DJANGO_ALLOWED_HOSTS con el nombre o IP del portal." }

$CorreoHabilitado = @("1", "true", "yes", "si", "sí") -contains (($env:CORREO_ENABLED + "").Trim().ToLowerInvariant())
if ($CorreoHabilitado) {
    $Required = @("CORREO_SSH_HOST", "CORREO_SSH_USER", "CORREO_REMITENTE_EMAIL", "PORTAL_PUBLIC_URL")
    $Missing = @($Required | Where-Object { [string]::IsNullOrWhiteSpace([Environment]::GetEnvironmentVariable($_)) })
    if ($Missing.Count -gt 0) { throw "Correo habilitado pero faltan variables: $($Missing -join ', ')." }
    $PasswordFile = if ($env:CORREO_SSH_PASSWORD_FILE) { $env:CORREO_SSH_PASSWORD_FILE } else { Join-Path $ProjectRoot "secrets\correo_ssh_password.txt" }
    $KnownHosts = if ($env:CORREO_SSH_KNOWN_HOSTS) { $env:CORREO_SSH_KNOWN_HOSTS } else { Join-Path $ProjectRoot "secrets\correo_known_hosts" }
    foreach ($Path in @($PasswordFile, $KnownHosts)) {
        if (-not (Test-Path -LiteralPath $Path -PathType Leaf) -or (Get-Item -LiteralPath $Path).Length -eq 0) {
            throw "Correo habilitado pero falta preparar $Path. La publicación fue detenida."
        }
    }
    Write-Host "Configuración e identidad SSH de correo presentes."
}

Push-Location $ProjectRoot
try {
    & $Python manage.py check
    if ($LASTEXITCODE -ne 0) { throw "Django check falló." }
    & $Python manage.py migrate --noinput
    if ($LASTEXITCODE -ne 0) { throw "Las migraciones fallaron." }
    & $Python manage.py collectstatic --noinput
    if ($LASTEXITCODE -ne 0) { throw "collectstatic falló." }
    Write-Host "Iniciando Portal GFAC en ${ListenAddress}:$Port."
    & $Waitress --listen="${ListenAddress}:$Port" portal_gfac.wsgi:application
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
