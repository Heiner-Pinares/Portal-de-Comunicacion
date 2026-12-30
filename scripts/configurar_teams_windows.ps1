param(
    [Parameter(Mandatory = $true)]
    [ValidateRange(1, 2147483647)]
    [int]$GrupoId,
    [Parameter(Mandatory = $true)]
    [ValidateLength(1, 100)]
    [string]$Destino,
    [ValidateSet("tarjeta", "original")]
    [string]$Modo = "tarjeta"
)

$ErrorActionPreference = "Stop"
$Identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$Principal = [Security.Principal.WindowsPrincipal]::new($Identity)
if (-not $Principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw "Abra PowerShell como administrador para guardar el webhook."
}

# Reutiliza la carpeta protegida que ya usa la tarea publicada.
$SecretsDir = Join-Path $env:ProgramData "PortalComunicacionesGFAC\secrets"
if (-not (Test-Path -LiteralPath $SecretsDir -PathType Container)) {
    throw "No existe la carpeta protegida de la publicacion en $SecretsDir."
}
$Destino = $Destino.Trim()
if (-not $Destino) { throw "Indique el nombre del canal o chat." }

$Target = Join-Path $SecretsDir "teams_grupo_${GrupoId}.json"
$Temp = Join-Path $SecretsDir ("teams-" + [guid]::NewGuid().ToString("N") + ".tmp")
$Secure = Read-Host "URL firmada del flujo de Teams (no se mostrara)" -AsSecureString
$Bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($Secure)
try {
    $Url = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($Bstr).Trim()
    $Uri = $null
    if (-not [Uri]::TryCreate($Url, [UriKind]::Absolute, [ref]$Uri) -or $Uri.Scheme -ne "https" -or
        -not $Uri.Host -or $Uri.UserInfo -or $Uri.Fragment -or $Url -match '\s' -or
        $Uri.Query -cnotmatch '[?&]sig=[^&]+') {
        throw "Pegue la URL HTTPS firmada que entrega el flujo al guardarlo."
    }
    $Json = @{ destino = $Destino; url = $Url; modo = $Modo.ToLowerInvariant() } | ConvertTo-Json -Compress
    [IO.File]::WriteAllText($Temp, $Json, [Text.UTF8Encoding]::new($false))
    if (Test-Path -LiteralPath $Target -PathType Leaf) {
        [IO.File]::Replace($Temp, $Target, [NullString]::Value)
    }
    else {
        [IO.File]::Move($Temp, $Target)
    }
}
finally {
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($Bstr)
    $Url = $null
    $Uri = $null
    $Json = $null
    if (Test-Path -LiteralPath $Temp) { Remove-Item -LiteralPath $Temp -Force }
}

Write-Host "Teams configurado para el grupo $GrupoId en '$Destino' con modo '$Modo'."
