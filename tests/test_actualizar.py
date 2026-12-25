import base64
import hashlib
import shutil
import subprocess
import sys
import time

import pytest

from cnr import actualizar
from cnr.actualizar import Novedad, firma_valida, hash_esperado, novedad, orden_instalar, verificar, version


def _release(tag, nombres):
    nombres = [*nombres, *(f"{n}.firma" for n in nombres if n.endswith(".sha256"))]
    return {"tag_name": tag, "assets": [
        {"name": n, "browser_download_url": f"https://x/{n}", "size": 10} for n in nombres]}


@pytest.mark.parametrize("a, b", [("2.0.0", "2.1.0"), ("v2.9.0", "v2.10.0"), ("2.0", "2.0.1"),
                                  ("1.9.9", "v2.0.0"),
                                  ("0.2.0", "v0.10.0"), ("0.9.9", "0.10")])
def test_versions_compare_numerically(a, b):
    assert version(a) < version(b)


def test_unparsable_version_is_never_newer():
    assert novedad(_release("ultima", ["CNr-instalador-9.exe", "CNr-instalador-9.exe.sha256"]),
                   "2.0.0") is None


def test_newer_release_with_installer_and_hash_is_offered():
    n = novedad(_release("v2.1.0", ["CNr-instalador-2.1.0.exe", "CNr-instalador-2.1.0.exe.sha256"]),
                "2.0.0")
    assert n and n.version == "2.1.0" and n.url_hash.endswith(".sha256")


@pytest.mark.parametrize("tag, nombres", [
    ("v2.0.0", ["CNr-instalador-2.0.0.exe", "CNr-instalador-2.0.0.exe.sha256"]),  # same version
    ("v1.0.0", ["CNr-instalador-1.0.0.exe", "CNr-instalador-1.0.0.exe.sha256"]),  # older
    ("v2.1.0", ["CNr-instalador-2.1.0.exe"]),                                     # no hash
    ("v2.1.0", ["otro.exe", "otro.exe.sha256"]),                                  # no installer
])
def test_nothing_offered_without_a_newer_verifiable_installer(tag, nombres):
    assert novedad(_release(tag, nombres), "2.0.0") is None


def test_hash_line_must_name_the_installer():
    h = "a" * 64
    assert hash_esperado(f"{h}  CNr-instalador-2.1.0.exe\n", "CNr-instalador-2.1.0.exe") == h
    with pytest.raises(ValueError):
        hash_esperado(f"{h}  otro.exe\n", "CNr-instalador-2.1.0.exe")


def test_download_is_checked_against_size_and_hash():
    datos = b"0123456789"
    n = Novedad("2.1.0", "CNr-instalador-2.1.0.exe", "u", len(datos), "h", "f")
    verificar(datos, n, hashlib.sha256(datos).hexdigest())
    with pytest.raises(ValueError):
        verificar(datos, n, hashlib.sha256(b"otra cosa").hexdigest())
    with pytest.raises(ValueError):
        verificar(datos + b"x", n, hashlib.sha256(datos + b"x").hexdigest())


def test_fixed_name_copy_is_never_taken_for_the_versioned_installer():
    n = novedad(_release("v0.3.0", ["CNr-instalador.exe", "CNr-instalador-0.3.0.exe",
                                    "CNr-instalador-0.3.0.exe.sha256"]), "0.2.0")
    assert n and n.nombre == "CNr-instalador-0.3.0.exe"
    assert novedad(_release("v0.3.0", ["CNr-instalador.exe"]), "0.2.0") is None


@pytest.mark.skipif(sys.platform != "win32", reason="cmd.exe")
@pytest.mark.parametrize("falla", [True, False])
def test_a_failed_update_reopens_the_program_and_always_deletes_the_download(tmp_path, falla):
    descarga = tmp_path / "des carga"
    descarga.mkdir()
    # Both ignore or reject the installer's options: where.exe fails, rundll32.exe returns 0.
    origen = shutil.which("where.exe" if falla else "rundll32.exe")
    instalador = descarga / "CNr-instalador-9.exe"
    shutil.copyfile(origen, instalador)
    marca = tmp_path / "abierto.txt"
    programa = tmp_path / "CNr prueba.cmd"
    programa.write_text(f'@echo x> "{marca}"\n@exit\n', encoding="ascii")
    subprocess.run(orden_instalar(instalador, str(programa)), timeout=60, check=False)
    for _ in range(50):
        if marca.exists() or not falla:
            break
        time.sleep(0.2)
    assert marca.exists() == falla
    assert not descarga.exists()


