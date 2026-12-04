param(
    [ValidateRange(1, 65535)]
    [int]$Port = 8007,
    [ValidateRange(4, 128)]
    [int]$Threads = 8,
    [string]$RuntimeRoot = "$env:ProgramData\PortalComunicacionesGFAC"
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$Waitress = Join-Path $ProjectRoot ".venv\Scripts\waitress-serve.exe"
$ConfigPath = Join-Path $RuntimeRoot "config\portal_environment.json"
$LogDirectory = Join-Path $RuntimeRoot "logs"

New-Item -ItemType Directory -Force -Path $LogDirectory | Out-Null
$LogPath = Join-Path $LogDirectory ("portal-{0}-{1}.log" -f (Get-Date -Format "yyyyMMdd-HHmmss"), $PID)

Get-ChildItem $LogDirectory -Filter "portal-*.log" -ErrorAction SilentlyContinue |
    Where-Object LastWriteTime -lt (Get-Date).AddDays(-30) |
    Remove-Item -Force -ErrorAction SilentlyContinue
Get-ChildItem $LogDirectory -Filter "portal-*.log" -ErrorAction SilentlyContinue |
    Sort-Object LastWriteTime -Descending |
    Select-Object -Skip 50 |
    Remove-Item -Force -ErrorAction SilentlyContinue

function Write-PortalLog {
    param([string]$Message)
    $Line = "{0} {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $Message
    [IO.File]::AppendAllText($LogPath, "$Line`r`n", [Text.UTF8Encoding]::new($false))
}

try {
    if (-not (Test-Path -LiteralPath $Waitress -PathType Leaf)) {
        throw "No existe $Waitress. Instale requirements.txt en .venv."
    }
    if (-not (Test-Path -LiteralPath $ConfigPath -PathType Leaf)) {
        throw "No existe $ConfigPath. Ejecute publicar_portal_windows.ps1."
    }
    $Config = Get-Content -LiteralPath $ConfigPath -Raw -Encoding UTF8 | ConvertFrom-Json
    foreach ($Property in $Config.PSObject.Properties) {
        [Environment]::SetEnvironmentVariable($Property.Name, [string]$Property.Value, "Process")
    }
    if (-not (Test-Path -LiteralPath $env:DJANGO_SECRET_KEY_FILE -PathType Leaf)) {
        throw "No existe el archivo protegido de DJANGO_SECRET_KEY."
    }
    $env:PYTHONUNBUFFERED = "1"
    $env:PYTHONUTF8 = "1"
    $env:PYTHONIOENCODING = "utf-8"

    Set-Location $ProjectRoot
    Write-PortalLog "Inicio de Waitress en 0.0.0.0:${Port}, ${Threads} hilos, WSGI portal_gfac.wsgi:application."
    $PreviousPreference = $ErrorActionPreference
    try {
        $ErrorActionPreference = "Continue"
        & $Waitress "--listen=0.0.0.0:$Port" "--threads=$Threads" "portal_gfac.wsgi:application" 2>&1 |
            ForEach-Object {
                [IO.File]::AppendAllText($LogPath, "$_`r`n", [Text.UTF8Encoding]::new($false))
            }
        $ExitCode = $LASTEXITCODE
    }
    finally { $ErrorActionPreference = $PreviousPreference }
    Write-PortalLog "Waitress termino con codigo $ExitCode. La tarea aplicara la espera de reinicio configurada."
    exit $ExitCode
}
catch {
    Write-PortalLog ("ERROR: " + $_.Exception.Message)
    throw
}
