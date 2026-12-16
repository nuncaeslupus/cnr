"""SQL Server access. Only SELECT statements and catalog metadata: never writes."""

import fnmatch

from .codigos import codigos_libres
from .fuentes import Config

SERVICIO_CLAVE = "cnr"
TIPOS_CODIGO = ("char", "varchar", "nchar", "nvarchar", "int", "bigint", "numeric", "decimal")


def clave_guardada(cfg: Config) -> str | None:
    import keyring  # Windows Credential Manager (DPAPI-protected)

    return keyring.get_password(SERVICIO_CLAVE, f"{cfg.servidor}:{cfg.usuario}")


def guardar_clave(cfg: Config, clave: str) -> None:
    import keyring

    keyring.set_password(SERVICIO_CLAVE, f"{cfg.servidor}:{cfg.usuario}", clave)


def _driver() -> str:
    import pyodbc

    disponibles = [d for d in pyodbc.drivers() if "SQL Server" in d]
    for preferido in ("ODBC Driver 18 for SQL Server", "ODBC Driver 17 for SQL Server"):
        if preferido in disponibles:
            return preferido
    if not disponibles:
        raise RuntimeError("No hay ningún controlador ODBC de SQL Server instalado.")
    return disponibles[-1]


def conectar(cfg: Config):
    import pyodbc

    clave = clave_guardada(cfg)
    if clave is None:
        raise RuntimeError(
            f"No hay contraseña guardada para {cfg.usuario} en {cfg.servidor}. "
            "Ejecute «cnr guardar-clave»."
        )
    cadena = (
        f"DRIVER={{{_driver()}}};SERVER={cfg.servidor};UID={cfg.usuario};PWD={clave};"
        "ApplicationIntent=ReadOnly;APP=CNr;"
        + ("TrustServerCertificate=yes;" if cfg.confiar_certificado else "")
    )
    conn = pyodbc.connect(cadena, autocommit=True, readonly=True, timeout=10)
    conn.timeout = 60
    return conn


def leer_usados(conn, cfg: Config) -> set[int]:
    usados: set[int] = set()
    cur = conn.cursor()
    for fuente in cfg.fuentes:
        try:
            cur.execute(fuente.sql(), cfg.desde, cfg.hasta)
        except Exception as exc:  # fail loudly: a skipped source could hand out a taken code
            raise RuntimeError(f"No se pudo leer {fuente.clave}: {exc}") from exc
        usados.update(fila[0] for fila in cur.fetchall() if fila[0] is not None)
    return usados


def buscar(conn, cfg: Config) -> list[int]:
    return codigos_libres(leer_usados(conn, cfg), cfg.desde, cfg.hasta, cfg.cantidad)


def columnas_sin_revisar(columnas: list[str], cfg: Config) -> list[str]:
    """Code-looking columns that are neither a configured source nor explicitly ignored."""
    conocidas = {f.clave for f in cfg.fuentes} | cfg.ignorar
    return sorted(
        c
        for c in columnas
        if c.lower() not in conocidas
        and any(fnmatch.fnmatch(c.lower().rsplit(".", 1)[-1], p) for p in cfg.patrones_columna)
    )


def descubrir(conn, cfg: Config) -> list[str]:
    """List every code-looking column in the configured databases that nobody reviewed yet.

    Catches tables that appear after an update (e.g. a new external base).
    """
    cur = conn.cursor()
    columnas: list[str] = []
    marcadores = ",".join("?" * len(TIPOS_CODIGO))
    for base in cfg.bases_descubrir:
        cur.execute(
            f"SELECT TABLE_SCHEMA, TABLE_NAME, COLUMN_NAME FROM [{base}].INFORMATION_SCHEMA.COLUMNS "
            f"WHERE DATA_TYPE IN ({marcadores})",
            *TIPOS_CODIGO,
        )
        columnas += [f"{base}.{s}.{t}.{c}" for s, t, c in cur.fetchall()]
    return columnas_sin_revisar(columnas, cfg)
