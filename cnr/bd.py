"""SQL Server access. Only SELECT statements and catalog metadata: never writes."""

import fnmatch
import os
import re
from dataclasses import replace
from pathlib import Path
from typing import NamedTuple

from .codigos import codigos_libres
from .fuentes import Config, Fuente, citar, escribir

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
    if not es_servidor_de_farmatic(cfg.servidor):
        return None
    ruta = Path(os.environ["LOCALAPPDATA"]) / "Botica" / "secrets" / "botica_ro.dpapi"
    if not ruta.exists():
        return None
    return _dpapi_descifrar(bytes.fromhex(ruta.read_text(encoding="ascii").strip())).decode("utf-16-le")


def guardar_clave(cfg: Config, clave: str) -> None:
    import keyring

    keyring.set_password(SERVICIO_CLAVE, f"{cfg.servidor}:{cfg.usuario}", clave)


# Where Farmatic records its SQL server and login. Same paths in every Farmatic install, so
# constants. The login is read only to connect (the pharmacist chose this, 2026-12-16): it is
# never written to disk, logged or shown, and CNr only ever runs SELECT with it.
_ULTIMO_LOGIN = ("Farmatic", "Settings", "LastLogin")  # under HKCU\Software\<vendor>\...
_CLAVE_AGENTE = r"SOFTWARE\WOW6432Node\Consoft\ConsoftSqlExpressAgent\Settings\DefaultLoginFarmatic"


def _rutas_ultimo_login() -> list[str]:
    """HKCU paths of Farmatic's last login, under any vendor key."""
    import winreg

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
    return list(dict.fromkeys(rutas))


def _valores(raiz, ruta: str) -> dict[str, str]:
    """String values of a registry key; empty if the key does not exist."""
    import winreg

    valores: dict[str, str] = {}
    try:
        with winreg.OpenKey(raiz, ruta) as clave:
            i = 0
            while True:
                try:
                    nombre, dato, tipo = winreg.EnumValue(clave, i)
                except OSError:
                    break
                if tipo in (winreg.REG_SZ, winreg.REG_EXPAND_SZ):
                    valores[nombre] = str(dato)
                i += 1
    except OSError:
        pass
    return valores


def _servidores_registro() -> list[str]:
    """Candidate server names: the last one Farmatic used on this PC first, then Consoft's agent."""
    import winreg

    candidatos = [_valores(winreg.HKEY_CURRENT_USER, r).get("ServerName") for r in _rutas_ultimo_login()]
    candidatos.append(_valores(winreg.HKEY_LOCAL_MACHINE, _CLAVE_AGENTE).get("ServerName"))
    normalizados = (normalizar_servidor(c) for c in candidatos if c)
    return [c for c in dict.fromkeys(normalizados) if c]


_NOMBRES_USUARIO = ("userid", "uid", "user", "username", "usuario", "login", "loginname")
_NOMBRES_CLAVE = ("password", "pwd", "pass", "contraseña", "clave")


def _plano(nombre: str) -> str:
    return nombre.strip().lower().replace(" ", "").replace("_", "")


def _primero(datos: dict[str, str], nombres: tuple[str, ...]) -> str | None:
    planos = {_plano(k): v for k, v in datos.items()}
    return next((planos[n] for n in nombres if n in planos), None)


# One "name=value" of a connection string; a value in {}, "" or '' may contain ";" and doubles
# its closing character.
_PAR = re.compile(r"""([^=;]+)=(?:\s*\{((?:[^}]|\}\})*)\}\s*|\s*"((?:[^"]|"")*)"\s*|"""
                  r"""\s*'((?:[^']|'')*)'\s*|([^;]*))(?:;|$)""")


def _partes(cadena: str) -> dict[str, str]:
    partes = {}
    for m in _PAR.finditer(cadena):
        nombre, llaves, dobles, simples, suelto = m.groups()
        if llaves is not None:
            valor = llaves.replace("}}", "}")
        elif dobles is not None:
            valor = dobles.replace('""', '"')
        elif simples is not None:
            valor = simples.replace("''", "'")
        else:
            valor = suelto
        partes[nombre] = valor
    return partes


