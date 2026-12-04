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

$AdHabilitado = @("1", "true", "yes", "si") -contains (($env:AD_ENABLED + "").Trim().ToLowerInvariant())
if ($AdHabilitado) {
    if ($env:PORTAL_ACCESO -ne "login") { throw "Active Directory requiere PORTAL_ACCESO=login." }
    $AdRequired = @("AD_HOST", "AD_NETBIOS_DOMAIN", "AD_BASE_DN", "AD_MODE", "PORTAL_PUBLIC_URL")
    $AdMissing = @($AdRequired | Where-Object { [string]::IsNullOrWhiteSpace([Environment]::GetEnvironmentVariable($_)) })
    if ($AdMissing.Count -gt 0) { throw "Active Directory habilitado pero faltan variables: $($AdMissing -join ', ')." }
    $AdMode = (($env:AD_MODE + "").Trim().ToLowerInvariant())
    if ($AdMode -notin @("plano", "plain", "ldap", "ldaps", "starttls")) {
        throw "AD_MODE debe ser plano, starttls o ldaps."
    }
    if ($AdMode -in @("plano", "plain", "ldap")) {
        Write-Warning "Active Directory usara LDAP/NTLM por el puerto 389 sin TLS, igual que 4DX. Migre a LDAPS o StartTLS cuando TI renueve los certificados."
    }
    if ($env:PORTAL_PUBLIC_URL -notmatch '^https://') { throw "Active Directory requiere publicar el portal por HTTPS." }
    $CookiesSeguras = @("1", "true", "yes", "si") -contains (($env:DJANGO_SECURE_COOKIES + "").Trim().ToLowerInvariant())
    if (-not $CookiesSeguras) { throw "Active Directory requiere DJANGO_SECURE_COOKIES=true." }
    if ($env:AD_CA_CERT_FILE -and -not (Test-Path -LiteralPath $env:AD_CA_CERT_FILE -PathType Leaf)) {
        throw "No existe el certificado CA configurado en AD_CA_CERT_FILE."
    }
}

$CorreoHabilitado = @("1", "true", "yes", "si") -contains (($env:CORREO_ENABLED + "").Trim().ToLowerInvariant())
if ($CorreoHabilitado) {
    $Required = @("CORREO_SSH_HOST", "CORREO_SSH_USER", "CORREO_REMITENTE_EMAIL", "PORTAL_PUBLIC_URL")
    $Missing = @($Required | Where-Object { [string]::IsNullOrWhiteSpace([Environment]::GetEnvironmentVariable($_)) })
    if ($Missing.Count -gt 0) { throw "Correo habilitado pero faltan variables: $($Missing -join ', ')." }
    $PasswordFile = if ($env:CORREO_SSH_PASSWORD_FILE) { $env:CORREO_SSH_PASSWORD_FILE } else { Join-Path $ProjectRoot "secrets\correo_ssh_password.txt" }
    $KnownHosts = if ($env:CORREO_SSH_KNOWN_HOSTS) { $env:CORREO_SSH_KNOWN_HOSTS } else { Join-Path $ProjectRoot "secrets\correo_known_hosts" }
    foreach ($Path in @($PasswordFile, $KnownHosts)) {
        if (-not (Test-Path -LiteralPath $Path -PathType Leaf) -or (Get-Item -LiteralPath $Path).Length -eq 0) {
            throw "Correo habilitado pero falta preparar $Path. La publicacion fue detenida."
        }
    }
    Write-Host "Configuracion e identidad SSH de correo presentes."
}

Push-Location $ProjectRoot
try {
    & $Python manage.py check
    if ($LASTEXITCODE -ne 0) { throw "Django check fallo." }
    & $Python manage.py migrate --noinput
    if ($LASTEXITCODE -ne 0) { throw "Las migraciones fallaron." }
    if ($AdHabilitado) {
        & $Python manage.py preparar_autenticacion_ad
        if ($LASTEXITCODE -ne 0) { throw "No se pudieron preparar las cuentas para Active Directory." }
    }
    & $Python manage.py collectstatic --noinput
    if ($LASTEXITCODE -ne 0) { throw "collectstatic fallo." }
    Write-Host "Iniciando Portal GFAC en ${ListenAddress}:$Port."
    & $Waitress --listen="${ListenAddress}:$Port" portal_gfac.wsgi:application
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
