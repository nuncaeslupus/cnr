"""Configuration: which tables hold codes, and the read-only SQL that reads them."""

import os
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from .codigos import CN_MAX


def citar(nombre: str) -> str:
    """A name as an SQL Server delimited identifier, whatever characters it has."""
    return "[" + nombre.replace("]", "]]") + "]"


@dataclass(frozen=True)
class Fuente:
    base: str
    tabla: str
    columna: str
    esquema: str = "dbo"

    def __post_init__(self) -> None:
        for nombre in (self.base, self.esquema, self.tabla, self.columna):
            if not isinstance(nombre, str) or not 0 < len(nombre) <= 128:
                raise ValueError(f"Nombre no válido en la configuración: {nombre!r}")

    @property
    def clave(self) -> str:
        return f"{self.base}.{self.esquema}.{self.tabla}.{self.columna}".lower()

    def sql(self) -> str:
        """SELECT returning the distinct CNs (int) of this column inside [?, ?].

        A column can store the CN as 6 digits, 7 (with its check digit) or a 847000 EAN-13. The
        lengths never overlap, so every column is read for all three. v is the value as text and
        c is v without the ".00" a decimal column adds.
        """
        # No TRY_CONVERT: Farmatic databases run at compatibility level 100 (SQL 2008),
        # where it does not exist. CASE guarantees the CAST only sees digits.
        return (
            "SELECT DISTINCT cn FROM (SELECT CASE "
            "WHEN c LIKE '%[^0-9]%' THEN NULL "
            "WHEN LEN(c) BETWEEN 1 AND 6 THEN CAST(c AS int) "
            "WHEN LEN(c) = 7 THEN CAST(LEFT(c, 6) AS int) "
            "WHEN c LIKE '847000_______' THEN CAST(SUBSTRING(c, 7, 6) AS int) END AS cn "
            "FROM (SELECT CASE WHEN v LIKE '%.%[^0]%' THEN v "
            "ELSE LEFT(v, CHARINDEX('.', v + '.') - 1) END AS c "
            f"FROM (SELECT LTRIM(RTRIM(CAST({citar(self.columna)} AS varchar(40)))) AS v "
            f"FROM {citar(self.base)}.{citar(self.esquema)}.{citar(self.tabla)} WITH (NOLOCK)"
            ") AS x) AS y) AS z WHERE cn BETWEEN ? AND ?"
        )


# Part of the program, not of config.toml, so an update corrects them on every PC. They are the
# same in every Farmatic; config.toml can add sources or ignore any of these.
FUENTES = (
    Fuente("Farmatic", "Articu", "IdArticu"),
    Fuente("Farmatic", "Impor", "Codigo"),  # external databases
    Fuente("Farmatic", "Sinonimo", "Sinonimo"),
    Fuente("Farmatic", "ArticuMonoDosis", "IdElemAux"),
    Fuente("Farmatic", "GS1Registro", "CN"),
    # The Consejo catalogue (BOT Plus): a CN here is a real product even if the pharmacy
    # does not have it yet.
    Fuente("Consejo", "ESPEPARA", "CODIGO"),
)
# Column names that look like a code, to notice code columns nobody has reviewed.
PATRONES = ("*codigo*", "*idarticu*", "*sinonimo*", "*nacional*", "cn", "*_cn", "cn_*", "*ean*")


@dataclass
class Config:
    servidor: str
    usuario: str = ""
    confiar_certificado: bool = True
    desde: int = 1
    hasta: int = 99_999
    cantidad: int = 20
    fuentes: list[Fuente] = field(default_factory=list)
    bases_descubrir: list[str] = field(default_factory=list)
    patrones_columna: list[str] = field(default_factory=list)
    ignorar: set[str] = field(default_factory=set)
    # Snapshot of columns already reviewed; discovery only warns about columns not in it.
    ruta_revisadas: Path | None = None

    def ignorada(self, base: str, esquema: str, tabla: str, columna: str) -> bool:
        """Whether the column, its table or its whole database is in `ignorar`."""
        claves = (base, f"{base}.{esquema}.{tabla}", f"{base}.{esquema}.{tabla}.{columna}")
        return any(c.lower() in self.ignorar for c in claves)


def _datos(texto: str, ruta: Path) -> dict:
    try:
        datos = tomllib.loads(texto)
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f"El fichero de configuración {ruta} tiene un error: {exc}\n\n"
                         "Corríjalo, o bórrelo para que CNr lo cree de nuevo.") from exc
    for seccion in ("conexion", "busqueda", "descubrir"):
        if not isinstance(datos.get(seccion, {}), dict):
            raise ValueError(f"[{seccion}] no es una sección en {ruta}")
    return datos


def _texto(ruta: Path) -> str:
    return ruta.read_text(encoding="utf-8-sig")  # Notepad may add a BOM


def escribir(ruta: Path, texto: str) -> None:
    """Replace the file in one step, so a crash never leaves it half written."""
    nuevo = ruta.with_name(ruta.name + ".tmp")
    nuevo.write_text(texto, encoding="utf-8")
    os.replace(nuevo, ruta)


def leer_conexion(ruta: Path) -> dict:
    """The raw [conexion] values; empty without a file. ValueError if the file does not parse."""
    return _datos(_texto(ruta), ruta).get("conexion", {}) if ruta.exists() else {}


def _fuente(datos: dict) -> Fuente:
    # `formato` was needed up to CNr 0.2; now every column is read for every format.
    datos = {k: v for k, v in datos.items() if k != "formato"}
    faltan = {"base", "tabla", "columna"} - datos.keys()
    sobran = datos.keys() - {"base", "tabla", "columna", "esquema"}
    if faltan or sobran:
        raise ValueError("[[fuentes]] necesita base, tabla y columna (y, si no es dbo, esquema); "
                         f"revise: {', '.join(sorted(faltan | sobran))}")
    return Fuente(**datos)


