param(
    [int]$MaxJobs = 5,
    [switch]$SkipScan,
    [switch]$SkipPipeline
)

$ErrorActionPreference = 'Continue'
$root = Split-Path $PSScriptRoot -Parent
$logDir = Join-Path $root 'logs'
$lock = Join-Path $root 'build\pipeline.lock'
New-Item -ItemType Directory -Force $logDir, (Split-Path $lock) | Out-Null
$log = Join-Path $logDir ("pipeline-{0:yyyy-MM-dd}.log" -f (Get-Date))
$env:PYTHONIOENCODING = 'utf-8'

function Write-Log([string]$msg) { "{0:s} {1}" -f (Get-Date), $msg | Add-Content -Path $log -Encoding UTF8 }

$claude = (Get-Command claude -ErrorAction SilentlyContinue).Source
if (-not $claude) {
    $fallback = Join-Path $env:USERPROFILE '.local\bin\claude.exe'
    if (Test-Path $fallback) { $claude = $fallback }
}

if (Test-Path $lock) {
    $old = Get-Content $lock -ErrorAction SilentlyContinue
    if ($old -and (Get-Process -Id $old -ErrorAction SilentlyContinue)) {
        Write-Log "another run (pid $old) is still going; skipping this run"
        exit 0
    }
}
$PID | Set-Content $lock

try {
    Write-Log "=== run start (max $MaxJobs jobs)"
    Push-Location $root

    if (-not $SkipScan) {
        Write-Log "scan: scripts\scan_jobs.py"
        & python 'scripts\scan_jobs.py' 2>&1 | ForEach-Object { Write-Log "scan: $_" }
    }

    Write-Log "fetch: scripts\fetch_jobs.py run"
    & python 'scripts\fetch_jobs.py' run 2>&1 | ForEach-Object { Write-Log "fetch: $_" }

    if (-not $SkipPipeline) {
        if (-not $claude) { Write-Log "ERROR: claude CLI not found (install Claude Code, see README)"; exit 1 }
        Write-Log "pipeline: claude -p /process-jobs $MaxJobs"
        & $claude -p "/process-jobs $MaxJobs" --model sonnet --permission-mode acceptEdits --output-format text 2>&1 | ForEach-Object { Write-Log "claude: $_" }
        Write-Log "pipeline finished (exit $LASTEXITCODE)"
    }

    & python 'scripts\jobs_page.py' 2>&1 | ForEach-Object { Write-Log "jobs page: $_" }
    Pop-Location
    Write-Log "=== run end"
}
finally {
    Remove-Item $lock -ErrorAction SilentlyContinue
}
