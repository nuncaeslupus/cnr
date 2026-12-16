from pathlib import Path

import pytest

from cnr.bd import fuentes_nuevas, tablas_nuevas
from cnr.fuentes import Config, Fuente, cargar, guardar_conexion

EJEMPLO_VACIO = Path(__file__).parent.parent / "config.ejemplo.toml"


@pytest.fixture
def EJEMPLO(tmp_path):
    """The example config with a server and user filled in, as the Connection dialog leaves it."""
    ruta = tmp_path / "ejemplo.toml"
    ruta.write_text(EJEMPLO_VACIO.read_text(encoding="utf-8"), encoding="utf-8")
    guardar_conexion(ruta, "SERVIDOR", "botica_ro")
    return ruta


def test_example_config_loads(EJEMPLO):
    with pytest.raises(ValueError):
        cargar(EJEMPLO_VACIO)  # empty server/user: the window must ask for them
    cfg = cargar(EJEMPLO)
    assert cfg.usuario == "botica_ro"
    assert {f.formato for f in cfg.fuentes} == {"cn6", "ean13"}


def test_missing_user_fails_loudly(tmp_path):
    ruta = tmp_path / "c.toml"
    texto = EJEMPLO_VACIO.read_text(encoding="utf-8").replace('servidor = ""', 'servidor = "x"', 1)
    ruta.write_text(texto, encoding="utf-8")
    with pytest.raises(ValueError, match="usuario"):
        cargar(ruta)


@pytest.mark.parametrize("malo", ["Articu]; DROP TABLE x--", "a.b", "1abc"])
def test_identifiers_are_validated(malo):
    with pytest.raises(ValueError):
        Fuente("Farmatic", malo, "IdArticu")


def test_sql_is_select_only_and_parameterised():
    for formato in ("cn6", "cn7", "ean13"):
        sql = Fuente("Consejo", "Tabla", "Col", formato).sql()
        assert sql.startswith("SELECT DISTINCT ") and sql.count("?") == 2
        assert "[Consejo].[dbo].[Tabla]" in sql
        assert "TRY_CONVERT" not in sql  # Farmatic runs at compatibility level 100
        assert "NOT LIKE '%[^0-9]%'" in sql
        for palabra in ("INSERT", "UPDATE", "DELETE", "EXEC", "DROP"):
            assert palabra not in sql.upper()


def test_ean_source_extracts_cn_from_847000_barcodes():
    assert "LIKE '847000_______'" in Fuente("F", "Sinonimo", "Sinonimo", "ean13").sql()


def _cfg(tmp_path):
    return Config(
        servidor="x",
        fuentes=[Fuente("Farmatic", "Articu", "IdArticu")],
        patrones_columna=["*codigo*", "*idarticu*"],
        ignorar={"farmatic.dbo.venta.codigocaja"},
        ruta_revisadas=tmp_path / "revisadas.txt",
    )


ANTES = [
    "Farmatic.dbo.Articu.IdArticu",   # configured source
    "Farmatic.dbo.Venta.CodigoCaja",  # ignored
    "Farmatic.dbo.Venta.Importe",     # not code-like
    "Farmatic.dbo.Impor.Codigo",      # code table present at the first run
]


def test_first_run_takes_snapshot_and_warns_nothing(tmp_path):
    cfg = _cfg(tmp_path)
    assert tablas_nuevas(ANTES, cfg) == []
    assert "farmatic.dbo.impor" in cfg.ruta_revisadas.read_text(encoding="utf-8")


def test_new_code_table_after_snapshot_is_reported(tmp_path):
    cfg = _cfg(tmp_path)
    tablas_nuevas(ANTES, cfg)
    despues = ANTES + ["Farmatic.dbo.BaseExtNueva.Codigo", "Farmatic.dbo.Otra.Importe"]
    assert tablas_nuevas(despues, cfg) == ["farmatic.dbo.baseextnueva"]


def test_new_table_code_columns_become_sources_silently(tmp_path):
    cfg = _cfg(tmp_path)
    tablas_nuevas(ANTES, cfg)
    despues = ANTES + ["Farmatic.dbo.BaseExtNueva.Codigo", "Farmatic.dbo.BaseExtNueva.Importe"]
    extra = fuentes_nuevas(despues, cfg)
    assert [f.clave for f in extra] == ["farmatic.dbo.baseextnueva.codigo"]


def test_saving_connection_keeps_the_rest_of_the_config(tmp_path, EJEMPLO):
    ruta = tmp_path / "config.toml"
    ruta.write_text(EJEMPLO.read_text(encoding="utf-8"), encoding="utf-8")
    guardar_conexion(ruta, "SERVIDOR\\FARMATIC", "botica_ro")
    cfg = cargar(ruta)
    assert cfg.servidor == "SERVIDOR\\FARMATIC" and len(cfg.fuentes) == 7


def test_any_login_can_be_saved(tmp_path, EJEMPLO):
    ruta = tmp_path / "config.toml"
    ruta.write_text(EJEMPLO.read_text(encoding="utf-8"), encoding="utf-8")
    guardar_conexion(ruta, "x", "sa")
    assert cargar(ruta).usuario == "sa"


@pytest.mark.parametrize("crudo, limpio", [("\\\\10.0.0.5", "10.0.0.5"),
                                           (" SRV\\FARMATIC ", "SRV\\FARMATIC"),
                                           ("10.0.0.5,1433", "10.0.0.5,1433")])
def test_registry_server_names_are_normalised(crudo, limpio):
    from cnr.bd import normalizar_servidor
    assert normalizar_servidor(crudo) == limpio


def test_reset_empties_server_and_user_only(tmp_path, EJEMPLO):
    from cnr.fuentes import borrar_conexion, guardar_conexion

    ruta = tmp_path / "config.toml"
    ruta.write_text(EJEMPLO.read_text(encoding="utf-8"), encoding="utf-8")
    guardar_conexion(ruta, "SRV\\FARMATIC", "lector")
    borrar_conexion(ruta)
    texto = ruta.read_text(encoding="utf-8")
    assert "SRV" not in texto and "lector" not in texto
    with pytest.raises(ValueError):
        cargar(ruta)
    assert texto.replace("servidor = ''", "").count("[[fuentes]]") == EJEMPLO.read_text(
        encoding="utf-8").count("[[fuentes]]")


def test_login_from_connection_string():
    from cnr.bd import login_de_valores

    valores = {"ServerName": r"\\SRV", "Cadena": "Provider=SQLOLEDB;Data Source=SRV;User ID=sa;Password=x;y"}
    assert login_de_valores(valores) == ("sa", "x")


def test_login_from_separate_values():
    from cnr.bd import login_de_valores

    assert login_de_valores({"ServerName": "SRV", "UserName": "sa", "Password": ""}) == ("sa", "")
    assert login_de_valores({"ServerName": "SRV"}) is None


def test_clearing_stops_detection_and_saving_restores_it(tmp_path, EJEMPLO):
    from cnr.fuentes import detectar_con_farmatic, marcar_detectar

    ruta = tmp_path / "config.toml"
    ruta.write_text(EJEMPLO.read_text(encoding="utf-8"), encoding="utf-8")
    assert detectar_con_farmatic(ruta)
    marcar_detectar(ruta, False)
    assert not detectar_con_farmatic(ruta)
    cargar(ruta)  # the flag does not break loading
    marcar_detectar(ruta, True)
    assert detectar_con_farmatic(ruta)
    assert ruta.read_text(encoding="utf-8").count("detectar =") == 1