def login_de_valores(valores: dict[str, str]) -> tuple[str, str] | None:
    """(user, password) from Farmatic's registry values: a connection string, or separate values."""
    for texto in valores.values():
        partes = _partes(texto)
        usuario, clave = _primero(partes, _NOMBRES_USUARIO), _primero(partes, _NOMBRES_CLAVE)
        if usuario and clave is not None:
            return usuario.strip(), clave
    usuario, clave = _primero(valores, _NOMBRES_USUARIO), _primero(valores, _NOMBRES_CLAVE)
    return (usuario.strip(), clave) if usuario and clave is not None else None


def login_farmatic() -> tuple[str, str] | None:
    """The SQL user and password Farmatic last logged in with on this PC, if readable."""
    try:
        import winreg
    except ImportError:  # not Windows
        return None
    for ruta in _rutas_ultimo_login():
        login = login_de_valores(_valores(winreg.HKEY_CURRENT_USER, ruta))
        if login:
            return login
    return login_de_valores(_valores(winreg.HKEY_LOCAL_MACHINE, _CLAVE_AGENTE))


def es_servidor_de_farmatic(servidor: str) -> bool:
    """Whether this is a server Farmatic itself uses on this PC."""
    try:
        propios = _servidores_registro()
    except ImportError:  # not Windows
        return False
    return normalizar_servidor(servidor).lower() in {s.lower() for s in propios}


def clave_de_farmatic(cfg: Config) -> str | None:
    """Farmatic's own password, when server and user are the ones Farmatic uses."""
    if not es_servidor_de_farmatic(cfg.servidor):
        return None
    login = login_farmatic()
    return login[1] if login and login[0].lower() == cfg.usuario.lower() else None


def diagnostico_farmatic() -> list[str]:
    """Value names (never data) of Farmatic's login keys, and whether a login was recognised."""
    import winreg

    lineas = []
    for raiz, nombre, rutas in ((winreg.HKEY_CURRENT_USER, "HKCU", _rutas_ultimo_login()),
                                (winreg.HKEY_LOCAL_MACHINE, "HKLM", [_CLAVE_AGENTE])):
        for ruta in rutas:
            valores = _valores(raiz, ruta)
            if valores:
                lineas.append(f"{nombre}\\{ruta}: {', '.join(sorted(valores))}")
    login = login_farmatic()
    lineas.append(f"Usuario reconocido: {login[0]}" if login else "No se reconoce ningún usuario.")
    return lineas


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


def _valor_odbc(valor: str) -> str:
    """A connection string value; in braces (with "}" doubled) when it would be misread bare."""
    if re.search(r"[;{}]", valor) or valor != valor.strip():
        return "{" + valor.replace("}", "}}") + "}"
    return valor


def cadena_conexion(cfg: Config, clave: str, driver: str) -> str:
    if re.search(r"[;{}]", cfg.servidor):
        raise ValueError(f"Nombre de servidor no válido: {cfg.servidor!r}")
    return (
        f"DRIVER={{{driver}}};SERVER={cfg.servidor};UID={_valor_odbc(cfg.usuario)};"
        f"PWD={_valor_odbc(clave)};ApplicationIntent=ReadOnly;APP=CNr;"
        + ("TrustServerCertificate=yes;" if cfg.confiar_certificado else "")
    )


