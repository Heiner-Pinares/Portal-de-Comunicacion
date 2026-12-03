param(
    [string]$ServiceAccount = "$env:USERDOMAIN\$env:USERNAME",
    [string]$SshHost = $env:CORREO_SSH_HOST,
    [int]$SshPort = $(if ($env:CORREO_SSH_PORT) { [int]$env:CORREO_SSH_PORT } else { 22 }),
    [Parameter(Mandatory = $true)]
    [string]$ExpectedFingerprint
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$SecretsDir = Join-Path $ProjectRoot "secrets"
$KnownHostsPath = Join-Path $SecretsDir "correo_known_hosts"
$TempPath = Join-Path $env:TEMP ("correo_known_hosts_" + [guid]::NewGuid().ToString("N"))
$ScanOutputPath = "$TempPath.stdout"
$ScanErrorPath = "$TempPath.stderr"

function Assert-Administrator {
    $Identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $Principal = [Security.Principal.WindowsPrincipal]::new($Identity)
    if (-not $Principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw "Abra PowerShell como administrador para preparar la identidad SSH."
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
        throw "Windows no reconoce la cuenta '$AccountName'. Ejecute 'whoami' y use exactamente ese valor."
    }
}

Assert-Administrator
$ServiceSid = Resolve-AccountSid $ServiceAccount
$ServiceAcl = "*$ServiceSid"
if ([string]::IsNullOrWhiteSpace($SshHost)) { throw "Indique -SshHost o configure CORREO_SSH_HOST." }
if ($ExpectedFingerprint -notmatch '^SHA256:[A-Za-z0-9+/]+={0,2}$') {
    throw "La huella debe tener formato SHA256:... y provenir de Infraestructura."
}
if (-not (Get-Command ssh-keyscan.exe -ErrorAction SilentlyContinue)) { throw "No se encontro ssh-keyscan.exe. Instale OpenSSH Client en Windows Server." }
if (-not (Get-Command ssh-keygen.exe -ErrorAction SilentlyContinue)) { throw "No se encontro ssh-keygen.exe. Instale OpenSSH Client en Windows Server." }

try {
    # Windows PowerShell 5.1 convierte el banner normal de ssh-keyscan, escrito
    # por stderr, en NativeCommandError cuando ErrorActionPreference es Stop.
    # Start-Process permite separar ambos flujos sin ocultar el codigo de salida.
    $ScanProcess = Start-Process -FilePath "ssh-keyscan.exe" `
        -ArgumentList @("-T", "10", "-p", "$SshPort", "$SshHost") `
        -NoNewWindow -Wait -PassThru `
        -RedirectStandardOutput $ScanOutputPath `
        -RedirectStandardError $ScanErrorPath
    $Keys = @(Get-Content -LiteralPath $ScanOutputPath -ErrorAction SilentlyContinue | Where-Object { -not [string]::IsNullOrWhiteSpace($_) })
    if ($ScanProcess.ExitCode -ne 0 -or $Keys.Count -eq 0) { throw "No se pudo obtener la clave publica de ${SshHost}:$SshPort." }
    [IO.File]::WriteAllLines($TempPath, [string[]]$Keys, [Text.UTF8Encoding]::new($false))
    $Fingerprints = & ssh-keygen.exe -lf $TempPath -E sha256
    if ($LASTEXITCODE -ne 0) { throw "No se pudo calcular la huella de la identidad obtenida." }
    $Coincide = $Fingerprints | Where-Object { $_ -match [regex]::Escape($ExpectedFingerprint) }
    if (-not $Coincide) {
        throw "La clave presentada por el servidor no coincide con la huella aprobada. No se modifico known_hosts."
    }

    New-Item -ItemType Directory -Force -Path $SecretsDir | Out-Null
    [IO.File]::WriteAllLines($KnownHostsPath, [string[]]$Keys, [Text.UTF8Encoding]::new($false))
    & icacls $KnownHostsPath /inheritance:r /grant:r "${ServiceAcl}:(R)" "SYSTEM:(F)" "BUILTIN\Administrators:(F)" | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "No se pudieron restringir los permisos de $KnownHostsPath." }
    Write-Host "Identidad SSH verificada y guardada para $ServiceAccount ($ServiceSid)."
    Write-Host "Huella confirmada: $ExpectedFingerprint"
}
finally {
    Remove-Item -LiteralPath $TempPath, $ScanOutputPath, $ScanErrorPath -Force -ErrorAction SilentlyContinue
}
