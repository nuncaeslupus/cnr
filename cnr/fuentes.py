"""Configuration: which tables hold codes, and the read-only SQL that reads them."""

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

# A code column can store the CN in three shapes; each needs its own extraction.
FORMATOS = ("cn6", "cn7", "ean13")
_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_$#@ ]{0,127}$")


@dataclass(frozen=True)
class Fuente:
    base: str
    tabla: str
    columna: str
    formato: str = "cn6"
    esquema: str = "dbo"

    def __post_init__(self) -> None:
        for nombre in (self.base, self.esquema, self.tabla, self.columna):
            if not _IDENT.match(nombre):
                raise ValueError(f"Nombre no válido en la configuración: {nombre!r}")
        if self.formato not in FORMATOS:
            raise ValueError(f"Formato desconocido {self.formato!r}; use uno de {FORMATOS}")

    @property
    def clave(self) -> str:
        return f"{self.base}.{self.esquema}.{self.tabla}.{self.columna}".lower()

    def sql(self) -> str:
        """SELECT returning the distinct CNs (int) of this column inside [?, ?]."""
        t = f"[{self.base}].[{self.esquema}].[{self.tabla}]"
        c = f"LTRIM(RTRIM(CAST([{self.columna}] AS varchar(40))))"
        # No TRY_CONVERT: Farmatic databases run at compatibility level 100 (SQL 2008),
        # where it does not exist. CASE guarantees the CAST only sees digits.
        if self.formato == "cn6":
            digitos, filtro = c, f"LEN({c}) BETWEEN 1 AND 6"
        elif self.formato == "cn7":
            digitos, filtro = f"LEFT({c}, 6)", f"LEN({c}) = 7"
        else:
            digitos, filtro = f"SUBSTRING({c}, 7, 6)", f"{c} LIKE '847000_______'"
        expr = f"CASE WHEN {filtro} AND {c} NOT LIKE '%[^0-9]%' THEN CAST({digitos} AS int) END"
        return (
            f"SELECT DISTINCT {expr} AS cn FROM {t} WITH (NOLOCK) "
            f"WHERE {expr} BETWEEN ? AND ?"
        )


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
    # Snapshot of tables already reviewed; discovery only warns about tables not in it.
    ruta_revisadas: Path | None = None


def cargar(ruta: Path) -> Config:
    datos = tomllib.loads(ruta.read_text(encoding="utf-8"))
    con, bus, des = datos.get("conexion", {}), datos.get("busqueda", {}), datos.get("descubrir", {})
    if not con.get("servidor"):
        raise ValueError(f"Falta [conexion] servidor en {ruta}")
    if not con.get("usuario"):
        raise ValueError(f"Falta [conexion] usuario en {ruta}")
    fuentes = [Fuente(**f) for f in datos.get("fuentes", [])]
    if not fuentes:
        raise ValueError(f"No hay ninguna [[fuentes]] en {ruta}")
    bases = des.get("bases", sorted({f.base for f in fuentes}))
    for base in bases:
        if not _IDENT.match(base):
            raise ValueError(f"Nombre de base no válido: {base!r}")
    return Config(
        servidor=con["servidor"],
        usuario=con["usuario"],
        confiar_certificado=con.get("confiar_certificado", True),
        desde=bus.get("desde", 1),
        hasta=bus.get("hasta", 99_999),
        cantidad=bus.get("cantidad", 20),
        fuentes=fuentes,
        bases_descubrir=bases,
        patrones_columna=[p.lower() for p in des.get("columnas", [])],
        ignorar={i.lower() for i in des.get("ignorar", [])},
        ruta_revisadas=ruta.parent / des.get("revisadas", "tablas-revisadas.txt"),
    )


def guardar_conexion(ruta: Path, servidor: str, usuario: str) -> None:
    """Rewrite [conexion] servidor/usuario in config.toml, keeping everything else."""
    for valor in (servidor, usuario):
        if not valor.strip() or "'" in valor or "\n" in valor:
            raise ValueError(f"Valor no válido: {valor!r}")
    texto = ruta.read_text(encoding="utf-8")
    for clave, valor in (("servidor", servidor.strip()), ("usuario", usuario.strip())):
        # TOML literal string: a backslash (SERVIDOR\\INSTANCIA) is kept as is.
        patron = re.compile(rf"""^({clave}\s*=\s*)("[^"]*"|'[^']*')""", re.MULTILINE)
        if patron.search(texto):
            texto = patron.sub(lambda m: f"{m.group(1)}'{valor}'", texto, count=1)
        else:
            texto = texto.replace("[conexion]\n", f"[conexion]\n{clave} = '{valor}'\n", 1)
    ruta.write_text(texto, encoding="utf-8")


def borrar_conexion(ruta: Path) -> None:
    """Empty [conexion] servidor/usuario, so the next start asks again as on a first run."""
    texto = ruta.read_text(encoding="utf-8")
    for clave in ("servidor", "usuario"):
        patron = re.compile(rf"""^({clave}\s*=\s*)("[^"]*"|'[^']*')""", re.MULTILINE)
        texto = patron.sub(lambda m: f"{m.group(1)}''", texto, count=1)
    ruta.write_text(texto, encoding="utf-8")


def detectar_con_farmatic(ruta: Path) -> bool:
    """False once the user cleared the connection on purpose: never fill it in again by itself."""
    try:
        return tomllib.loads(ruta.read_text(encoding="utf-8")).get("conexion", {}).get("detectar", True) is not False
    except (OSError, tomllib.TOMLDecodeError):
        return True


def marcar_detectar(ruta: Path, si: bool) -> None:
    """Set [conexion] detectar, keeping everything else."""
    texto = ruta.read_text(encoding="utf-8")
    valor = "true" if si else "false"
    patron = re.compile(r"^(detectar\s*=\s*)(true|false)", re.MULTILINE)
    if patron.search(texto):
        texto = patron.sub(lambda m: m.group(1) + valor, texto, count=1)
    else:
        texto = texto.replace("[conexion]\n", f"[conexion]\ndetectar = {valor}\n", 1)
    ruta.write_text(texto, encoding="utf-8")