def conectar(cfg: Config, clave: str | None = None):
    """Open a read-only connection; `clave` tries a password typed but not saved yet."""
    import pyodbc

    guardada = False
    if clave is None:
        clave = clave_guardada(cfg)
        guardada = clave is not None
    if clave is None:
        clave = clave_de_farmatic(cfg)
    if clave is None:
        clave = clave_de_botica(cfg)
    if clave is None:
        raise RuntimeError(
            f"No hay contraseña para {cfg.usuario} en {cfg.servidor}. "
            "Escríbala en Opciones › Conexión."
        )
    cadena = cadena_conexion(cfg, clave, _driver())
    try:
        conn = pyodbc.connect(cadena, autocommit=True, readonly=True, timeout=10)
    except pyodbc.Error as exc:
        estado = exc.args[0] if exc.args else ""
        if estado in ("28000", "42000"):
            if guardada:
                raise RuntimeError(
                    f"El servidor {cfg.servidor} ha rechazado la contraseña guardada de "
                    f"{cfg.usuario}. Escríbala de nuevo en Opciones › Conexión."
                ) from exc
            raise RuntimeError(
                f"El servidor {cfg.servidor} ha rechazado el usuario {cfg.usuario}. "
                "Revise la contraseña (Opciones)."
            ) from exc
        raise RuntimeError(
            f"No se puede conectar con el servidor {cfg.servidor}. "
            "Compruebe que está encendido y que el nombre del servidor es correcto."
        ) from exc
    conn.timeout = 60
    return conn


def _no_leida(que: str, ignorar: str, exc: Exception) -> str:
    aviso = f"No se pudo leer {que}: {exc}"
    if not exc.args or exc.args[0] not in ("42S02", "42000"):  # missing object, no permission
        return aviso
    return (f"{aviso}\n\nSolo si no existe o no guarda códigos de artículos, "
            f"añada '{ignorar}' a la lista «ignorar» de [descubrir] en config.toml.")


def leer_usados(conn, cfg: Config) -> set[int]:
    usados: set[int] = set()
    cur = conn.cursor()
    for fuente in cfg.fuentes:
        try:
            cur.execute(fuente.sql(), cfg.desde, cfg.hasta)
        except Exception as exc:  # fail loudly: a skipped source could hand out a taken code
            tabla = fuente.clave.rsplit(".", 1)[0]
            raise RuntimeError(_no_leida(fuente.clave, tabla, exc)) from exc
        usados.update(fila[0] for fila in cur.fetchall() if fila[0] is not None)
    return usados


class Columna(NamedTuple):
    """A database column, as names: any of them may contain dots or other odd characters."""

    base: str
    esquema: str
    tabla: str
    columna: str

    @property
    def clave(self) -> str:
        return ".".join(self).lower()

    @property
    def clave_tabla(self) -> str:
        return ".".join(self[:3]).lower()


class Busqueda(NamedTuple):
    libres: list[int]
    sin_revisar: list[str]  # code columns that appeared after the snapshot; already excluded


def buscar(conn, cfg: Config, despues_de: int = 0) -> Busqueda:
    """Free codes, also excluding codes in any code column that appeared after the snapshot.
    `despues_de` continues a previous batch: only codes above it are returned."""
    cfg = replace(cfg, desde=max(cfg.desde, despues_de + 1))
    if cfg.desde > cfg.hasta:
        return Busqueda([], [])
    leer, avisar = columnas_nuevas(leer_columnas(conn, cfg), cfg)
    extra = [Fuente(c.base, c.tabla, c.columna, c.esquema) for c in leer]
    usados = leer_usados(conn, replace(cfg, fuentes=cfg.fuentes + extra))
    return Busqueda(codigos_libres(usados, cfg.desde, cfg.hasta, cfg.cantidad),
                    [c.clave for c in avisar])


def columnas_con_codigos(columnas: list[Columna], cfg: Config) -> list[Columna]:
    """Code-looking columns that are not a source or ignored."""
    conocidas = {f.clave for f in cfg.fuentes}
    return [c for c in columnas
            if c.clave not in conocidas
            and not cfg.ignorada(*c)
            and any(fnmatch.fnmatchcase(c.columna.lower(), p) for p in cfg.patrones_columna)]


# --- reviewed columns -----------------------------------------------------------
# One key per line: "base.esquema.tabla.columna" is reviewed and not read; with "leer " in front
# it is reviewed and read on every search. Files without this first line are from CNr 0.2 or
# earlier and list tables instead of columns.
_CABECERA = "# CNr: columnas con aspecto de código ya revisadas"
_LEER = "leer "


