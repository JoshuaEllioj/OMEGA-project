$ErrorActionPreference = "Stop"
$ProjectRoot = Resolve-Path (Join-Path $PSScriptRoot "..\..")
$Python = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$Output = Join-Path $ProjectRoot "apps\desktop\src-tauri\binaries"

if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {
    throw "Run the local build-environment setup before packaging the core."
}

New-Item -ItemType Directory -Path $Output -Force | Out-Null
& $Python -s -m PyInstaller `
    --noconfirm `
    --clean `
    --onefile `
    --name "omega-core-x86_64-pc-windows-msvc" `
    --distpath $Output `
    --workpath (Join-Path $ProjectRoot "build\pyinstaller") `
    --specpath (Join-Path $ProjectRoot "build") `
    --paths $ProjectRoot `
    --collect-all playwright `
    --collect-all pypdf `
    --collect-all openpyxl `
    (Join-Path $ProjectRoot "omega_core.py")

if ($LASTEXITCODE -ne 0) {
    throw "Sidecar packaging failed."
}
