<#
.SYNOPSIS
    Starts the Antigravity CAD Onshape-style background save-watcher for any SolidCraft CAD folder.
.EXAMPLE
    .\scripts\watch_cad.ps1 -Path "c:\Code\Microscope\cad"
    .\scripts\watch_cad.ps1 -Path "c:\Code\MyProject\cad" -Background
#>
param(
    [Parameter(Mandatory = $true)]
    [string]$Path,
    [double]$Interval = 1.5,
    [switch]$Recursive,
    [switch]$Background
)

$RepoRoot = Split-Path -Parent $PSScriptRoot
$PyCandidates = @(
    (Join-Path $RepoRoot ".venv\Scripts\python.exe"),
    "C:\Code\Microscope\tools\onshape-mcp\.venv\Scripts\python.exe",
    "python"
)
$Python = $PyCandidates | Where-Object { $_ -eq "python" -or (Test-Path $_) } | Select-Object -First 1

$ArgsList = @("-m", "antigravity_cad.collab", "watch", $Path, "--interval", "$Interval")
if ($Recursive) { $ArgsList += "--recursive" }

$env:PYTHONPATH = if ($env:PYTHONPATH) { "$RepoRoot;$env:PYTHONPATH" } else { $RepoRoot }

if ($Background) {
    $LogFile = Join-Path (Resolve-Path $Path) ".sc_history\watcher.log"
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $LogFile) | Out-Null
    $proc = Start-Process -FilePath $Python -ArgumentList $ArgsList -WindowStyle Hidden -RedirectStandardOutput $LogFile -RedirectStandardError ($LogFile + ".err") -PassThru
    Write-Host "[Antigravity CAD] Background save-watcher started (PID $($proc.Id)) on $Path"
    Write-Host "  Log : $LogFile"
    Write-Host "  Stop: Stop-Process -Id $($proc.Id)"
} else {
    & $Python @ArgsList
}
