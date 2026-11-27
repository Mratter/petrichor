[CmdletBinding()]
param([ValidateRange(1,15)][int]$Depth = 4)
$ErrorActionPreference = 'Stop'
Push-Location (Join-Path $PSScriptRoot '..')
try {
    $cargo = Get-Command cargo.exe -ErrorAction SilentlyContinue
    if (!$cargo) { $cargo = Get-Item "$env:USERPROFILE/.cargo/bin/cargo.exe" }
    $cargoPath = if ($cargo -is [System.IO.FileInfo]) { $cargo.FullName } else { $cargo.Source }
    & $cargoPath build --locked --offline --release -j 1
    if ($LASTEXITCODE) { throw 'Release build failed' }
    & $cargoPath test --locked --offline -j 1 -- --test-threads=1
    if ($LASTEXITCODE) { throw 'Rust tests failed' }
    python -B scripts/check.py $Depth
    if ($LASTEXITCODE) { throw 'Results check failed' }
} finally { Pop-Location }
