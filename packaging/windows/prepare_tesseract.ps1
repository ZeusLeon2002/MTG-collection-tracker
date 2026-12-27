$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$Url = "https://github.com/tesseract-ocr/tesseract/releases/download/5.5.3/tesseract-ocr-w64-setup-5.5.3.20260724.exe"
$Expected = "BEE9E3434BD94FD65387D9BE28CD467A41F61B1275383B55B0F59A1331270AE4"
$Temp = if ($env:RUNNER_TEMP) { $env:RUNNER_TEMP } else { [IO.Path]::GetTempPath() }
$Installer = Join-Path $Temp "tesseract-setup.exe"
Invoke-WebRequest -Uri $Url -OutFile $Installer
if ((Get-FileHash $Installer -Algorithm SHA256).Hash -ne $Expected) {
    throw "La suma SHA-256 de Tesseract no coincide."
}
$Process = Start-Process -FilePath $Installer -ArgumentList "/S" -Wait -PassThru
if ($Process.ExitCode -ne 0) { throw "Falló el instalador de Tesseract." }
$Source = Join-Path $env:ProgramFiles "Tesseract-OCR"
if (-not (Test-Path "$Source\tesseract.exe") -or -not (Test-Path "$Source\tessdata\eng.traineddata")) {
    throw "Faltan Tesseract o los datos de inglés."
}
$Destination = Join-Path $Root "release\vendor\tesseract"
if (Test-Path $Destination) { Remove-Item $Destination -Recurse -Force }
New-Item -ItemType Directory -Path $Destination -Force | Out-Null
Copy-Item "$Source\*" $Destination -Recurse -Force
Get-ChildItem $Destination -Filter "unins*" | Remove-Item -Force
Remove-Item $Installer -Force
