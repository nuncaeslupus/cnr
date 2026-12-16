"""National code (CN) arithmetic: check digit and free-code search."""

from collections.abc import Iterable

# Spanish CNs are the 6 digits after the fixed GS1 prefix 847000 in the EAN-13;
# the CN check digit is the EAN-13 check digit of that barcode. Universal, so a constant.
PREFIJO_EAN = "847000"
CN_MAX = 999_999


def digito_control(cn: int) -> int:
    """EAN-13 check digit of 847000 + the 6-digit CN."""
    if not 0 <= cn <= CN_MAX:
        raise ValueError(f"CN fuera de rango: {cn}")
    digits = PREFIJO_EAN + f"{cn:06d}"
    total = sum(int(d) * (1 if i % 2 == 0 else 3) for i, d in enumerate(digits))
    return (10 - total % 10) % 10


def formatear(cn: int) -> str:
    """Format a CN the way Farmatic shows it: 6 digits, dot, check digit."""
    return f"{cn:06d}.{digito_control(cn)}"


def codigos_libres(usados: Iterable[int], desde: int, hasta: int, cantidad: int) -> list[int]:
    """Lowest `cantidad` codes in [desde, hasta] not present in `usados`."""
    if not 0 <= desde <= hasta <= CN_MAX:
        raise ValueError(f"Rango no válido: {desde}-{hasta}")
    ocupados = set(usados)
    libres: list[int] = []
    for cn in range(desde, hasta + 1):
        if cn not in ocupados:
            libres.append(cn)
            if len(libres) == cantidad:
                break
    return libres
