import hashlib
import shutil
import subprocess
import sys
import time

import pytest

from cnr.actualizar import Novedad, hash_esperado, novedad, orden_instalar, verificar, version


def _release(tag, nombres):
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
    n = Novedad("2.1.0", "CNr-instalador-2.1.0.exe", "u", len(datos), "h")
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
