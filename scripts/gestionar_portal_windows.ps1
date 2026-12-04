param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("start", "stop", "restart", "status", "logs")]
    [string]$Action,
    [string]$TaskName = "PortalComunicacionesGFAC-Inicio",
    [ValidateRange(1, 65535)]
    [int]$Port = 8007,
    [string]$RuntimeRoot = "$env:ProgramData\PortalComunicacionesGFAC"
)

$ErrorActionPreference = "Stop"
$LogDirectory = Join-Path $RuntimeRoot "logs"

function Get-PortalTask {
    $Task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    if (-not $Task) {
        throw "No existe la tarea $TaskName. Ejecute publicar_portal_windows.ps1 como administrador."
    }
    return $Task
}

function Get-Listener {
    return Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
        Select-Object -First 1
}

function Wait-TaskStopped {
    $Deadline = (Get-Date).AddSeconds(20)
    do {
        Start-Sleep -Milliseconds 500
        $State = (Get-ScheduledTask -TaskName $TaskName).State
    } while ($State -eq "Running" -and (Get-Date) -lt $Deadline)
    if ($State -eq "Running") { throw "La tarea no se detuvo dentro de 20 segundos." }
}

function Stop-Portal {
    $Task = Get-PortalTask
    if ($Task.State -eq "Running") {
        Stop-ScheduledTask -TaskName $TaskName
        Wait-TaskStopped
    }
    $Listener = Get-Listener
    if ($Listener) {
        $Process = Get-CimInstance Win32_Process -Filter "ProcessId=$($Listener.OwningProcess)" -ErrorAction SilentlyContinue
        $ExpectedRoot = Split-Path -Parent $PSScriptRoot
        if ($Process -and $Process.CommandLine -like "*$ExpectedRoot*") {
            Stop-Process -Id $Listener.OwningProcess -Force
        }
        else {
            throw "El puerto $Port sigue ocupado por un proceso ajeno al portal; no fue detenido."
        }
    }
}

switch ($Action) {
    "start" {
        $Task = Get-PortalTask
        if ($Task.State -ne "Running") { Start-ScheduledTask -TaskName $TaskName }
        Write-Host "Inicio solicitado para $TaskName."
    }
    "stop" {
        Stop-Portal
        Write-Host "$TaskName esta detenido y no volvera a iniciar hasta ejecutar portal.cmd start."
    }
    "restart" {
        Stop-Portal
        Start-ScheduledTask -TaskName $TaskName
        Write-Host "Reinicio solicitado para $TaskName."
    }
    "status" {
        $Task = Get-PortalTask
        $Info = Get-ScheduledTaskInfo -TaskName $TaskName
        $Listener = Get-Listener
        $PortState = if ($Listener) { "abierto" } else { "cerrado" }
        $PidText = if ($Listener) { [string]$Listener.OwningProcess } else { "no disponible" }
        $ResultDescription = switch ($Info.LastTaskResult) {
            0 { "0 (ultima ejecucion finalizo correctamente)" }
            267009 { "267009 (la tarea continua en ejecucion)" }
            default { "$($Info.LastTaskResult) (revise portal.cmd logs)" }
        }
        Write-Host "Tarea: $TaskName"
        Write-Host "Estado: $($Task.State)"
        Write-Host "Ultimo inicio: $($Info.LastRunTime)"
        Write-Host "Ultimo resultado: $ResultDescription"
        Write-Host "Puerto configurado: $Port ($PortState)"
        Write-Host "PID: $PidText"
        Write-Host "Logs: $LogDirectory"
    }
    "logs" {
        Get-PortalTask | Out-Null
        $LatestLog = Get-ChildItem $LogDirectory -Filter "portal-*.log" -ErrorAction SilentlyContinue |
            Sort-Object LastWriteTime -Descending | Select-Object -First 1
        if (-not $LatestLog) { throw "Todavia no existe un log en $LogDirectory." }
        Write-Host "Log: $($LatestLog.FullName)"
        Get-Content $LatestLog.FullName -Tail 150 -Encoding UTF8
    }
}
