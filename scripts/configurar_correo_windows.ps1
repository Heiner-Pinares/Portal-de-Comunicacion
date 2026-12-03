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

Assert-Administrator
New-Item -ItemType Directory -Force -Path $SecretsDir | Out-Null
$Secure = Read-Host "Contraseña SSH del servidor de correo (no se mostrará)" -AsSecureString
$Bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($Secure)
try {
    $Plain = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($Bstr)
    if ([string]::IsNullOrWhiteSpace($Plain)) { throw "La contraseña SSH no puede estar vacía." }
    [IO.File]::WriteAllText($SecretPath, $Plain, [Text.UTF8Encoding]::new($false))
}
finally {
    if ($Bstr -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($Bstr) }
    $Plain = $null
}

& icacls $SecretsDir /inheritance:r /grant:r "${ServiceAccount}:(OI)(CI)(RX)" "SYSTEM:(OI)(CI)(F)" "BUILTIN\Administrators:(OI)(CI)(F)" | Out-Null
if ($LASTEXITCODE -ne 0) { throw "No se pudieron restringir los permisos de $SecretsDir." }
& icacls $SecretPath /inheritance:r /grant:r "${ServiceAccount}:(R)" "SYSTEM:(F)" "BUILTIN\Administrators:(F)" | Out-Null
if ($LASTEXITCODE -ne 0) { throw "No se pudieron restringir los permisos de $SecretPath." }

Write-Host "Se creó el secreto SSH con lectura para $ServiceAccount. Su valor no fue mostrado."
Write-Host "Siguiente paso: ejecute scripts\preparar_identidad_correo_windows.ps1 con la huella aprobada por Infraestructura."
