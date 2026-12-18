"""Lavagna e campo di testo su più righe."""

from __future__ import annotations

import random
import unittest
from datetime import timedelta
from pathlib import Path

from PIL import Image, ImageDraw

from quadretto.core.errors import NothingToShow, SettingsError
from quadretto.core.imaging import PURE_PALETTE
from quadretto.core.plugin import RenderContext
from quadretto.core.registry import PluginRegistry
from quadretto.core.schema import MAX_TEXT_LINES, parse_field, validate_settings
from quadretto.core.text import load_font, wrap
from quadretto.plugins.board.plugin import MIN_SIZE, BoardPlugin, fit
from quadretto.web.forms import read_fields
from tests.support import at

FIELD = parse_field({"key": "msg", "type": "text", "label": "Messaggio", "default": "ciao", "max_length": 50})
DEFAULTS = {"title": "Spesa", "text": "Latte\nUova", "until": "", "align": "centre", "colour": "blue"}


def render(**changes):
    settings = {**DEFAULTS, **changes}
    context = RenderContext(size=(800, 480), now=at(10), data_dir=Path("."), state={}, rng=random.Random(1))
    return BoardPlugin().render(context, settings)


class TextFieldTest(unittest.TestCase):
    def test_newlines_are_allowed_other_control_characters_are_not(self):
        self.assertEqual(FIELD.validate("uno\ndue"), "uno\ndue")
        for bad in ("a\rb", "a\tb", "a\x00b", "a‮b", 5, None, "x" * 51):
            with self.subTest(bad), self.assertRaises(SettingsError):
                FIELD.validate(bad)

    def test_line_limit(self):
        FIELD2 = parse_field({"key": "m", "type": "text", "label": "M", "default": "", "max_length": 500})
        FIELD2.validate("\n".join("x" * 3 for _ in range(MAX_TEXT_LINES)))
        with self.assertRaises(SettingsError):
            FIELD2.validate("\n" * MAX_TEXT_LINES)

    def test_text_field_needs_a_length_limit(self):
        with self.assertRaises(SettingsError):
            parse_field({"key": "m", "type": "text", "label": "M", "default": ""})

    def test_form_converts_browser_line_breaks(self):
        values, errors = read_fields([FIELD], {"msg": "uno\r\ndue\r\n"})
        self.assertEqual((values, errors), ({"msg": "uno\ndue"}, {}))
        _, errors = read_fields([FIELD], {"msg": "a\rb"})
        self.assertIn("msg", errors)


class BoardTest(unittest.TestCase):
    def setUp(self):
        self.draw = ImageDraw.Draw(Image.new("RGB", (800, 480)))

    def test_manifest_is_valid_and_defaults_render(self):
        info = PluginRegistry().info("board")
        settings = validate_settings(info.fields, {})
        self.assertFalse(info.photographic)
        context = RenderContext(size=(800, 480), now=at(10), data_dir=Path("."), state={}, rng=random.Random(1))
        self.assertEqual(BoardPlugin().render(context, settings).size, (800, 480))

    def test_only_pure_colours_for_every_alignment_and_colour(self):
        for align in ("centre", "left"):
            for colour in ("red", "blue", "green", "orange", "black"):
                with self.subTest(align=align, colour=colour):
                    colours = {c for _, c in render(align=align, colour=colour).getcolors(1 << 20)}
                    self.assertLessEqual(colours, set(PURE_PALETTE))

    def test_empty_board_has_nothing_to_show(self):
        with self.assertRaises(NothingToShow):
            render(title="  ", text=" \n ")
        render(title="", text="Solo testo")
        render(title="Solo titolo", text="")

    def test_expiry_is_optional_and_includes_the_chosen_day(self):
        today = at(10).date()
        render(until="")
        render(until=today.isoformat())
        render(until=(today + timedelta(days=1)).isoformat())
        with self.assertRaisesRegex(NothingToShow, "scaduto"):
            render(until=(today - timedelta(days=1)).isoformat())

    def test_saved_boards_without_expiry_stay_valid(self):
        fields = PluginRegistry().info("board").fields
        self.assertEqual(validate_settings(fields, {"title": "Spesa", "text": "Latte"})["until"], "")

    def test_optional_date_accepts_only_empty_or_a_real_date(self):
        raw = {"key": "d", "type": "date", "label": "D", "default": "", "optional": True}
        field = parse_field(raw)
        self.assertEqual(read_fields([field], {"d": ""}), ({"d": ""}, {}))
        for bad in ("2027-02-30", "domani", None, 0):
            with self.subTest(bad), self.assertRaises(SettingsError):
                field.validate(bad)
        for broken in ({**raw, "optional": "si"}, {**raw, "optional": False}):
            with self.subTest(broken), self.assertRaises(SettingsError):
                parse_field(broken)

    def test_short_text_is_big_and_long_text_still_fits(self):
        big, _ = fit(self.draw, "Ciao", 720, 330)
        small, lines = fit(self.draw, "parola " * 60, 720, 330)
        self.assertGreater(big, small)
        font = load_font(small)
        self.assertTrue(all(self.draw.textlength(line, font=font) <= 720 for line in lines))

    def test_text_that_cannot_fit_is_cut_with_an_ellipsis(self):
        size, lines = fit(self.draw, "\n".join(["riga lunga abbastanza"] * 40), 720, 330)
        self.assertEqual(size, MIN_SIZE)
        self.assertTrue(lines[-1].endswith("…"))
        self.assertLessEqual(len(lines) * MIN_SIZE * 1.22, 330)

    def test_long_words_are_broken_and_blank_lines_kept(self):
        font = load_font(40)
        lines = wrap(self.draw, "x" * 200, font, 700)
        self.assertGreater(len(lines), 1)
        self.assertTrue(all(self.draw.textlength(line, font=font) <= 700 for line in lines))
        self.assertEqual(wrap(self.draw, "a\n\nb", font, 700), ["a", "", "b"])


if __name__ == "__main__":
    unittest.main()


class MagnetColourTest(unittest.TestCase):
    def test_families_keep_the_known_colours_and_new_modules_get_one(self):
        from quadretto.web.status import FIXED_MAGNETS, MAGNET_COLOURS, magnet_colour, magnet_family

        registry = PluginRegistry()
        self.assertEqual({name: magnet_colour(name, registry) for name in ("countdown", "photos", "weather", "board", "today")},
                         {"countdown": "red", "photos": "blue", "weather": "yellow", "board": "green", "today": "orange"})
        # Ogni modulo installato ha una famiglia: i parenti condividono il colore.
        self.assertTrue(set(registry.available()) <= set(FIXED_MAGNETS))
        self.assertEqual(magnet_colour("calendar", registry), magnet_colour("today", registry))
        self.assertEqual(magnet_family("sun_moon"), "Cielo")
        self.assertIsNone(magnet_family("sconosciuto"))
        self.assertIn(magnet_colour("sconosciuto", registry), MAGNET_COLOURS)

    def test_every_installed_module_has_a_pictogram(self):
        from quadretto.web.pictograms import PICTOGRAMS, pictogram

        self.assertTrue(set(PluginRegistry().available()) <= set(PICTOGRAMS))
        self.assertEqual(str(pictogram("sconosciuto")), "")
        self.assertIn('class="pitto"', str(pictogram("photos")))
