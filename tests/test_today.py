"""Data di oggi: le quattro grafiche con date di confine."""

from __future__ import annotations

import datetime as dt
import random
import unittest
from pathlib import Path

from quadretto.core.imaging import PURE_PALETTE
from quadretto.core.plugin import RenderContext
from quadretto.core.registry import PluginRegistry
from quadretto.core.schema import validate_settings
from quadretto.plugins.today.calendar_names import MONTHS, WEEKDAYS
from quadretto.plugins.today.plugin import TodayPlugin
from quadretto.plugins.today.styles import STYLES

TZ = dt.timezone(dt.timedelta(hours=1))
# 6 righe nel mese (agosto 2026), anno bisestile, ultimo giorno dell'anno, primo giorno, febbraio.
DATES = (dt.date(2026, 8, 31), dt.date(2028, 12, 31), dt.date(2027, 1, 1), dt.date(2028, 2, 29), dt.date(2026, 12, 11))


def render(day: dt.date, style: str, colour: str = "red"):
    context = RenderContext(size=(800, 480), now=dt.datetime.combine(day, dt.time(10), TZ), data_dir=Path("."),
                            state={}, rng=random.Random(1))
    return TodayPlugin().render(context, {"style": style, "colour": colour})


class TodayTest(unittest.TestCase):
    def test_manifest_defaults_and_styles_match(self):
        info = PluginRegistry().info("today")
        self.assertFalse(info.photographic)
        choices = next(field for field in info.fields if field.key == "style").choices
        self.assertEqual(set(choices), set(STYLES))
        self.assertEqual(validate_settings(info.fields, {}), {"style": "page", "colour": "red"})

    def test_every_style_and_date_uses_only_pure_colours(self):
        for style in STYLES:
            for day in DATES:
                with self.subTest(style=style, day=day):
                    image = render(day, style, "black" if day.day == 1 else "orange")
                    self.assertEqual(image.size, (800, 480))
                    self.assertLessEqual({c for _, c in image.getcolors(1 << 20)}, set(PURE_PALETTE))

    def test_styles_look_different_and_change_with_the_day(self):
        images = {style: render(DATES[-1], style).tobytes() for style in STYLES}
        self.assertEqual(len(set(images.values())), len(STYLES))
        for style in STYLES:
            self.assertNotEqual(render(DATES[-1], style).tobytes(), render(DATES[-1] + dt.timedelta(days=1), style).tobytes())

    def test_names_cover_every_weekday_and_month(self):
        self.assertEqual((len(WEEKDAYS), len(MONTHS)), (7, 12))
        self.assertEqual(WEEKDAYS[dt.date(2026, 12, 11).weekday()], "Venerdì")

    def test_month_grid_stays_inside_the_screen(self):
        from PIL import ImageChops

        image = render(dt.date(2026, 8, 31), "month").convert("RGB")
        bottom = image.crop((0, 470, 800, 480))
        blank = bottom.copy()
        blank.paste((255, 255, 255), (0, 0, 800, 10))
        # La tela è bianca: l'ultima fascia di 10 pixel deve restare vuota anche con sei righe di giorni.
        self.assertIsNone(ImageChops.difference(bottom, blank).getbbox())


if __name__ == "__main__":
    unittest.main()
