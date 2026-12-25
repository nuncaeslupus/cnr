from pathlib import Path

import pytest

from cnr.bd import Columna, columnas_nuevas, marcar_revisadas
from cnr.fuentes import FUENTES, Config, Fuente, cargar, guardar_conexion, leer_conexion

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
    assert set(cfg.fuentes) == set(FUENTES)
    assert cfg.bases_descubrir == ["Consejo", "Farmatic"]
    assert (cfg.desde, cfg.hasta, cfg.cantidad) == (1, 99_999, 20)


def test_missing_user_fails_loudly(tmp_path):
    ruta = tmp_path / "c.toml"
    texto = EJEMPLO_VACIO.read_text(encoding="utf-8").replace('servidor = ""', 'servidor = "x"', 1)
    ruta.write_text(texto, encoding="utf-8")
    with pytest.raises(ValueError, match="usuario"):
        cargar(ruta)


def test_config_of_an_older_version_gets_the_sources_of_this_one(tmp_path):
    ruta = tmp_path / "c.toml"
    ruta.write_text("""[conexion]
servidor = "x"
usuario = "y"
[[fuentes]]
base = "Farmatic"
tabla = "Sinonimo"
columna = "Sinonimo"
formato = "ean13"
[[fuentes]]
base = "Otra"
tabla = "T"
columna = "C"
[descubrir]
bases = ["Farmatic"]
columnas = ["*raro*"]
""", encoding="utf-8")
    cfg = cargar(ruta)
    assert set(cfg.fuentes) == {*FUENTES, Fuente("Otra", "T", "C")} and len(cfg.fuentes) == 7
    assert cfg.bases_descubrir == ["Consejo", "Farmatic", "Otra"]
    assert "*raro*" in cfg.patrones_columna and "*ean*" in cfg.patrones_columna


@pytest.mark.parametrize("ignorar, quedan", [("consejo", 5), ("Farmatic.dbo.Impor", 5),
                                             ("farmatic.dbo.articu.idarticu", 5)])
def test_a_default_source_can_be_ignored(EJEMPLO, ignorar, quedan):
    with EJEMPLO.open("a", encoding="utf-8") as f:
        f.write(f'[descubrir]\nignorar = ["{ignorar}"]\n')
    cfg = cargar(EJEMPLO)
    assert len(cfg.fuentes) == quedan
    assert ("Consejo" in cfg.bases_descubrir) == (ignorar != "consejo")


@pytest.mark.parametrize("extra, mensaje", [
    ("[busqueda]\ncantidad = 0", "cantidad"),
    ("[busqueda]\nhasta = 1000000", "rango"),
    ("[busqueda]\ndesde = 9\nhasta = 3", "rango"),
    ('[busqueda]\ndesde = "1"', "enteros"),
    ("[busqueda]\ncantidad = 2.5", "enteros"),
    ('[[fuentes]]\nbase = "a"\ntabla = "b"\ncolumna = "c"\ncolor = "d"', "color"),
    ('[[fuentes]]\nbase = "a"', "columna, tabla"),
    ('[descubrir]\nignorar = "x"', "ignorar"),
    ("esto no es toml", "tiene un error"),
])
def test_wrong_config_says_what_is_wrong(EJEMPLO, extra, mensaje):
    with EJEMPLO.open("a", encoding="utf-8") as f:
        f.write(extra + "\n")
    with pytest.raises(ValueError, match=mensaje):
        cargar(EJEMPLO)


@pytest.mark.parametrize("malo", ["", "x" * 129, 3])
def test_identifiers_are_validated(malo):
    with pytest.raises(ValueError):
        Fuente("Farmatic", malo, "IdArticu")


def test_odd_identifiers_are_quoted():
    sql = Fuente("Farmatic", "Articu]; DROP TABLE x--", "Código-Old").sql()
    assert "[Articu]]; DROP TABLE x--]" in sql and "[Código-Old]" in sql


def test_sql_is_select_only_and_parameterised():
    sql = Fuente("Consejo", "Tabla", "Col").sql()
    assert sql.startswith("SELECT DISTINCT ") and sql.count("?") == 2
    assert "[Consejo].[dbo].[Tabla]" in sql
    assert "TRY_CONVERT" not in sql  # Farmatic runs at compatibility level 100
    for palabra in ("INSERT", "UPDATE", "DELETE", "EXEC", "DROP"):
        assert palabra not in sql.upper()


# --- reviewed columns -------------------------------------------------------------
def _cfg(tmp_path):
    return Config(
        servidor="x",
        fuentes=[Fuente("Farmatic", "Articu", "IdArticu")],
        patrones_columna=["*codigo*", "*idarticu*"],
        ignorar={"farmatic.dbo.venta.codigocaja"},
        ruta_revisadas=tmp_path / "revisadas.txt",
    )