# Made once with openssl, as the release job does, and a key that no longer exists.
CLAVE = (
    "BFD353860D57DDC9F4FA30FDD0F69E204769EC2C538F4940AFBB53A47A004729D3E999DFBE8B17540B0F7D257549A361"
    "9D2B8426A6780AB216570687639564D834EFDE5EA3654544D8C65299A8B31BE0C55F4E479260DF042E928005165943D0"
    "A7E8411499FAF64B8309F99E9381808082C5321941FCAB424A58B2BDC1B849BBA40D996DA1DA5C6218E7BB0A1C65ADEE"
    "652D2F23DB60B15418890272220CA491EE5536F1DDEECCFF8DE24D32B057BAADE401A3C0F510DDE4457992B64F208538"
    "06C190AF851552D74ECBE4FA28028111975DB3644FAB9E1F2FFF1B3A744E345845E4F5B1B807F029B01EE4C461074E37"
    "E124E82EFB5AE0D48D546BDF2FF30F2DC646AAF9A3F69E2EACA5D2EFD72CD30A011876B8741D4704A9BD61F41E374A8D"
    "CDEDAF2AAB6581E032FF19FBDB32B39255D330E4A26C9FF5F8F17E2FA472301F29485C8ADA5692F0B8E1436B7F71B4BA"
    "433D012D164C918188F52FC7705636656F3EC917DE9C1125A7718CCDF59B9F201164AFFD105DB79E9239D8EBDE80084B"
)
FIRMA = base64.b64decode(
    "IIGdK3XHlfz/V3MlxlmEtfBG+w8+TZC0knU8JnPiZ/+vD4ld0WMElF4W5gG7k4M/h1aHHkwYXIgibiw8kByftwY4y1IHSpn4"
    "VqV3kgepiv4DkIMbZdkc9BdVc4rOe8fqt/0L90ZtJrTWRUrsq+LJjZ9f49zwsEQ4ghWb8vWU/BjFZ18TqA4s5oZf3eBV7YIy"
    "2ujJDetwPHTJ+Z1+KQ0TiebiXC8MPQbXULRFF2jujTehcCZwiBz27fl8P5xc+2fvA/9whCxAtOBrGipjHu+2uMBmwhIgRwb+"
    "NfvkSeK2/XiUknOX5E2jzJ+EX0jEByyXK2tjELv4o+NdqSFYdrRQme+10QLEvC9fUo6Cw6gbRwMEk7j/vwspnSbKPxP7+hwH"
    "LY5d26RrfaxgnCZW6HSnc5OwcNh53DV0uVbNWTmdOE0SkXSlu4EjwhslXP8QySuy0C9PhcMubkkwsApM7PSy8yTbe2JDtO81"
    "fDC/wd17MakHO6D0QDwvQvS4IBUYLuwr"
)
LISTA = b"a" * 64 + b"  CNr-instalador-9.0.exe\n"


def test_signature_made_with_openssl():
    assert firma_valida(LISTA, FIRMA, CLAVE)


@pytest.mark.parametrize("datos, firma, clave", [
    (LISTA.replace(b"9.0", b"9.1"), FIRMA, CLAVE), (LISTA, FIRMA[:-1] + b"x", CLAVE), (LISTA, b"", CLAVE),
    (LISTA, b"\x00" + FIRMA, CLAVE), (LISTA, bytes(len(FIRMA)), CLAVE), (LISTA, b"\xff" * len(FIRMA), CLAVE),
    (LISTA, FIRMA, ""), (LISTA, FIRMA, CLAVE[:-1] + "1")])
def test_any_other_signature_is_refused(datos, firma, clave):
    assert not firma_valida(datos, firma, clave)


def test_nothing_unsigned_is_downloaded(monkeypatch):
    pedidas = []
    monkeypatch.setattr(actualizar, "CLAVE_PUBLICA", CLAVE)
    monkeypatch.setattr(actualizar, "_leer", lambda url, _limite=None: pedidas.append(url) or LISTA)
    with pytest.raises(ValueError, match="firma"):
        actualizar.descargar(Novedad("9.0", "CNr-instalador-9.0.exe", "exe", 1, "hash", "firma"))
    assert pedidas == ["hash", "firma"]


def test_an_unsigned_release_or_an_older_installer_is_not_offered():
    exe = "CNr-instalador-2.1.0.exe"
    datos = {"tag_name": "v2.1.0", "assets": [
        {"name": n, "browser_download_url": "x", "size": 1} for n in (exe, f"{exe}.sha256")]}
    assert novedad(datos, "2.0.0") is None
    assert novedad(_release("v2.2.0", [exe, f"{exe}.sha256"]), "2.0.0") is None