def _copia(ruta: Path) -> Path:
    return ruta.with_name(ruta.name + ".bak")


def leer_revisadas(cfg: Config, columnas: list[Columna]) -> dict[str, bool] | None:
    """Reviewed columns and whether each is read, or None when the snapshot was never taken."""
    if cfg.ruta_revisadas is None:
        return None
    # A deleted list comes back from its copy: taking a new one would accept, unseen, whatever
    # appeared since.
    ruta = next((r for r in (cfg.ruta_revisadas, _copia(cfg.ruta_revisadas)) if r.exists()), None)
    if ruta is None:
        return None
    lineas = ruta.read_text(encoding="utf-8").splitlines()
    claves = {x.strip().lower() for x in lineas if x.strip() and not x.startswith("#")}
    if _CABECERA in lineas:
        return {c.removeprefix(_LEER): c.startswith(_LEER) for c in claves}
    revisadas = {c.clave: False for c in columnas if c.clave_tabla in claves}
    guardar_revisadas(cfg, revisadas)
    return revisadas


def guardar_revisadas(cfg: Config, revisadas: dict[str, bool]) -> None:
    ruta = cfg.ruta_revisadas
    if ruta is None:
        return
    texto = (f"{_CABECERA}\n# base.esquema.tabla.columna; con «leer» delante, CNr la tiene en cuenta\n"
             + "".join(f"{_LEER if leer else ''}{c}\n" for c, leer in sorted(revisadas.items())))
    try:
        ruta.parent.mkdir(parents=True, exist_ok=True)
        for destino in (_copia(ruta), ruta):
            escribir(destino, texto)
    except OSError as exc:
        raise RuntimeError(f"No se puede guardar la lista de columnas revisadas en {ruta}: {exc}") from exc


def columnas_nuevas(columnas: list[Columna], cfg: Config) -> tuple[list[Columna], list[Columna]]:
    """(columns to read besides the sources, those of them nobody has reviewed).

    The first run takes the snapshot. An unreviewed column is read: over-excluding only hides a
    free code, while missing a column could hand out a taken one.
    """
    actuales = columnas_con_codigos(columnas, cfg)
    revisadas = leer_revisadas(cfg, actuales)
    if revisadas is None:
        guardar_revisadas(cfg, {c.clave: False for c in actuales})
        return [], []
    return ([c for c in actuales if revisadas.get(c.clave, True)],
            [c for c in actuales if c.clave not in revisadas])


def leer_columnas(conn, cfg: Config) -> list[Columna]:
    cur = conn.cursor()
    columnas: list[Columna] = []
    marcadores = ",".join("?" * len(TIPOS_CODIGO))
    for base in cfg.bases_descubrir:
        try:
            cur.execute(
                "SELECT TABLE_SCHEMA, TABLE_NAME, COLUMN_NAME "
                f"FROM {citar(base)}.INFORMATION_SCHEMA.COLUMNS WHERE DATA_TYPE IN ({marcadores})",
                *TIPOS_CODIGO,
            )
        except Exception as exc:
            raise RuntimeError(_no_leida(f"la base {base}", base, exc)) from exc
        columnas += [Columna(base, s, t, c) for s, t, c in cur.fetchall()]
    return columnas


def descubrir(conn, cfg: Config) -> list[str]:
    """Code columns that appeared after the snapshot (e.g. a new external base after an update)."""
    return [c.clave for c in columnas_nuevas(leer_columnas(conn, cfg), cfg)[1]]


def marcar_revisadas(cfg: Config, claves: list[str], leer: bool = False) -> None:
    """Mark columns reported by `buscar` or `descubrir` as reviewed; `leer` keeps reading them."""
    guardar_revisadas(cfg, (leer_revisadas(cfg, []) or {}) | {c: leer for c in claves})
