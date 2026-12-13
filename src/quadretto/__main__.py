"""Riga di comando.

    python -m quadretto run [--display png] [--force]     un ciclo di aggiornamento (lo avvia il timer)
    python -m quadretto plugins                            elenco dei plugin installati
    python -m quadretto preview <plugin> --out file.png    disegna un plugin senza toccare nulla
"""

from __future__ import annotations

import argparse
import json
import logging
import random
import sys
from datetime import datetime
from pathlib import Path

from .core.config import default_config
from .core.errors import AlreadyRunning, QuadrettoError
from .core.imaging import PANEL_SIZE, prepare
from .core.lock import exclusive_lock
from .core.paths import REFRESH_REQUEST_FILE, default_data_dir, plugin_data_dir
from .core.plugin import RenderContext
from .core.preview import make_previews
from .core.registry import PluginRegistry
from .core.runner import Outcome, Runner
from .core.schema import validate_settings
from .display.base import CompositeDisplay, Display
from .display.png import PngDisplay

PREVIEW_FILE = "current.png"
LOCK_FILE = "render.lock"

log = logging.getLogger("quadretto")


def _build_display(kind: str, data_dir: Path) -> Display:
    preview = PngDisplay(data_dir / PREVIEW_FILE)
    if kind == "png":
        return preview
    from .display.inky_panel import InkyDisplay

    return CompositeDisplay(InkyDisplay(), preview)


def _consume_request(data_dir: Path) -> bool:
    """Vero se c'era una richiesta di "aggiorna ora". Va chiamata con il blocco preso: se il pannello è occupato
    la richiesta resta e l'unità .path riavvia il renderer appena il giro in corso finisce."""
    try:
        (data_dir / REFRESH_REQUEST_FILE).unlink()
    except FileNotFoundError:
        return False
    log.info("richiesta di aggiornamento dall'interfaccia web")
    return True


def _run(args: argparse.Namespace) -> int:
    try:
        with exclusive_lock(args.data_dir / LOCK_FILE):
            force = _consume_request(args.data_dir) or args.force
            runner = Runner(PluginRegistry(), _build_display(args.display, args.data_dir), args.data_dir)
            result = runner.run_once(datetime.now().astimezone(), force=force)
    except AlreadyRunning as busy:
        log.info("%s", busy)
        return 0
    log.info("%s: %s", result.outcome.value, result.detail)
    return 1 if result.outcome is Outcome.FAILED else 0


def _plugins(args: argparse.Namespace) -> int:
    for info in PluginRegistry().available().values():
        print(f"{info.id} {info.version} - {info.name}: {info.description}")
    return 0


def _preview(args: argparse.Namespace) -> int:
    registry = PluginRegistry()
    info = registry.info(args.plugin)
    settings = validate_settings(info.fields, json.loads(args.settings))
    context = RenderContext(
        size=PANEL_SIZE,
        now=datetime.now().astimezone(),
        data_dir=plugin_data_dir(args.data_dir, info.id),
        state={},
        rng=random.Random(),
        preview=True,
    )
    image = registry.create(info.id).render(context, settings)
    PngDisplay(args.out).show(prepare(image, default_config().display, info.photographic), False)
    log.info("anteprima salvata in %s", args.out)
    return 0


def _previews(args: argparse.Namespace) -> int:
    made = make_previews(PluginRegistry(), args.data_dir, datetime.now().astimezone(), random.Random())
    log.info("anteprime disegnate: %d", made)
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="quadretto", description="Cornice e-ink a plugin")
    parser.add_argument(
        "--data-dir", type=Path, default=default_data_dir(),
        help="cartella di impostazioni, stato e foto",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    run = commands.add_parser("run", help="esegue un ciclo di aggiornamento")
    run.add_argument("--display", choices=("inky", "png"), default="inky")
    run.add_argument("--force", action="store_true", help="passa subito all'elemento successivo")
    run.set_defaults(handler=_run)

    commands.add_parser("plugins", help="elenca i plugin").set_defaults(handler=_plugins)

    preview = commands.add_parser("preview", help="disegna un plugin in un file PNG")
    preview.add_argument("plugin")
    preview.add_argument("--out", type=Path, required=True)
    preview.add_argument("--settings", default="{}", help="impostazioni del plugin in JSON")
    preview.set_defaults(handler=_preview)

    commands.add_parser(
        "previews", help="disegna le anteprime chieste dall'interfaccia web (senza toccare il pannello)"
    ).set_defaults(handler=_previews)
    return parser


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    args = _parser().parse_args(argv)
    try:
        return args.handler(args)
    except (QuadrettoError, ValueError) as error:
        log.error("%s", error)
        return 1


if __name__ == "__main__":
    sys.exit(main())
