# Builds dist\CNr\CNr.exe (PyInstaller) and, if Inno Setup is installed, CNr-instalador.exe.
# Run from the repository root on a Windows machine with Python 3.11+.
$ErrorActionPreference = 'Stop'
python -m venv .venv
# Exact versions and hashes, so the same commit always builds from the same packages.
.\.venv\Scripts\python -m pip install --quiet --require-hashes -r instalador\requirements.txt
if ($LASTEXITCODE -ne 0) { throw "No se han podido instalar las dependencias." }
.\.venv\Scripts\python -m pytest -q
if ($LASTEXITCODE -ne 0) { throw "Fallan los tests." }
.\.venv\Scripts\pyinstaller --noconfirm --windowed --name CNr --icon instalador\cnr.ico --add-data "instalador\cnr.ico;." --add-data "config.ejemplo.toml;." --paths . instalador\lanzador.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller ha fallado ($LASTEXITCODE)." }
# The installer carries the package version, so one number names the exe, the installer and the tag.
$version = (.\.venv\Scripts\python -c "import cnr; print(cnr.__version__)").Trim()
$iscc = (Get-Command iscc -ErrorAction SilentlyContinue).Source
if (-not $iscc) { $iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1 }
if ($iscc) {
    & $iscc "/DVersion=$version" instalador\cnr.iss
    if ($LASTEXITCODE -ne 0) { throw "Inno Setup ha fallado ($LASTEXITCODE)." }
} else { Write-Warning 'Inno Setup (iscc) no está instalado: solo se ha generado dist\CNr.' }
