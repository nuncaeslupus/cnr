"""Command line: `cnr` opens the window; `cnr buscar`, `cnr descubrir`, `cnr guardar-clave`, `cnr farmatic`."""

import argparse
import getpass
import os
import sys
from pathlib import Path

from . import __version__, bd
from .codigos import formatear
from .fuentes import cargar


def ruta_config_por_defecto() -> Path:
    # Per-machine config, outside the program folder so updates never overwrite it.
    return Path(os.environ.get("PROGRAMDATA", Path.home())) / "CNr" / "config.toml"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="cnr", description="Códigos nacionales libres para Farmatic.")
    p.add_argument("--config", type=Path, default=ruta_config_por_defecto())
    p.add_argument("--version", action="version", version=f"CNr {__version__}")
    p.add_argument("orden", nargs="?", default="ventana",
                   choices=["ventana", "buscar", "descubrir", "guardar-clave", "farmatic"])
    p.add_argument("--aceptar", action="store_true",
                   help="con «descubrir»: marca todas las tablas actuales como revisadas")
    args = p.parse_args(argv)

    if args.orden == "ventana":
        from .ventana import abrir

        return abrir(args.config)
    if args.orden == "farmatic":  # value names only, never the password
        print("\n".join(bd.diagnostico_farmatic()))
        return 0

    try:
        cfg = cargar(args.config)
        if args.orden == "guardar-clave":
            bd.guardar_clave(cfg, getpass.getpass(f"Contraseña de {cfg.usuario} en {cfg.servidor}: "))
            print("Contraseña guardada.")
            return 0
        conn = bd.conectar(cfg)
        if args.orden == "descubrir":
            if args.aceptar:
                bd.aceptar_nuevas(conn, cfg)
                print("Tablas marcadas como revisadas.")
                return 0
            nuevas = bd.descubrir(conn, cfg)
            for t in nuevas:
                print(t)
            print(f"{len(nuevas)} tablas nuevas con códigos sin revisar.", file=sys.stderr)
            return 1 if nuevas else 0
        for cn in bd.buscar(conn, cfg):
            print(formatear(cn))
        return 0
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