def _col(tabla, columna):
    return Columna("Farmatic", "dbo", tabla, columna)


ANTES = [
    _col("Articu", "IdArticu"),   # source
    _col("Venta", "CodigoCaja"),  # ignored
    _col("Venta", "Importe"),     # not code-like
    _col("Impor", "Codigo"),      # code column present at the first run
]
NUEVA = _col("Base.Ext-Nueva", "Codigo-Old")
OTRA = _col("Impor", "CodigoNuevo")  # a new column in an old table


def test_first_run_takes_snapshot_and_warns_nothing(tmp_path):
    cfg = _cfg(tmp_path)
    assert columnas_nuevas(ANTES, cfg) == ([], [])
    assert "farmatic.dbo.impor.codigo\n" in cfg.ruta_revisadas.read_text(encoding="utf-8")


def test_new_code_columns_are_read_and_reported(tmp_path):
    cfg = _cfg(tmp_path)
    columnas_nuevas(ANTES, cfg)
    despues = [*ANTES, NUEVA, _col("Otra", "Importe"), OTRA]
    assert columnas_nuevas(despues, cfg) == ([NUEVA, OTRA], [NUEVA, OTRA])


def test_reviewing_stops_the_warning_and_reads_only_what_holds_codes(tmp_path):
    cfg = _cfg(tmp_path)
    columnas_nuevas(ANTES, cfg)
    marcar_revisadas(cfg, [NUEVA.clave], leer=True)
    marcar_revisadas(cfg, [OTRA.clave])
    assert columnas_nuevas([*ANTES, NUEVA, OTRA], cfg) == ([NUEVA], [])


def test_a_deleted_snapshot_is_not_taken_again(tmp_path):
    cfg = _cfg(tmp_path)
    columnas_nuevas(ANTES, cfg)
    cfg.ruta_revisadas.unlink()
    assert columnas_nuevas([*ANTES, NUEVA], cfg) == ([NUEVA], [NUEVA])


def test_the_table_list_of_an_older_version_becomes_a_column_list(tmp_path):
    cfg = _cfg(tmp_path)
    cfg.ruta_revisadas.write_text(
        "# Tablas con códigos ya revisadas por CNr. Una por línea: base.esquema.tabla\n"
        "farmatic.dbo.impor\n", encoding="utf-8")
    assert columnas_nuevas([*ANTES, NUEVA], cfg) == ([NUEVA], [NUEVA])
    assert columnas_nuevas([*ANTES, OTRA], cfg) == ([OTRA], [OTRA])


# --- editing config.toml ----------------------------------------------------------
@pytest.mark.parametrize("texto", [
    "[conexion]   # la de la farmacia\n",                       # keys missing, odd header
    "[otra]\nservidor = 'no tocar'\n",                         # no section, same key elsewhere
    "[otra]\nservidor = 'no tocar'\n[conexion]\nusuario = ''\n[busqueda]\ndesde = 5\n",
    "\ufeff[conexion]\nservidor = \"a\"  # nota\n",            # BOM from Notepad
])
def test_saving_connection_touches_only_its_section(tmp_path, texto):
    ruta = tmp_path / "c.toml"
    ruta.write_text(texto, encoding="utf-8")
    guardar_conexion(ruta, "SRV\\X", "lector")
    assert leer_conexion(ruta) == {"servidor": "SRV\\X", "usuario": "lector"}
    nuevo = ruta.read_text(encoding="utf-8")
    for resto in ("no tocar", "desde = 5", "# nota", "# la de la farmacia"):
        assert (resto in nuevo) == (resto in texto)
    assert [f.name for f in tmp_path.iterdir()] == ["c.toml"]


def test_a_config_that_cannot_be_edited_is_left_as_it_was(tmp_path):
    ruta = tmp_path / "c.toml"
    texto = "[conexion]\nservidor = 5\n"
    ruta.write_text(texto, encoding="utf-8")
    with pytest.raises(ValueError, match="a mano"):
        guardar_conexion(ruta, "SRV", "lector")
    assert ruta.read_text(encoding="utf-8") == texto


def test_saving_connection_keeps_the_rest_of_the_config(tmp_path, EJEMPLO):
    ruta = tmp_path / "config.toml"
    ruta.write_text(EJEMPLO.read_text(encoding="utf-8"), encoding="utf-8")
    guardar_conexion(ruta, "SERVIDOR\\FARMATIC", "botica_ro")
    cfg = cargar(ruta)
    assert cfg.servidor == "SERVIDOR\\FARMATIC" and len(cfg.fuentes) == 6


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
