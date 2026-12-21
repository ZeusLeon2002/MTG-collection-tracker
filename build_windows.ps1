$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$Python = Join-Path $ProjectRoot ".venv\Scripts\python.exe"

if (-not (Test-Path $Python)) {
    throw "No se encontró el entorno .venv. Créalo e instala requirements-build.txt primero."
}

$IconPath = Join-Path $ProjectRoot "assets\app_icon.ico"
$IconPngPath = Join-Path $ProjectRoot "assets\app_icon.png"
$IconData = "{0};assets" -f $IconPngPath
$IconIcoData = "{0};assets" -f $IconPath
$EntryPoint = Join-Path $ProjectRoot "main.py"

Push-Location $ProjectRoot
try {
    & $Python -m PyInstaller `
        --noconfirm `
        --clean `
        --onefile `
        --windowed `
        --name "MTG Collection Tracker" `
        --icon $IconPath `
        --add-data $IconData `
        --add-data $IconIcoData `
        $EntryPoint

    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller terminó con código $LASTEXITCODE."
    }
}
finally {
    Pop-Location
}