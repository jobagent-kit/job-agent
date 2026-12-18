param(
    [string]$OpenclawHome = (Join-Path $env:USERPROFILE '.openclaw')
)

$ErrorActionPreference = 'Stop'
$src = Join-Path $PSScriptRoot 'job-search'
$dest = Join-Path $OpenclawHome 'workspace\skills\job-search'
New-Item -ItemType Directory -Force (Join-Path $dest 'scanner') | Out-Null

Copy-Item (Join-Path $src 'SKILL.md') $dest -Force
foreach ($f in 'scan.py', 'discover.py') {
    Copy-Item (Join-Path $src "scanner\$f") (Join-Path $dest 'scanner') -Force
}
foreach ($f in 'config.toml', 'companies.csv') {
    $target = Join-Path $dest "scanner\$f"
    if (Test-Path $target) { Write-Host "kept your existing $f" }
    else { Copy-Item (Join-Path $src "scanner\$f") $target }
}

Write-Host "Installed the job-search skill to $dest"
Write-Host "Edit your search settings in: $(Join-Path $dest 'scanner\config.toml')"
