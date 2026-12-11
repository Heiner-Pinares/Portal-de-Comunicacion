param(
    [Parameter(Mandatory = $true)]
    [string]$ServiceAccount,
    [Parameter(Mandatory = $true)]
    [string]$PublicUrl,
    [ValidateRange(1, 65535)]
    [int]$Port = 8007,
    [ValidateRange(4, 128)]
    [int]$Threads = 8,
    [string[]]$AllowedRemoteAddress = @("LocalSubnet"),
    [switch]$AllowInternalHttp,
    [switch]$BehindHttpsProxy,
    [switch]$SkipFirewallRule
)

$ErrorActionPreference = "Stop"
$TaskName = "PortalComunicacionesGFAC-Inicio"
$RuntimeName = "PortalComunicacionesGFAC"
$FirewallRuleName = "Portal Comunicaciones GFAC - TCP 8007"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$Waitress = Join-Path $ProjectRoot ".venv\Scripts\waitress-serve.exe"
$Runner = Join-Path $PSScriptRoot "iniciar_portal_windows.ps1"
$RuntimeRoot = Join-Path $env:ProgramData $RuntimeName
$LogDirectory = Join-Path $RuntimeRoot "logs"
$StaticRoot = Join-Path $RuntimeRoot "staticfiles"
$ConfigDirectory = Join-Path $RuntimeRoot "config"
$SecretsDirectory = Join-Path $RuntimeRoot "secrets"
$ConfigPath = Join-Path $ConfigDirectory "portal_environment.json"
$SecretKeyPath = Join-Path $SecretsDirectory "django_secret_key.txt"
$PowerAutomateUrlPath = Join-Path $SecretsDirectory "power_automate_url.txt"

function Assert-Administrator {
    $Identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $Principal = [Security.Principal.WindowsPrincipal]::new($Identity)
    if (-not $Principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw "Abra PowerShell como administrador para publicar el portal."
    }
}

function Set-ExplicitAcl {
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [Parameter(Mandatory = $true)][string[]]$AccessEntries,
        [switch]$Recursive
    )
    # Conceder primero los permisos explícitos. Si se quita antes la herencia
    # de un árbol existente, algunos archivos pueden quedarse sin ninguna ACE
    # y ni siquiera una consola elevada logra recorrerlos para repararlos.
    foreach ($Entry in $AccessEntries) {
        $GrantArgs = @($Path, "/grant:r", $Entry, "/C")
        if ($Recursive) { $GrantArgs += "/T" }
        & icacls.exe @GrantArgs | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "No se pudo asignar $Entry en $Path." }
    }
    $InheritanceArgs = @($Path, "/inheritance:r", "/C")
    if ($Recursive) { $InheritanceArgs += "/T" }
    & icacls.exe @InheritanceArgs | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "No se pudo restringir la herencia de $Path." }
}

function Test-TcpPort {
    param([string]$HostName = "127.0.0.1", [int]$TargetPort)
    $Client = [Net.Sockets.TcpClient]::new()
    try {
        $Result = $Client.BeginConnect($HostName, $TargetPort, $null, $null)
        if (-not $Result.AsyncWaitHandle.WaitOne(1000)) { return $false }
        $Client.EndConnect($Result)
        return $true
    }
    catch { return $false }
    finally { $Client.Dispose() }
}

function Invoke-PortalCommand {
    param([string[]]$Arguments, [string]$FailureMessage)
    $PreviousPreference = $ErrorActionPreference
    try {
        $ErrorActionPreference = "Continue"
        & $Python @Arguments
        $ExitCode = $LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = $PreviousPreference
    }
    if ($ExitCode -ne 0) { throw $FailureMessage }
}

Assert-Administrator

# Conservar la configuracion funcional de publicaciones anteriores. Los valores
# definidos expresamente en la ventana actual tienen prioridad; el archivo solo
# completa variables ausentes. Asi, cambiar la URL publica o habilitar una
# integracion no desactiva accidentalmente AD, correo u otras integraciones.
if (Test-Path -LiteralPath $ConfigPath -PathType Leaf) {
    try {
        $ExistingConfig = Get-Content -LiteralPath $ConfigPath -Raw -Encoding UTF8 | ConvertFrom-Json
        foreach ($Property in $ExistingConfig.PSObject.Properties) {
            $CurrentValue = [Environment]::GetEnvironmentVariable($Property.Name, "Process")
            $ExistingValue = [string]$Property.Value
            if ([string]::IsNullOrWhiteSpace($CurrentValue) -and -not [string]::IsNullOrWhiteSpace($ExistingValue)) {
                [Environment]::SetEnvironmentVariable($Property.Name, $ExistingValue, "Process")
            }
        }
    }
    catch {
        throw "No se pudo leer la configuracion existente en $ConfigPath. $($_.Exception.Message)"
    }
}

