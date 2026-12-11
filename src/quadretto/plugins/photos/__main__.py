"""Gestione delle foto da riga di comando (utile finché non c'è l'interfaccia web).

    python -m quadretto.plugins.photos [--data-dir D] add file...
    python -m quadretto.plugins.photos [--data-dir D] list
    python -m quadretto.plugins.photos [--data-dir D] remove <id>
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from quadretto.core.errors import QuadrettoError
from quadretto.core.paths import default_data_dir, plugin_data_dir

from .library import PhotoLibrary

log = logging.getLogger("quadretto.photos")


def _add(library: PhotoLibrary, args: argparse.Namespace) -> int:
    failed = 0
    for path in args.files:
        try:
            with path.open("rb") as source:
                print(f"{library.add(source)}  {path.name}")
        except (QuadrettoError, OSError) as error:
            failed += 1
            reason = error if isinstance(error, QuadrettoError) else error.strerror
            log.error("%s: %s", path.name, reason)
    return 1 if failed else 0


def _list(library: PhotoLibrary, args: argparse.Namespace) -> int:
    for photo_id in library.ids():
        print(photo_id)
    return 0


def _remove(library: PhotoLibrary, args: argparse.Namespace) -> int:
    library.remove(args.id)
    return 0


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(prog="quadretto.plugins.photos", description="Foto del quadretto")
    parser.add_argument("--data-dir", type=Path, default=default_data_dir())
    commands = parser.add_subparsers(dest="command", required=True)
    add = commands.add_parser("add", help="aggiunge foto")
    add.add_argument("files", nargs="+", type=Path)
    add.set_defaults(handler=_add)
    commands.add_parser("list", help="elenca le foto").set_defaults(handler=_list)
    remove = commands.add_parser("remove", help="elimina una foto")
    remove.add_argument("id")
    remove.set_defaults(handler=_remove)

    args = parser.parse_args(argv)
    try:
        return args.handler(PhotoLibrary(plugin_data_dir(args.data_dir, "photos")), args)
    except QuadrettoError as error:
        log.error("%s", error)
        return 1


if __name__ == "__main__":
    sys.exit(main())
