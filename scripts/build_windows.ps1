$ErrorActionPreference = "Stop"

$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Python = Join-Path $ProjectRoot ".venv\Scripts\python.exe"

if (-not (Test-Path $Python)) {
    throw "No se encontró el entorno .venv. Créalo e instala requirements-build.txt primero."
}

$IconPath = Join-Path $ProjectRoot "assets\app_icon.ico"
$AssetsData = "{0};assets" -f (Join-Path $ProjectRoot "assets")
$EntryPoint = Join-Path $ProjectRoot "src\main.py"

Push-Location $ProjectRoot
try {
    & $Python -m PyInstaller `
        --noconfirm `
        --clean `
        --onefile `
        --windowed `
        --name "MTG Collection Tracker" `
        --icon $IconPath `
        --add-data $AssetsData `
        $EntryPoint

    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller terminó con código $LASTEXITCODE."
    }
}
finally {
    Pop-Location
}