if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {
    throw "No existe $Python. Cree .venv e instale requirements.txt antes de publicar."
}
if (-not (Test-Path -LiteralPath $Waitress -PathType Leaf)) {
    throw "No existe Waitress. Ejecute .\.venv\Scripts\python.exe -m pip install -r requirements.txt."
}
if (-not (Test-Path -LiteralPath $Runner -PathType Leaf)) {
    throw "Falta $Runner. Actualice el repositorio completo antes de publicar."
}

try {
    $Account = [Security.Principal.NTAccount]::new($ServiceAccount)
    $ServiceSid = $Account.Translate([Security.Principal.SecurityIdentifier]).Value
}
catch {
    throw "La cuenta $ServiceAccount no existe o no puede resolverse en este servidor."
}

try { $Uri = [Uri]$PublicUrl }
catch { throw "PublicUrl no es valida. Use una URL directa como http://LIMDOCFACTV02:8007." }
if ($PublicUrl -match '[\[\]\(\)]') {
    throw "PublicUrl contiene formato Markdown. Use solamente la URL directa."
}
if ($Uri.Scheme -notin @("http", "https") -or [string]::IsNullOrWhiteSpace($Uri.Host)) {
    throw "PublicUrl debe comenzar con http:// o https:// y contener un host."
}
if ($Uri.AbsolutePath -ne "/") {
    throw "PublicUrl no debe contener una ruta; use solamente el origen del portal."
}
$Https = $Uri.Scheme -eq "https"
if (-not $Https -and -not $AllowInternalHttp) {
    throw "HTTP interno requiere confirmacion explicita. Repita el comando agregando -AllowInternalHttp."
}
if ($Https -and -not $BehindHttpsProxy) {
    throw "No se habilita HTTPS ficticio. Use -BehindHttpsProxy solo cuando exista un proxy corporativo HTTPS."
}
if ($BehindHttpsProxy -and -not $Https) {
    throw "-BehindHttpsProxy requiere una PublicUrl https://."
}
if (-not $Https -and $Uri.Port -ne $Port) {
    throw "El puerto de PublicUrl ($($Uri.Port)) debe coincidir con -Port ($Port)."
}

$Origin = "{0}://{1}" -f $Uri.Scheme, $Uri.Authority
$LocalIPv4 = @(
    Get-NetIPAddress -AddressFamily IPv4 -AddressState Preferred -ErrorAction SilentlyContinue |
        Where-Object { $_.IPAddress -ne "127.0.0.1" -and $_.IPAddress -notlike "169.254.*" } |
        Select-Object -ExpandProperty IPAddress
)
$AllowedHosts = @(
    $Uri.Host,
    $env:COMPUTERNAME,
    [Net.Dns]::GetHostName(),
    $LocalIPv4,
    "127.0.0.1",
    "localhost"
) | Where-Object { -not [string]::IsNullOrWhiteSpace([string]$_) } | Select-Object -Unique
$TrustedOrigins = @(
    $AllowedHosts | ForEach-Object { "{0}://{1}:{2}" -f $Uri.Scheme, $_, $Uri.Port }
)
$SecretKey = ($env:DJANGO_SECRET_KEY + "").Trim()
$ExistingSecretIsValid = (Test-Path -LiteralPath $SecretKeyPath -PathType Leaf) -and ((Get-Item -LiteralPath $SecretKeyPath).Length -gt 0)
if ([string]::IsNullOrWhiteSpace($SecretKey) -and -not $ExistingSecretIsValid) {
    throw "Falta DJANGO_SECRET_KEY. Genere una clave en esta ventana antes de publicar."
}

