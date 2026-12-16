import pytest

from cnr.codigos import codigos_libres, digito_control, formatear


@pytest.mark.parametrize("ean", ["8470007383109", "8470007390602"])
def test_check_digit_matches_real_barcodes(ean):
    assert digito_control(int(ean[6:12])) == int(ean[-1])


def test_check_digit_matches_ean13_for_every_code():
    def ean13(cn):
        s = f"847000{cn:06d}"
        return (10 - sum(int(d) * (1 if i % 2 == 0 else 3) for i, d in enumerate(s)) % 10) % 10

    assert all(digito_control(cn) == ean13(cn) for cn in range(0, 1_000_000, 7))


def test_format_pads_to_six_digits():
    assert formatear(738310) == "738310.9"
    assert formatear(42).startswith("000042.")


def test_free_codes_skip_used_and_stop_at_quantity():
    assert codigos_libres({1, 2, 4}, 1, 10, 3) == [3, 5, 6]


def test_free_codes_respect_upper_bound():
    assert codigos_libres(set(range(1, 10)), 1, 10, 5) == [10]


@pytest.mark.parametrize("desde,hasta", [(10, 5), (-1, 5), (1, 1_000_000)])
def test_invalid_range_fails_loudly(desde, hasta):
    with pytest.raises(ValueError):
        codigos_libres(set(), desde, hasta, 1)


def test_sql_browser_reply_is_parsed():
    from cnr.bd import _instancias

    r = "ServerName;SRV1;InstanceName;MSSQLSERVER;IsClustered;No;Version;13.0;tcp;1433;;" \
        "ServerName;SRV2;InstanceName;FARMATIC;IsClustered;No;Version;13.0;tcp;1500;;"
    assert _instancias(r) == ["SRV1", "SRV2\\FARMATIC"]


class _Cursor:
    """Stands in for a pyodbc cursor: every source returns the same used codes in range."""

    def __init__(self, usados):
        self.usados, self.filas = usados, []

    def execute(self, sql, desde=None, hasta=None):
        self.filas = [(c,) for c in self.usados if desde is not None and desde <= c <= hasta]

    def fetchall(self):
        return self.filas


class _Conn:
    def __init__(self, usados):
        self.usados = usados

    def cursor(self):
        return _Cursor(self.usados)


def test_next_batch_continues_after_the_last_code_shown(monkeypatch, tmp_path):
    from pathlib import Path
    from cnr import bd
    from cnr.fuentes import cargar

    ejemplo = (Path(__file__).parent.parent / "config.ejemplo.toml").read_text(encoding="utf-8")
    ruta = tmp_path / "config.toml"
    ruta.write_text(ejemplo.replace('servidor = ""', 'servidor = "x"', 1)
                    .replace('usuario = ""', 'usuario = "y"', 1), encoding="utf-8")
    cfg = cargar(ruta)
    monkeypatch.setattr(bd, "leer_columnas", lambda conn, cfg: [])
    monkeypatch.setattr(bd, "fuentes_nuevas", lambda columnas, cfg: [])
    conn = _Conn({2, 3, 25})
    primera = bd.buscar(conn, cfg)
    segunda = bd.buscar(conn, cfg, despues_de=primera[-1])
    assert primera[0] == 1 and len(primera) == cfg.cantidad
    assert segunda[0] > primera[-1] and 25 not in segunda
    assert bd.buscar(conn, cfg, despues_de=cfg.hasta) == []
