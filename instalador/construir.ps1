# Builds dist\CNr\CNr.exe (PyInstaller) and, if Inno Setup is installed, CNr-instalador.exe.
# Run from the repository root on a Windows machine with Python 3.11+.
$ErrorActionPreference = 'Stop'
python -m venv .venv
.\.venv\Scripts\python -m pip install --quiet -e ".[dev]"
.\.venv\Scripts\python -m pytest -q
.\.venv\Scripts\pyinstaller --noconfirm --windowed --name CNr --icon instalador\cnr.ico --add-data "instalador\cnr.ico;." --add-data "config.ejemplo.toml;." --paths . instalador\lanzador.py
$iscc = Get-Command iscc -ErrorAction SilentlyContinue
if ($iscc) { & $iscc.Source instalador\cnr.iss } else { Write-Warning 'Inno Setup (iscc) no está instalado: solo se ha generado dist\CNr.' }