$AdEnabled = @("1", "true", "yes", "si") -contains (($env:AD_ENABLED + "").Trim().ToLowerInvariant())
if ($AdEnabled) {
    $RequiredAd = @("AD_HOST", "AD_NETBIOS_DOMAIN", "AD_BASE_DN", "AD_MODE", "AD_PORT")
    $MissingAd = @($RequiredAd | Where-Object { [string]::IsNullOrWhiteSpace([Environment]::GetEnvironmentVariable($_, "Process")) })
    if ($MissingAd.Count -gt 0) { throw "Active Directory incompleto. Faltan: $($MissingAd -join ', ')." }
    $AdMode = (($env:AD_MODE + "").Trim().ToLowerInvariant())
    if ($AdMode -notin @("plano", "plain", "ldap", "starttls", "ldaps")) {
        throw "AD_MODE debe ser plano, starttls o ldaps."
    }
    if ($AdMode -in @("plano", "plain", "ldap")) {
        Write-Warning "AD usara LDAP/NTLM por 389 sin TLS, igual que 4DX."
    }
    if (-not $Https) {
        Write-Warning "La URL publica usa HTTP interno. Las credenciales del navegador no viajan cifradas hasta el portal."
    }
}

$CorreoEnabled = @("1", "true", "yes", "si") -contains (($env:CORREO_ENABLED + "").Trim().ToLowerInvariant())
if ($CorreoEnabled) {
    $RequiredMail = @("CORREO_SSH_HOST", "CORREO_SSH_USER", "CORREO_REMITENTE_EMAIL")
    $MissingMail = @($RequiredMail | Where-Object { [string]::IsNullOrWhiteSpace([Environment]::GetEnvironmentVariable($_, "Process")) })
    if ($MissingMail.Count -gt 0) { throw "Correo incompleto. Faltan: $($MissingMail -join ', ')." }
    $PasswordFile = if ($env:CORREO_SSH_PASSWORD_FILE) { $env:CORREO_SSH_PASSWORD_FILE } else { Join-Path $ProjectRoot "secrets\correo_ssh_password.txt" }
    $KnownHosts = if ($env:CORREO_SSH_KNOWN_HOSTS) { $env:CORREO_SSH_KNOWN_HOSTS } else { Join-Path $ProjectRoot "secrets\correo_known_hosts" }
    foreach ($RequiredFile in @($PasswordFile, $KnownHosts)) {
        if (-not (Test-Path -LiteralPath $RequiredFile -PathType Leaf) -or (Get-Item -LiteralPath $RequiredFile).Length -eq 0) {
            throw "Correo habilitado pero falta preparar $RequiredFile."
        }
    }
}

