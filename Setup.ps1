[CmdletBinding()]
param([switch]$Rust,[switch]$Browser)
$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    & .\Install.cmd --quiet
    if ($LASTEXITCODE -ne 0) {throw 'Offline setup failed'}
    if ($Rust) {
        & .\JobScout.cmd build
        if ($LASTEXITCODE -ne 0) {throw 'Rust build or parity checks failed'}
    }
    if ($Browser) {
        & .\.venv\Scripts\python.exe -m pip install -r requirements.txt
        if ($LASTEXITCODE -ne 0) {throw 'Playwright installation failed'}
        & .\.venv\Scripts\python.exe -m playwright install chromium
        if ($LASTEXITCODE -ne 0) {throw 'Chromium installation failed'}
    }
} finally {
    Pop-Location
}
