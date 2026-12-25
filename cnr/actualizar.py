"""Self-update from the project's GitHub Releases: check, download, verify signature and hash, run."""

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
# RSA public key (modulus in hex, exponent 65537) of the maintainer, who alone holds the private
# one. It signs each installer's hash file.
CLAVE_PUBLICA = "AE54711AC65D4D1B7127F3121E2A9704E3494F7C9C1B9E5B928F39055C529890ABE18B0FC9C6BE713957801560E3B93641B4A7CEC259FD422ACFE4DFD9EF42F219BE822B16F7E1110B76E93D173019CE3D276DE66B2A94924082135E10B30545435D0264E8BAD0129CD10D6B05ED7701AB2E9DE9931B4802A592D0F36A507A42FB758A26839A5797C4EA5B4271C5283D7E6FAA2A481E4CEED74560BADD41764CB86ACBB5706D1DA006AEA43F939546FDAC1B46B7BD9961BC3C60B5ECA7CE52FEB0F175CCBE550F89C1DAE4813FCA8D3315FDD0BCBE29A6A2772C0BAEBC9A4DDA839773692E7A56981161D6798C0EC4642807F211444CD0279EA9FEE72443543E6B8604B45A90DE10B20D09B39D136716532BFB8591EAD07842B19612139AB82D978D5FCD42451E264AC67756DE13E28EB2795932F964DED342A577B792FFF3C8A8D16F6556C5B5F5D10161C4ED47945795B6D32BE6E59EA716258715232CC6030B7539EEA66AA3D9DD7FC46CB601CCB1AC2B91668FD028ED7F1E6335C23F4B1F"  # noqa: E501
ESPERA = 5  # seconds; a slow network must never hold the window


@dataclass(frozen=True)
class Novedad:
    version: str
    nombre: str
    url: str
    tamano: int
    url_hash: str
    url_firma: str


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
        m = INSTALADOR.match(nombre or "")
        # The signed name carries the version: an old installer cannot pass for a new release.
        if not m or version(m.group(1)) != version(etiqueta):
            continue
        hash_, firma = activos.get(f"{nombre}.sha256"), activos.get(f"{nombre}.sha256.firma")
        if hash_ and firma:
            return Novedad(etiqueta.lstrip("vV"), nombre, activo["browser_download_url"], int(activo["size"]),
                           hash_["browser_download_url"], firma["browser_download_url"])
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


def firma_valida(datos: bytes, firma: bytes, clave: str) -> bool:
    """Whether `firma` is the RSA PKCS#1 v1.5 SHA-256 signature of `datos` (openssl dgst -sign)."""
    if not clave:
        return False
    n = int(clave, 16)
    largo = (n.bit_length() + 7) // 8
    s = int.from_bytes(firma, "big")
    if len(firma) != largo or s >= n:
        return False
    # The whole block is rebuilt and compared, never parsed.
    resumen = bytes.fromhex("3031300d060960864801650304020105000420") + hashlib.sha256(datos).digest()
    bloque = b"\x00\x01" + b"\xff" * (largo - len(resumen) - 3) + b"\x00" + resumen
    return pow(s, 65537, n).to_bytes(largo, "big") == bloque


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
    lista = _leer(nueva.url_hash, 4096)
    if not firma_valida(lista, _leer(nueva.url_firma, 4096), CLAVE_PUBLICA):
        raise ValueError("La actualización no lleva la firma del autor de CNr.")
    esperado = hash_esperado(lista.decode("ascii", "replace"), nueva.nombre)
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