$AiEnabled = @("1", "true", "yes", "si") -contains (($env:AI_ASSISTANT_ENABLED + "").Trim().ToLowerInvariant())
$PowerAutomateUrl = ($env:POWER_AUTOMATE_URL + "").Trim()
$ExistingAiSecretIsValid = (Test-Path -LiteralPath $PowerAutomateUrlPath -PathType Leaf) -and `
    ((Get-Item -LiteralPath $PowerAutomateUrlPath).Length -gt 0)
if ($AiEnabled) {
    if ([string]::IsNullOrWhiteSpace($PowerAutomateUrl) -and -not $ExistingAiSecretIsValid) {
        throw "La IA esta habilitada, pero falta POWER_AUTOMATE_URL. Configure la URL firmada de Power Automate."
    }
    if (-not [string]::IsNullOrWhiteSpace($PowerAutomateUrl)) {
        try { $AiUri = [Uri]$PowerAutomateUrl }
        catch { throw "POWER_AUTOMATE_URL no es una URL valida." }
        if ($AiUri.Scheme -ne "https" -or [string]::IsNullOrWhiteSpace($AiUri.Host) -or `
                -not [string]::IsNullOrWhiteSpace($AiUri.UserInfo) -or `
                -not [string]::IsNullOrWhiteSpace($AiUri.Fragment)) {
            throw "POWER_AUTOMATE_URL debe ser HTTPS y no incluir credenciales ni fragmento."
        }
    }
}

New-Item -ItemType Directory -Force -Path $RuntimeRoot, $LogDirectory, $StaticRoot, $ConfigDirectory, $SecretsDirectory | Out-Null
$RuntimeAcl = @(
    "*${ServiceSid}:(OI)(CI)RX",
    "*S-1-5-18:(OI)(CI)F",
    "*S-1-5-32-544:(OI)(CI)F"
)
Set-ExplicitAcl -Path $RuntimeRoot -AccessEntries $RuntimeAcl
$WritableAcl = @(
    "*${ServiceSid}:(OI)(CI)M",
    "*S-1-5-18:(OI)(CI)F",
    "*S-1-5-32-544:(OI)(CI)F"
)
Set-ExplicitAcl -Path $LogDirectory -AccessEntries $WritableAcl -Recursive
Set-ExplicitAcl -Path $StaticRoot -AccessEntries $WritableAcl -Recursive
$ProtectedDirectoryAcl = @(
    "*${ServiceSid}:(OI)(CI)RX",
    "*S-1-5-18:(OI)(CI)F",
    "*S-1-5-32-544:(OI)(CI)F"
)
Set-ExplicitAcl -Path $ConfigDirectory -AccessEntries $ProtectedDirectoryAcl -Recursive
Set-ExplicitAcl -Path $SecretsDirectory -AccessEntries $ProtectedDirectoryAcl -Recursive

# SQLite y media viven dentro del proyecto; la cuenta de servicio necesita
# modificacion solo en este checkout, nunca en carpetas de otros portales.
& icacls.exe $ProjectRoot "/grant" "*${ServiceSid}:(OI)(CI)M" "/T" "/C" | Out-Null
if ($LASTEXITCODE -ne 0) { throw "No se pudieron conceder permisos del proyecto a $ServiceAccount." }

if (-not [string]::IsNullOrWhiteSpace($SecretKey)) {
    [IO.File]::WriteAllText($SecretKeyPath, $SecretKey, [Text.UTF8Encoding]::new($false))
}
$SecretAcl = @(
    "*${ServiceSid}:(R)",
    "*S-1-5-18:(F)",
    "*S-1-5-32-544:(F)"
)
Set-ExplicitAcl -Path $SecretKeyPath -AccessEntries $SecretAcl
$SecretKey = $null
if ($AiEnabled) {
    if (-not [string]::IsNullOrWhiteSpace($PowerAutomateUrl)) {
        [IO.File]::WriteAllText($PowerAutomateUrlPath, $PowerAutomateUrl, [Text.UTF8Encoding]::new($false))
    }
    Set-ExplicitAcl -Path $PowerAutomateUrlPath -AccessEntries $SecretAcl
}
$PowerAutomateUrl = $null

$NamesToPreserve = @(
    "PORTAL_ACCESO", "PORTAL_IP_DESDE_PROXY", "PORTAL_ADMIN_CODIGOS", "PORTAL_DOMINIO_CORREO", "PORTAL_ADMINS",
    "AD_ENABLED", "AD_HOST", "AD_NETBIOS_DOMAIN", "AD_BASE_DN", "AD_MODE", "AD_PORT", "AD_CA_CERT_FILE",
    "AD_CONNECT_TIMEOUT", "AD_RECEIVE_TIMEOUT", "AD_USERNAME_REGEX", "AD_ALLOWED_EMAIL_DOMAINS", "AD_DEFAULT_ROLE",
    "AD_SYNC_PROFILE", "AD_RATE_LIMIT_ATTEMPTS", "AD_RATE_LIMIT_WINDOW_SECONDS",
    "AI_ASSISTANT_ENABLED", "AI_REQUEST_TIMEOUT", "AI_MAX_INPUT_LENGTH", "AI_MAX_CONTEXT_LENGTH",
    "AI_MAX_RESPONSE_LENGTH", "AI_RATE_LIMIT_REQUESTS", "AI_RATE_LIMIT_WINDOW", "AI_MAX_CONCURRENT_REQUESTS",
    "AI_DUPLICATE_CACHE_SECONDS", "AI_ASSISTANT_ALLOWED_GROUPS",
    "CORREO_ENABLED", "CORREO_SSH_HOST", "CORREO_SSH_PORT", "CORREO_SSH_USER", "CORREO_SSH_PASSWORD_FILE",
    "CORREO_SSH_TIMEOUT", "CORREO_SSH_KNOWN_HOSTS", "CORREO_REMITENTE_NOMBRE", "CORREO_REMITENTE_EMAIL",
    "SHAREPOINT_CARPETA", "SHAREPOINT_MODO", "SHAREPOINT_CARPETA_URL", "SHAREPOINT_SITE_URL",
    "EMAIL_BACKEND", "EMAIL_HOST", "EMAIL_PORT", "EMAIL_HOST_USER", "DEFAULT_FROM_EMAIL", "GFAC_LISTAS_DISTRIBUCION"
)
$Config = [ordered]@{}
foreach ($Name in $NamesToPreserve) {
    $Value = [Environment]::GetEnvironmentVariable($Name, "Process")
    if ($null -ne $Value -and $Value -ne "") { $Config[$Name] = [string]$Value }
}
$Config["DJANGO_DEBUG"] = "0"
$Config["DJANGO_ALLOWED_HOSTS"] = ($AllowedHosts -join ",")
$Config["DJANGO_CSRF_TRUSTED_ORIGINS"] = ($TrustedOrigins -join ",")
$Config["DJANGO_SECRET_KEY_FILE"] = $SecretKeyPath
if ($AiEnabled) { $Config["POWER_AUTOMATE_URL_FILE"] = $PowerAutomateUrlPath }
$Config["DJANGO_STATIC_ROOT"] = $StaticRoot
$Config["PORTAL_PUBLIC_URL"] = $Origin
$Config["PORTAL_ACCESO"] = "login"
$Config["DJANGO_SECURE_COOKIES"] = $(if ($Https) { "true" } else { "false" })
$Config["DJANGO_TRUST_X_FORWARDED_PROTO"] = $(if ($BehindHttpsProxy) { "true" } else { "false" })
$Config["DJANGO_SECURE_SSL_REDIRECT"] = $(if ($Https) { "true" } else { "false" })
$Config["DJANGO_SECURE_HSTS_SECONDS"] = $(if ($Https) { "31536000" } else { "0" })
$Config["DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS"] = "false"
$Config["DJANGO_SECURE_HSTS_PRELOAD"] = "false"
[IO.File]::WriteAllText($ConfigPath, ($Config | ConvertTo-Json), [Text.UTF8Encoding]::new($false))
Set-ExplicitAcl -Path $ConfigPath -AccessEntries $SecretAcl

foreach ($Entry in $Config.GetEnumerator()) {
    [Environment]::SetEnvironmentVariable($Entry.Key, [string]$Entry.Value, "Process")
}
Remove-Item Env:DJANGO_SECRET_KEY -ErrorAction SilentlyContinue
Remove-Item Env:POWER_AUTOMATE_URL -ErrorAction SilentlyContinue

$WriteProbe = Join-Path $StaticRoot ".write-test-$PID"
try { [IO.File]::WriteAllText($WriteProbe, "ok") }
catch { throw "STATIC_ROOT no es escribible: $StaticRoot. Revise sus permisos." }
finally { Remove-Item -LiteralPath $WriteProbe -Force -ErrorAction SilentlyContinue }

Push-Location $ProjectRoot
try {
    Write-Host "Comprobando dependencias..."
    Invoke-PortalCommand -Arguments @("-c", "import django, ldap3, waitress, whitenoise; from Crypto.Hash import MD4; print('Dependencias: OK')") -FailureMessage "Faltan dependencias. Ejecute .\.venv\Scripts\python.exe -m pip install -r requirements.txt."
    Write-Host "Comprobando base de datos..."
    Invoke-PortalCommand -Arguments @("manage.py", "shell", "-c", "from django.db import connection; connection.ensure_connection(); print('Base de datos: OK')") -FailureMessage "No se pudo conectar con la base de datos. Revise db.sqlite3 y sus permisos."
    Invoke-PortalCommand -Arguments @("manage.py", "check") -FailureMessage "manage.py check detecto errores. No se registro la tarea."
    Invoke-PortalCommand -Arguments @("manage.py", "check", "--deploy") -FailureMessage "manage.py check --deploy detecto errores. No se registro la tarea."
    $PreviousPreference = $ErrorActionPreference
    try {
        $ErrorActionPreference = "Continue"
        & $Python "manage.py" "migrate" "--check"
        $MigrationExit = $LASTEXITCODE
    }
    finally { $ErrorActionPreference = $PreviousPreference }
    if ($MigrationExit -ne 0) {
        throw "Hay migraciones pendientes. Ejecute .\.venv\Scripts\python.exe manage.py migrate y vuelva a publicar."
    }
    Invoke-PortalCommand -Arguments @("manage.py", "collectstatic", "--noinput") -FailureMessage "collectstatic fallo. Revise los permisos de $StaticRoot."
}
finally { Pop-Location }

$Existing = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if ($Existing -and $Existing.State -eq "Running") {
    Stop-ScheduledTask -TaskName $TaskName
    $StopDeadline = (Get-Date).AddSeconds(20)
    while ((Get-ScheduledTask -TaskName $TaskName).State -eq "Running" -and (Get-Date) -lt $StopDeadline) {
        Start-Sleep -Milliseconds 500
    }
}
if (Test-TcpPort -TargetPort $Port) {
    throw "El puerto $Port esta ocupado. Ejecute .\scripts\portal.cmd stop o identifique el proceso antes de publicar."
}

$PowerShell = Join-Path $env:SystemRoot "System32\WindowsPowerShell\v1.0\powershell.exe"
$Arguments = @(
    "-NoProfile", "-NonInteractive", "-ExecutionPolicy Bypass",
    "-File `"$Runner`"", "-Port $Port", "-Threads $Threads", "-RuntimeRoot `"$RuntimeRoot`""
) -join " "
$Action = New-ScheduledTaskAction -Execute $PowerShell -Argument $Arguments -WorkingDirectory $ProjectRoot
$Trigger = New-ScheduledTaskTrigger -AtStartup
$Settings = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -RestartCount 999 `
    -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit (New-TimeSpan -Seconds 0) `
    -MultipleInstances IgnoreNew `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries

$PasswordSecure = Read-Host "Contrasena Windows de $ServiceAccount para registrar la tarea (no se mostrara)" -AsSecureString
$PasswordBstr = [IntPtr]::Zero
$PasswordPlain = $null
try {
    $PasswordBstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($PasswordSecure)
    $PasswordPlain = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($PasswordBstr)
    if ([string]::IsNullOrWhiteSpace($PasswordPlain)) { throw "La contrasena no puede estar vacia." }
    Register-ScheduledTask `
        -TaskName $TaskName `
        -Description "Portal de Comunicaciones GFAC en Waitress, puerto $Port" `
        -Action $Action `
        -Trigger $Trigger `
        -Settings $Settings `
        -User $ServiceAccount `
        -Password $PasswordPlain `
        -RunLevel Highest `
        -Force | Out-Null
}
catch {
    throw "No se pudo registrar $TaskName. Revise la contrasena y el permiso 'Iniciar sesion como trabajo por lotes'. $($_.Exception.Message)"
}
finally {
    if ($PasswordBstr -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($PasswordBstr) }
    $PasswordPlain = $null
    $PasswordSecure = $null
}

