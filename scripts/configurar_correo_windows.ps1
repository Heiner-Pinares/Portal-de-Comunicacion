param(
    [string]$ServiceAccount = "$env:USERDOMAIN\$env:USERNAME"
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$SecretsDir = Join-Path $ProjectRoot "secrets"
$SecretPath = Join-Path $SecretsDir "correo_ssh_password.txt"

function Assert-Administrator {
    $Identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $Principal = [Security.Principal.WindowsPrincipal]::new($Identity)
    if (-not $Principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw "Abra PowerShell como administrador para preparar el secreto SSH."
    }
}

function Resolve-AccountSid([string]$AccountName) {
    if ([string]::IsNullOrWhiteSpace($AccountName) -or $AccountName -eq "DOMINIO\CuentaServicio") {
        throw "Indique una cuenta real, por ejemplo CLARO\C12345. Para usar la cuenta actual, omita -ServiceAccount."
    }
    try {
        $Account = [Security.Principal.NTAccount]::new($AccountName)
        return $Account.Translate([Security.Principal.SecurityIdentifier]).Value
    }
    catch {
        throw "Windows no reconoce la cuenta '$AccountName'. Ejecute 'whoami' y use exactamente ese valor, o cree primero la cuenta de servicio."
    }
}

Assert-Administrator
$ServiceSid = Resolve-AccountSid $ServiceAccount
$ServiceAcl = "*$ServiceSid"
New-Item -ItemType Directory -Force -Path $SecretsDir | Out-Null

# Protege primero la carpeta y cualquier secreto de un intento anterior. Asi la
# contrasena nunca se escribe en una ubicacion con permisos heredados amplios.
& icacls $SecretsDir /inheritance:r /grant:r "${ServiceAcl}:(OI)(CI)(RX)" "SYSTEM:(OI)(CI)(F)" "BUILTIN\Administrators:(OI)(CI)(F)" | Out-Null
if ($LASTEXITCODE -ne 0) { throw "No se pudieron restringir los permisos de $SecretsDir." }
if (Test-Path -LiteralPath $SecretPath -PathType Leaf) {
    & icacls $SecretPath /inheritance:r /grant:r "${ServiceAcl}:(R)" "SYSTEM:(F)" "BUILTIN\Administrators:(F)" | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "No se pudo proteger el secreto existente en $SecretPath." }
}

$Secure = Read-Host "Contrasena SSH del servidor de correo (no se mostrara)" -AsSecureString
$Bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($Secure)
try {
    $Plain = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($Bstr)
    if ([string]::IsNullOrWhiteSpace($Plain)) { throw "La contrasena SSH no puede estar vacia." }
    [IO.File]::WriteAllText($SecretPath, $Plain, [Text.UTF8Encoding]::new($false))
}
finally {
    if ($Bstr -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($Bstr) }
    $Plain = $null
}

& icacls $SecretPath /inheritance:r /grant:r "${ServiceAcl}:(R)" "SYSTEM:(F)" "BUILTIN\Administrators:(F)" | Out-Null
if ($LASTEXITCODE -ne 0) { throw "No se pudieron restringir los permisos de $SecretPath." }

Write-Host "Se creo el secreto SSH con lectura para $ServiceAccount ($ServiceSid). Su valor no fue mostrado."
Write-Host "Siguiente paso: ejecute scripts\preparar_identidad_correo_windows.ps1 con la huella aprobada por Infraestructura."
