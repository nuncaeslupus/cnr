"""Connection logic, with pyodbc, the credential store and Farmatic's registry replaced."""

import sys
import types

import pytest

from cnr import bd
from cnr.fuentes import Config

CFG = Config(servidor="SRV\\FARMATIC", usuario="sa")


class ErrorODBC(Exception):
    pass


@pytest.fixture
def pc(monkeypatch):
    """A PC where Farmatic uses SRV\\FARMATIC as sa; `cadenas` collects the connections opened."""
    estado = types.SimpleNamespace(cadenas=[], error=None, guardada=None)

    def connect(cadena, **_kw):
        estado.cadenas.append(cadena)
        if estado.error:
            raise ErrorODBC(estado.error, "x")
        return types.SimpleNamespace()

    monkeypatch.setitem(sys.modules, "pyodbc", types.SimpleNamespace(
        connect=connect, Error=ErrorODBC, drivers=lambda: ["ODBC Driver 18 for SQL Server"]))
    monkeypatch.setattr(bd, "clave_guardada", lambda _cfg: estado.guardada)
    monkeypatch.setattr(bd, "_servidores_registro", lambda: ["SRV\\FARMATIC"])
    monkeypatch.setattr(bd, "login_farmatic", lambda: ("SA", "de-farmatic"))
    return estado


def test_password_order(pc):
    bd.conectar(CFG)
    pc.guardada = "guardada"
    bd.conectar(CFG)
    bd.conectar(CFG, "escrita")
    assert [c.split("PWD=")[1].split(";")[0] for c in pc.cadenas] == ["de-farmatic", "guardada", "escrita"]


@pytest.mark.parametrize("servidor, usuario", [("OTRO", "sa"), ("SRV\\FARMATIC", "lector")])
def test_farmatic_login_is_only_for_its_own_server_and_user(pc, servidor, usuario):
    with pytest.raises(RuntimeError, match="No hay contraseña"):
        bd.conectar(Config(servidor=servidor, usuario=usuario))
    assert pc.cadenas == []


def test_botica_login_is_only_for_the_server_of_farmatic(pc, monkeypatch, tmp_path):
    ruta = tmp_path / "Botica" / "secrets" / "botica_ro.dpapi"
    ruta.parent.mkdir(parents=True)
    ruta.write_text("00", encoding="ascii")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(bd, "_dpapi_descifrar", lambda _b: "clave".encode("utf-16-le"))
    assert bd.clave_de_botica(Config(servidor="srv\\farmatic", usuario="botica_ro")) == "clave"
    assert bd.clave_de_botica(Config(servidor="OTRO", usuario="botica_ro")) is None


def test_a_refused_saved_password_is_named(pc):
    pc.error = "28000"
    with pytest.raises(RuntimeError, match="ha rechazado el usuario"):
        bd.conectar(CFG)
    pc.guardada = "vieja"
    with pytest.raises(RuntimeError, match="contraseña guardada"):
        bd.conectar(CFG)


def test_unreachable_server(pc):
    pc.error = "08001"
    with pytest.raises(RuntimeError, match="No se puede conectar"):
        bd.conectar(CFG)


@pytest.mark.parametrize("clave, escrita", [("normal=1", "normal=1"), ("a;b", "{a;b}"), ("{x", "{{x}"),
                                            ("p}q", "{p}}q}"), (" x", "{ x}")])
def test_password_is_quoted_for_odbc(clave, escrita):
    assert f";PWD={escrita};ApplicationIntent" in bd.cadena_conexion(CFG, clave, "D")


@pytest.mark.parametrize("servidor", ["SRV;UID=x", "{SRV", "SRV}"])
def test_server_cannot_add_options(servidor):
    with pytest.raises(ValueError):
        bd.cadena_conexion(Config(servidor=servidor), "x", "D")


@pytest.mark.parametrize("texto, clave", [
    ("Password=x;y", "x"), ("Password=", ""), ("Password={a;b}}c};Otra=1", "a;b}c"),
    ('Password="a;""b"', 'a;"b'), ("Password='a;b' ;Otra=1", "a;b"), ("Password={x", "{x"),
    ("Password=a=b", "a=b")])
def test_login_from_connection_string(texto, clave):
    valores = {"ServerName": r"\\SRV", "Cadena": f"Provider=SQLOLEDB;Data Source=SRV;User ID=sa;{texto}"}
    assert bd.login_de_valores(valores) == ("sa", clave)


def test_login_from_separate_values():
    assert bd.login_de_valores({"ServerName": "SRV", "UserName": "sa", "Password": ""}) == ("sa", "")
    assert bd.login_de_valores({"ServerName": "SRV"}) is None
