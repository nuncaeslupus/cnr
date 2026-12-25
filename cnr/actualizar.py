"""Self-update from the project's GitHub Releases: check, download, verify the SHA-256, run."""

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request
from dataclasses import dataclass
from pathlib import Path

# The project's own release feed: the same for every pharmacy, so a constant is safe.
URL_ULTIMA = "https://api.github.com/repos/nuncaeslupus/cnr/releases/latest"
INSTALADOR = re.compile(r"^CNr-instalador-(\d+(?:\.\d+)*)\.exe$")
ESPERA = 5  # seconds; a slow network must never hold the window


@dataclass(frozen=True)
class Novedad:
    version: str
    nombre: str
    url: str
    tamano: int
    url_hash: str


def version(texto: str) -> tuple[int, ...]:
    """'v2.10.0' -> (2, 10, 0); anything unparsable compares lowest."""
    partes = texto.strip().lstrip("vV").split(".")
    return tuple(int(p) for p in partes) if all(p.isdigit() for p in partes) else ()


def novedad(datos: dict, actual: str) -> Novedad | None:
    """The installer of a release newer than `actual`, if the release carries one and its hash."""
    etiqueta = str(datos.get("tag_name", ""))
    if not version(etiqueta) or version(etiqueta) <= version(actual):
        return None
    activos = {a.get("name"): a for a in datos.get("assets", [])}
    for nombre, activo in activos.items():
        if nombre and INSTALADOR.match(nombre) and f"{nombre}.sha256" in activos:
            return Novedad(etiqueta.lstrip("vV"), nombre, activo["browser_download_url"],
                           int(activo["size"]), activos[f"{nombre}.sha256"]["browser_download_url"])
    return None


def _leer(url: str, limite: int | None = None) -> bytes:
    peticion = urllib.request.Request(url, headers={"User-Agent": "CNr",
                                                    "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(peticion, timeout=ESPERA) as r:
        return r.read() if limite is None else r.read(limite + 1)


def buscar(actual: str) -> Novedad | None:
    """Ask GitHub for the latest release; None on any failure (no network is not an error)."""
    try:
        return novedad(json.loads(_leer(URL_ULTIMA)), actual)
    except Exception:
        return None


def hash_esperado(texto: str, nombre: str) -> str:
    """The hex SHA-256 from a 'hash  filename' line naming `nombre`."""
    for linea in texto.splitlines():
        campos = linea.split()
        if len(campos) == 2 and campos[1].lstrip("*") == nombre and re.fullmatch(r"[0-9a-fA-F]{64}", campos[0]):
            return campos[0].lower()
    raise ValueError("El fichero de comprobación no corresponde al instalador.")


def verificar(datos: bytes, nueva: Novedad, esperado: str) -> None:
    if len(datos) != nueva.tamano:
        raise ValueError("El instalador descargado no tiene el tamaño esperado.")
    if hashlib.sha256(datos).hexdigest() != esperado:
        raise ValueError("El instalador descargado no coincide con el publicado.")


def descargar(nueva: Novedad) -> Path:
    """Download and verify the installer into a fresh temporary folder."""
    esperado = hash_esperado(_leer(nueva.url_hash, 4096).decode("ascii", "replace"), nueva.nombre)
    datos = _leer(nueva.url, nueva.tamano)
    verificar(datos, nueva, esperado)
    ruta = Path(tempfile.mkdtemp(prefix="cnr-")) / nueva.nombre
    ruta.write_bytes(datos)
    return ruta


def orden_instalar(ruta: Path, programa: str) -> str:
    """The cmd.exe line that updates once CNr has closed.

    It outlives CNr: it waits for the installer, opens CNr again if that failed (for example, the
    user said no to the Windows prompt; a finished installer already reopens it) and deletes the
    download.
    """
    return (f'cmd.exe /d /s /c "start "" /wait "{ruta}" /SILENT /CLOSEAPPLICATIONS /SP- /NOCANCEL'
            f' & (if errorlevel 1 start "" "{programa}") & rd /s /q "{ruta.parent}""')


def instalar(ruta: Path) -> None:
    """Start the installer silently; it upgrades in place and reopens CNr."""
    # A PyInstaller program opened from another copy of itself needs this to start clean.
    entorno = os.environ | {"PYINSTALLER_RESET_ENVIRONMENT": "1"}
    subprocess.Popen(orden_instalar(ruta, sys.executable), env=entorno, cwd=tempfile.gettempdir(),
                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), close_fds=True)


def disponible() -> bool:
    """Only the installed exe updates itself; a source checkout never does."""
    return bool(getattr(sys, "frozen", False))
