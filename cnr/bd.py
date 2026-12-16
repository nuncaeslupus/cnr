"""SQL Server access. Only SELECT statements and catalog metadata: never writes."""

import fnmatch
import os
from pathlib import Path

from dataclasses import replace

from .codigos import codigos_libres
from .fuentes import Config, Fuente

SERVICIO_CLAVE = "cnr"
TIPOS_CODIGO = ("char", "varchar", "nchar", "nvarchar", "int", "bigint", "numeric", "decimal")


def clave_guardada(cfg: Config) -> str | None:
    import keyring  # Windows Credential Manager (DPAPI-protected)

    return keyring.get_password(SERVICIO_CLAVE, f"{cfg.servidor}:{cfg.usuario}")


def _dpapi_descifrar(datos: bytes) -> bytes:
    """CryptUnprotectData for the current Windows user (no entropy)."""
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    entrada = Blob(len(datos), ctypes.cast(ctypes.create_string_buffer(datos, len(datos)),
                                           ctypes.POINTER(ctypes.c_char)))
    salida = Blob()
    if not ctypes.windll.crypt32.CryptUnprotectData(
        ctypes.byref(entrada), None, None, None, None, 0, ctypes.byref(salida)
    ):
        raise ctypes.WinError()
    try:
        return ctypes.string_at(salida.pbData, salida.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(salida.pbData)


def clave_de_botica(cfg: Config) -> str | None:
    """Password Botica Suite already keeps for botica_ro (DPAPI, current user), if present.

    Same file and format as Botica.Farmatic ReadonlyLoginSecret: hex of the DPAPI blob of the
    UTF-16LE password, at %LOCALAPPDATA%\\Botica\\secrets\\botica_ro.dpapi.
    """
    if cfg.usuario.lower() != "botica_ro" or "LOCALAPPDATA" not in os.environ:
        return None
    ruta = Path(os.environ["LOCALAPPDATA"]) / "Botica" / "secrets" / "botica_ro.dpapi"
    if not ruta.exists():
        return None
    return _dpapi_descifrar(bytes.fromhex(ruta.read_text(encoding="ascii").strip())).decode("utf-16-le")


def guardar_clave(cfg: Config, clave: str) -> None:
    import keyring

    keyring.set_password(SERVICIO_CLAVE, f"{cfg.servidor}:{cfg.usuario}", clave)


# Where Farmatic records its SQL server. Same paths in every Farmatic install, so constants.
# Only the ServerName value is read: these keys also hold credentials, which CNr never touches.
_ULTIMO_LOGIN = ("Farmatic", "Settings", "LastLogin")  # under HKCU\Software\<vendor>\...
_CLAVE_AGENTE = r"SOFTWARE\WOW6432Node\Consoft\ConsoftSqlExpressAgent\Settings\DefaultLoginFarmatic"


def _servidores_registro() -> list[str]:
    """Candidate server names: the last one Farmatic used on this PC first, then Consoft's agent."""
    import winreg

    def leer(raiz, ruta: str) -> str | None:
        try:
            with winreg.OpenKey(raiz, ruta) as clave:
                return normalizar_servidor(str(winreg.QueryValueEx(clave, "ServerName")[0])) or None
        except OSError:
            return None

    candidatos = []
    sufijo = "\\".join(_ULTIMO_LOGIN)
    rutas = [f"Software\\{sufijo}"]
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Software") as software:
            i = 0
            while True:
                try:
                    rutas.append(f"Software\\{winreg.EnumKey(software, i)}\\{sufijo}")
                except OSError:
                    break
                i += 1
    except OSError:
        pass
    for ruta in rutas:
        candidatos.append(leer(winreg.HKEY_CURRENT_USER, ruta))
    candidatos.append(leer(winreg.HKEY_LOCAL_MACHINE, _CLAVE_AGENTE))
    return [c for c in dict.fromkeys(candidatos) if c]


def normalizar_servidor(servidor: str) -> str:
    """Farmatic may store the server as a UNC-style name (\\\\host); ODBC wants plain host[\\inst]."""
    return servidor.strip().lstrip("\\").strip()


def _resuelve(servidor: str) -> bool:
    import socket

    host = normalizar_servidor(servidor).split("\\")[0].split(",")[0].strip()
    if not host:
        return False
    try:
        socket.gethostbyname(host)
        return True
    except OSError:
        return False


def servidores_en_red(espera: float = 1.5) -> list[str]:
    """SQL Server instances that answer the SQL Browser broadcast (UDP 1434) on the local network."""
    import socket

    encontrados: list[str] = []
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        s.settimeout(espera)
        try:
            s.sendto(b"\x02", ("255.255.255.255", 1434))
            while True:
                datos, _ = s.recvfrom(65535)
                encontrados += _instancias(datos[3:].decode("ascii", "replace"))
        except OSError:
            pass
    return list(dict.fromkeys(encontrados))


def _instancias(respuesta: str) -> list[str]:
    """Parse an SQL Browser reply: 'ServerName;X;InstanceName;Y;...;;' per instance."""
    resultado = []
    for bloque in respuesta.split(";;"):
        campos = bloque.split(";")
        datos = dict(zip(campos[0::2], campos[1::2]))
        if "ServerName" in datos:
            instancia = datos.get("InstanceName", "")
            nombre = datos["ServerName"]
            resultado.append(nombre if instancia in ("", "MSSQLSERVER") else f"{nombre}\\{instancia}")
    return resultado


def listar_servidores() -> list[str]:
    """Servers to offer, best first: the one Farmatic uses on this PC, then any other on the network."""
    try:
        propios = [s for s in _servidores_registro() if _resuelve(s)]
    except ImportError:  # not Windows
        propios = []
    vistos = {s.lower() for s in propios}
    return propios + [s for s in servidores_en_red() if s.lower() not in vistos]


def detectar_servidor() -> str | None:
    """The SQL server Farmatic uses on this PC, if its name still resolves on the network."""
    try:
        return next((s for s in _servidores_registro() if _resuelve(s)), None)
    except ImportError:
        return None


def borrar_clave(cfg: Config) -> None:
    """Forget the password saved for this server and user, if any."""
    import keyring
    from keyring.errors import PasswordDeleteError

    try:
        keyring.delete_password(SERVICIO_CLAVE, f"{cfg.servidor}:{cfg.usuario}")
    except PasswordDeleteError:
        pass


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

    clave = clave_guardada(cfg) or clave_de_botica(cfg)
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
    try:
        conn = pyodbc.connect(cadena, autocommit=True, readonly=True, timeout=10)
    except pyodbc.Error as exc:
        estado = exc.args[0] if exc.args else ""
        if estado in ("28000", "42000"):
            raise RuntimeError(
                f"El servidor {cfg.servidor} ha rechazado el usuario {cfg.usuario}. "
                "Revise la contraseña (Opciones)."
            ) from exc
        raise RuntimeError(
            f"No se puede conectar con el servidor {cfg.servidor}. "
            "Compruebe que está encendido y que el nombre de config.toml es correcto."
        ) from exc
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
    """Free codes, also excluding codes in any code table that appeared after the snapshot."""
    columnas = leer_columnas(conn, cfg)
    extra = fuentes_nuevas(columnas, cfg)
    cfg_total = replace(cfg, fuentes=cfg.fuentes + extra)
    return codigos_libres(leer_usados(conn, cfg_total), cfg.desde, cfg.hasta, cfg.cantidad)


def _tabla(columna: str) -> str:
    return columna.rsplit(".", 1)[0].lower()


def tablas_con_codigos(columnas: list[str], cfg: Config) -> set[str]:
    """Tables (base.esquema.tabla) with a code-looking column that is not a source or ignored."""
    conocidas = {f.clave for f in cfg.fuentes} | cfg.ignorar
    return {
        _tabla(c)
        for c in columnas
        if c.lower() not in conocidas
        and _tabla(c) not in cfg.ignorar
        and _es_codigo(c, cfg)
    }


def leer_revisadas(cfg: Config) -> set[str] | None:
    """Reviewed-table snapshot, or None when it was never taken."""
    if cfg.ruta_revisadas is None or not cfg.ruta_revisadas.exists():
        return None
    lineas = cfg.ruta_revisadas.read_text(encoding="utf-8").splitlines()
    return {l.strip().lower() for l in lineas if l.strip() and not l.startswith("#")}


def guardar_revisadas(cfg: Config, tablas: set[str]) -> None:
    cfg.ruta_revisadas.parent.mkdir(parents=True, exist_ok=True)
    cfg.ruta_revisadas.write_text(
        "# Tablas con códigos ya revisadas por CNr. Una por línea: base.esquema.tabla\n"
        + "".join(f"{t}\n" for t in sorted(tablas)),
        encoding="utf-8",
    )


def tablas_nuevas(columnas: list[str], cfg: Config) -> list[str]:
    """Code tables that appeared since the snapshot. The first run takes the snapshot."""
    actuales = tablas_con_codigos(columnas, cfg)
    revisadas = leer_revisadas(cfg)
    if revisadas is None:
        guardar_revisadas(cfg, actuales)
        return []
    return sorted(actuales - revisadas)


def _es_codigo(columna: str, cfg: Config) -> bool:
    nombre = columna.lower().rsplit(".", 1)[-1]
    return any(fnmatch.fnmatch(nombre, p) for p in cfg.patrones_columna)


def fuentes_nuevas(columnas: list[str], cfg: Config) -> list[Fuente]:
    """Silently treat code columns of tables added after the snapshot as extra sources.

    Over-excluding only hides a free code; missing a table could hand out a taken one.
    """
    nuevas = set(tablas_nuevas(columnas, cfg))
    fuentes = []
    for c in columnas:
        if _tabla(c) in nuevas and _es_codigo(c, cfg) and c.lower() not in cfg.ignorar:
            base, esquema, tabla, columna = c.split(".")
            fuentes.append(Fuente(base, tabla, columna, "cn6", esquema))
    return fuentes


def leer_columnas(conn, cfg: Config) -> list[str]:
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
    return columnas


def descubrir(conn, cfg: Config) -> list[str]:
    """Code tables that appeared after the snapshot (e.g. a new external base after an update)."""
    return tablas_nuevas(leer_columnas(conn, cfg), cfg)


def aceptar_nuevas(conn, cfg: Config) -> None:
    """Mark every current code table as reviewed."""
    guardar_revisadas(cfg, tablas_con_codigos(leer_columnas(conn, cfg), cfg))
