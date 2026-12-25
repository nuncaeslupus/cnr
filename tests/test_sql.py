"""The queries on a real SQL Server, at Farmatic's compatibility level. Only runs where one is given
in CNR_PRUEBAS_SQL (server) and CNR_PRUEBAS_CLAVE (sa password): it drops and creates databases."""

import os
import time

import pytest

from cnr import bd
from cnr.fuentes import FUENTES, PATRONES, Config, Fuente

SERVIDOR = os.environ.get("CNR_PRUEBAS_SQL")
pytestmark = pytest.mark.skipif(not SERVIDOR, reason="sin SQL Server de pruebas")
CLAVE_RARA = "Rara-1;b}{c "


@pytest.fixture(scope="module")
def sa():
    import pyodbc

    clave = os.environ["CNR_PRUEBAS_CLAVE"]
    cadena = bd.cadena_conexion(Config(servidor=SERVIDOR, usuario="sa"), clave, bd._driver())
    for intento in range(60):
        try:
            conn = pyodbc.connect(cadena, autocommit=True, timeout=5)
            break
        except pyodbc.Error:
            if intento == 59:
                raise
            time.sleep(2)
    for base in ("Farmatic", "Consejo"):
        conn.execute(f"IF DB_ID('{base}') IS NOT NULL DROP DATABASE [{base}]")
        conn.execute(f"CREATE DATABASE [{base}]")
        conn.execute(f"ALTER DATABASE [{base}] SET COMPATIBILITY_LEVEL = 100")
    for f in FUENTES:
        conn.execute(f"CREATE TABLE [{f.base}].dbo.[{f.tabla}] ([{f.columna}] varchar(20))")
    conn.execute("IF SUSER_ID('lector') IS NOT NULL DROP LOGIN lector")
    conn.execute(f"CREATE LOGIN lector WITH PASSWORD = '{CLAVE_RARA}', CHECK_POLICY = OFF")
    for base in ("Farmatic", "Consejo"):
        conn.execute(f"USE [{base}]; CREATE USER lector; EXEC sp_addrolemember 'db_datareader', 'lector'")
    return conn


@pytest.fixture
def cfg(tmp_path):
    return Config(servidor=SERVIDOR, usuario="lector", fuentes=list(FUENTES), cantidad=3,
                  bases_descubrir=["Farmatic", "Consejo"], patrones_columna=list(PATRONES),
                  ruta_revisadas=tmp_path / "revisadas.txt")


@pytest.mark.parametrize("tipo, valores, esperado", [
    ("varchar(20)", ["123", " 000124 ", "0001259", "8470000001265", "8480000001277", "12a", "", "1.5", None],
     {123, 124, 125, 126}),
    ("nvarchar(60)", ["123", "ñ1", "-5", "x" * 50, "000738310.0"], {123}),
    ("char(13)", ["123", "8470000001265"], {123, 126}),
    ("int", [123, 0, -5, 999999, None], {123}),
    ("bigint", [123, 8470000001265], {123, 126}),
    ("numeric(18,2)", [123, 8470000001265, 7.5], {123, 126}),
    ("decimal(38,10)", [123, 8470000001265], {123, 126}),
])
def test_every_shape_in_every_column_type(sa, cfg, tipo, valores, esperado):
    sa.execute("IF OBJECT_ID('Farmatic.dbo.[Pru]]eba-ñ]') IS NOT NULL DROP TABLE Farmatic.dbo.[Pru]]eba-ñ]")
    sa.execute(f"CREATE TABLE Farmatic.dbo.[Pru]]eba-ñ] ([Código.Old?] {tipo})")
    for v in valores:
        sa.execute("INSERT INTO Farmatic.dbo.[Pru]]eba-ñ] VALUES (?)", v)
    cfg.fuentes = [Fuente("Farmatic", "Pru]eba-ñ", "Código.Old?")]
    assert bd.leer_usados(sa, cfg) == esperado
    sa.execute("DROP TABLE Farmatic.dbo.[Pru]]eba-ñ]")


def test_a_new_table_counts_and_is_reported(sa, cfg):
    sa.execute("INSERT INTO Farmatic.dbo.Articu VALUES ('000001')")
    conn = bd.conectar(cfg, CLAVE_RARA)
    assert bd.buscar(conn, cfg) == ([2, 3, 4], [])
    sa.execute("CREATE TABLE Farmatic.dbo.[Base.Nueva] ([Codigo-EAN] numeric(15,2))")
    sa.execute("INSERT INTO Farmatic.dbo.[Base.Nueva] VALUES (8470000000022)")
    clave = "farmatic.dbo.base.nueva.codigo-ean"
    assert bd.buscar(conn, cfg) == ([1 + 2, 4, 5], [clave])
    bd.marcar_revisadas(cfg, [clave], leer=True)
    assert bd.buscar(conn, cfg, despues_de=3) == ([4, 5, 6], [])


def test_a_missing_table_stops_the_search_and_says_how_to_go_on(sa, cfg):
    cfg.fuentes = [Fuente("Farmatic", "NoExiste", "C")]
    with pytest.raises(RuntimeError, match="'farmatic.dbo.noexiste' a la lista «ignorar»"):
        bd.buscar(sa, cfg)