if (-not $SkipFirewallRule -and -not $Https) {
    $Rule = Get-NetFirewallRule -DisplayName $FirewallRuleName -ErrorAction SilentlyContinue
    if ($Rule) {
        $Rule | Set-NetFirewallRule -Direction Inbound -Action Allow -Enabled True -Profile Domain | Out-Null
        $Rule | Get-NetFirewallPortFilter | Set-NetFirewallPortFilter -Protocol TCP -LocalPort $Port | Out-Null
        $Rule | Get-NetFirewallAddressFilter | Set-NetFirewallAddressFilter -RemoteAddress $AllowedRemoteAddress | Out-Null
    }
    else {
        New-NetFirewallRule -DisplayName $FirewallRuleName -Group $RuntimeName -Direction Inbound -Action Allow `
            -Enabled True -Profile Domain -Protocol TCP -LocalPort $Port -RemoteAddress $AllowedRemoteAddress | Out-Null
    }
}

Start-ScheduledTask -TaskName $TaskName
$Deadline = (Get-Date).AddSeconds(90)
do {
    Start-Sleep -Seconds 2
    $Task = Get-ScheduledTask -TaskName $TaskName
    if ($Task.State -eq "Running" -and (Test-TcpPort -TargetPort $Port)) { break }
} while ((Get-Date) -lt $Deadline)

$Task = Get-ScheduledTask -TaskName $TaskName
if ($Task.State -ne "Running" -or -not (Test-TcpPort -TargetPort $Port)) {
    $TaskInfo = Get-ScheduledTaskInfo -TaskName $TaskName
    $LatestLog = Get-ChildItem $LogDirectory -Filter "portal-*.log" -ErrorAction SilentlyContinue |
        Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if ($LatestLog) { Get-Content $LatestLog.FullName -Tail 40 -Encoding UTF8 }
    throw "La tarea se registro, pero el puerto $Port no abrio. Estado: $($Task.State). Resultado: $($TaskInfo.LastTaskResult)."
}

try {
    $Response = Invoke-WebRequest -Uri "http://127.0.0.1:$Port/" -UseBasicParsing -TimeoutSec 10
    Write-Host "Respuesta local HTTP: $($Response.StatusCode)"
}
catch { Write-Warning "El puerto abrio, pero la comprobacion HTTP local fallo: $($_.Exception.Message)" }

Write-Host ""
Write-Host "Portal de Comunicaciones GFAC publicado correctamente."
Write-Host "URL: $Origin"
Write-Host "Tarea: $TaskName"
Write-Host "Puerto: $Port"
Write-Host "Logs: $LogDirectory"
Write-Host "Administracion: .\scripts\portal.cmd status"
if (-not $Https) {
    Write-Warning "HTTP interno no cifra credenciales. Solicite terminacion HTTPS en un proxy corporativo."
}
