import datetime as dt
import random
import unittest

from PIL import Image

from quadretto.__main__ import main
from quadretto.core.config import save_config
from quadretto.core.errors import NothingToShow
from quadretto.core.imaging import PANEL_SIZE
from quadretto.core.plugin import RenderContext
from quadretto.core.registry import PluginRegistry
from quadretto.core.schema import validate_settings
from quadretto.plugins.countdown.plugin import long_date

from .support import TempDirTestCase, at, config_with, item


class CountdownTest(TempDirTestCase):
    def render(self, date, **settings):
        registry = PluginRegistry()
        values = validate_settings(registry.info("countdown").fields, {"date": date, **settings})
        context = RenderContext(PANEL_SIZE, at(10), self.tmp, {}, random.Random(1))
        return registry.create("countdown").render(context, values)

    def test_future_today_and_past(self):
        future = self.render("2026-12-25", title="Natale è vicino " * 3)
        today = self.render("2026-12-11", title="")
        self.assertEqual((future.size, today.size), (PANEL_SIZE, PANEL_SIZE))
        self.assertNotEqual(future.tobytes(), self.render("2026-12-26").tobytes())
        with self.assertRaises(NothingToShow):
            self.render("2026-12-10")

    def test_italian_date(self):
        self.assertEqual(long_date(dt.date(2027, 1, 1)), "1° gennaio 2027")
        self.assertEqual(long_date(dt.date(2026, 12, 25)), "25 dicembre 2026")


class CliTest(TempDirTestCase):
    def test_run_with_png_display(self):
        tomorrow_year = dt.date.today().year + 1
        data = self.tmp / "data"
        save_config(
            data / "settings.json",
            config_with(item("nye", "countdown", settings={"date": f"{tomorrow_year}-01-01"})),
        )
        with self.assertLogs("quadretto", "INFO"):
            self.assertEqual(main(["--data-dir", str(data), "run", "--display", "png"]), 0)
        with Image.open(data / "current.png") as preview:
            self.assertEqual(preview.size, PANEL_SIZE)

    def test_refresh_request_from_the_web_forces_a_change_and_is_consumed(self):
        tomorrow_year = dt.date.today().year + 1
        data = self.tmp / "data"
        save_config(data / "settings.json", config_with(
            item("a", "countdown", settings={"date": f"{tomorrow_year}-01-01"}),
            item("b", "countdown", settings={"date": f"{tomorrow_year}-02-01"}),
        ))
        with self.assertLogs("quadretto", "INFO"):
            main(["--data-dir", str(data), "run", "--display", "png"])
        first = (data / "state.json").read_text(encoding="utf-8")
        self.assertIn('"current_item": "a"', first)
        # Senza richiesta l'elemento corrente non è scaduto: nessun cambio (e comunque meno di 180 s).
        (data / "refresh-request").write_text("x", encoding="ascii")
        with self.assertLogs("quadretto", "INFO") as logs:
            main(["--data-dir", str(data), "run", "--display", "png"])
        self.assertFalse((data / "refresh-request").exists())
        self.assertTrue(any("richiesta di aggiornamento" in line for line in logs.output))
        self.assertTrue(any("180 s" in line for line in logs.output))

    def test_preview_rejects_bad_settings(self):
        out = self.tmp / "x.png"
        for settings in ('{"date": "domani"}', "{", '{"unknown": 1}'):
            with self.subTest(settings=settings), self.assertLogs("quadretto", "ERROR"):
                code = main(["--data-dir", str(self.tmp), "preview", "countdown", "--out", str(out),
                             "--settings", settings])
            self.assertEqual(code, 1)
        self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