def _lista(seccion: dict, clave: str) -> list[str]:
    valor = seccion.get(clave, [])
    if not isinstance(valor, list) or not all(isinstance(v, str) and v for v in valor):
        raise ValueError(f"[descubrir] {clave} tiene que ser una lista de textos")
    return valor


def cargar(ruta: Path) -> Config:
    datos = _datos(_texto(ruta), ruta)
    con, bus, des = datos.get("conexion", {}), datos.get("busqueda", {}), datos.get("descubrir", {})
    for clave in ("servidor", "usuario"):
        if not con.get(clave) or not isinstance(con[clave], str):
            raise ValueError(f"Falta [conexion] {clave} en {ruta}")
    cfg = Config(
        servidor=con["servidor"],
        usuario=con["usuario"],
        confiar_certificado=con.get("confiar_certificado", True) is not False,
        desde=bus.get("desde", Config.desde),
        hasta=bus.get("hasta", Config.hasta),
        cantidad=bus.get("cantidad", Config.cantidad),
        patrones_columna=list(dict.fromkeys([*PATRONES, *(p.lower() for p in _lista(des, "columnas"))])),
        ignorar={i.lower() for i in _lista(des, "ignorar")},
        ruta_revisadas=ruta.parent / des.get("revisadas", "tablas-revisadas.txt"),
    )
    if any(type(n) is not int for n in (cfg.desde, cfg.hasta, cfg.cantidad)):
        raise ValueError(f"[busqueda] desde, hasta y cantidad tienen que ser números enteros en {ruta}")
    if not 0 <= cfg.desde <= cfg.hasta <= CN_MAX:
        raise ValueError(f"[busqueda] rango no válido en {ruta}: {cfg.desde}-{cfg.hasta}")
    if cfg.cantidad < 1:
        raise ValueError(f"[busqueda] cantidad tiene que ser 1 o más en {ruta}")
    propias = datos.get("fuentes", [])
    if not isinstance(propias, list) or not all(isinstance(f, dict) for f in propias):
        raise ValueError(f"Las fuentes se escriben como [[fuentes]] en {ruta}")
    # By key: files written by CNr 0.2 or earlier repeat the default sources.
    fuentes = {f.clave: f for f in (*map(_fuente, propias), *FUENTES)}
    cfg.fuentes = [f for f in fuentes.values()
                   if not cfg.ignorada(f.base, f.esquema, f.tabla, f.columna)]
    if not cfg.fuentes:
        raise ValueError(f"[descubrir] ignorar no deja ninguna tabla que leer en {ruta}")
    bases = {b.lower(): b for b in (*_lista(des, "bases"), *(f.base for f in fuentes.values()))}
    cfg.bases_descubrir = [b for clave, b in sorted(bases.items()) if clave not in cfg.ignorar]
    return cfg


def _fijar_conexion(ruta: Path, valores: dict[str, str | bool]) -> None:
    """Set these [conexion] values in config.toml, keeping every other line."""
    texto = _texto(ruta)
    antes = _datos(texto, ruta)
    lineas = texto.splitlines()
    cabecera = next((i for i, x in enumerate(lineas)
                     if re.match(r"\s*\[\s*conexion\s*\]\s*(#.*)?$", x)), None)
    if cabecera is None:
        lineas += ["", "[conexion]"]
        cabecera = len(lineas) - 1
    for clave, valor in valores.items():
        # TOML literal string: a backslash (SERVIDOR\INSTANCIA) is kept as is.
        literal = str(valor).lower() if isinstance(valor, bool) else f"'{valor}'"
        fin = next((i for i in range(cabecera + 1, len(lineas)) if re.match(r"\s*\[", lineas[i])),
                   len(lineas))
        patron = re.compile(rf"""(\s*{clave}\s*=\s*)("[^"]*"|'[^']*'|true|false)""")
        for i in range(cabecera + 1, fin):
            if m := patron.match(lineas[i]):
                lineas[i] = m.group(1) + literal + lineas[i][m.end():]
                break
        else:
            lineas.insert(cabecera + 1, f"{clave} = {literal}")
    texto = "\n".join(lineas) + "\n"
    esperado = antes | {"conexion": antes.get("conexion", {}) | valores}
    try:
        correcto = tomllib.loads(texto) == esperado
    except tomllib.TOMLDecodeError:
        correcto = False
    if not correcto:
        raise ValueError(f"No se puede cambiar [conexion] en {ruta}. Revise el fichero a mano.")
    escribir(ruta, texto)


def guardar_conexion(ruta: Path, servidor: str, usuario: str) -> None:
    """Rewrite [conexion] servidor/usuario in config.toml, keeping everything else."""
    for valor in (servidor, usuario):
        if not valor.strip() or "'" in valor or "\n" in valor:
            raise ValueError(f"Valor no válido: {valor!r}")
    _fijar_conexion(ruta, {"servidor": servidor.strip(), "usuario": usuario.strip()})


def borrar_conexion(ruta: Path) -> None:
    """Empty [conexion] servidor/usuario, so the next start asks again as on a first run."""
    _fijar_conexion(ruta, {"servidor": "", "usuario": ""})


def detectar_con_farmatic(ruta: Path) -> bool:
    """False once the user cleared the connection on purpose: never fill it in again by itself."""
    return leer_conexion(ruta).get("detectar", True) is not False


def marcar_detectar(ruta: Path, si: bool) -> None:
    """Set [conexion] detectar, keeping everything else."""
    _fijar_conexion(ruta, {"detectar": si})
