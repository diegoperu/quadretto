"""Strumenti comuni ai test: pannello finto e plugin temporanei creati su disco."""

from __future__ import annotations

import importlib
import json
import shutil
import sys
import tempfile
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from quadretto.core.config import parse_config

ROME_WINTER = timezone(timedelta(hours=1))


def at(hour: int, minute: int = 0, day: int = 11) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=ROME_WINTER)


def config_with(*items: dict, **general):
    return parse_config({"version": 1, "playlist": list(items), **general})


def item(item_id: str, plugin: str = "solid", **extra) -> dict:
    return {"id": item_id, "plugin": plugin, **extra}


class FakeDisplay:
    def __init__(self) -> None:
        self.shown = []
        self.fail = False

    def show(self, image, upside_down: bool) -> None:
        if self.fail:
            raise OSError("pannello non raggiungibile")
        self.shown.append((image.copy(), upside_down))


SOLID = """
from PIL import Image
from quadretto.core.plugin import Plugin

class Solid(Plugin):
    def render(self, context, settings):
        context.state["count"] = context.state.get("count", 0) + 1
        return Image.new("RGB", context.size, settings["colour"])

def create_plugin():
    return Solid()
"""

BROKEN = """
from quadretto.core.plugin import Plugin

class Broken(Plugin):
    def render(self, context, settings):
        context.state["touched"] = True
        raise RuntimeError("dettaglio interno da non mostrare")

def create_plugin():
    return Broken()
"""

EMPTY = """
from quadretto.core.errors import NothingToShow
from quadretto.core.plugin import Plugin

class Empty(Plugin):
    def render(self, context, settings):
        raise NothingToShow("vuoto")

def create_plugin():
    return Empty()
"""


def manifest(plugin_id: str, **overrides) -> dict:
    data = {
        "id": plugin_id,
        "name": plugin_id,
        "version": "1",
        "description": "plugin di prova",
        "photographic": False,
        "settings": [
            {"key": "colour", "type": "choice", "label": "Colore", "default": "red",
             "choices": ["red", "blue", "black", "white"]},
        ],
    }
    data.update(overrides)
    return data


class TempDirTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="quadretto-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def plugin_package(self, plugins: dict[str, tuple[dict | str, str]]) -> str:
        """Crea un pacchetto di plugin {id: (manifest, codice)} e restituisce il suo nome importabile."""
        package = f"qtest_{uuid.uuid4().hex}"
        root = self.tmp / package
        root.mkdir()
        (root / "__init__.py").write_text("", encoding="utf-8")
        for plugin_id, (description, code) in plugins.items():
            folder = root / plugin_id
            folder.mkdir()
            (folder / "__init__.py").write_text("", encoding="utf-8")
            text = description if isinstance(description, str) else json.dumps(description)
            (folder / "manifest.json").write_text(text, encoding="utf-8")
            (folder / "plugin.py").write_text(code, encoding="utf-8")
        sys.path.insert(0, str(self.tmp))
        importlib.invalidate_caches()
        self.addCleanup(self._forget, package)
        return package

    def _forget(self, package: str) -> None:
        sys.path.remove(str(self.tmp))
        for name in [n for n in sys.modules if n == package or n.startswith(package + ".")]:
            del sys.modules[name]
