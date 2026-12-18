"""Frase del giorno: validazione dell'elenco, scelta della frase, grafica e pagine della web."""

from __future__ import annotations

import datetime as dt
import random
import re
import unittest
from pathlib import Path

from quadretto.core.config import load_config
from quadretto.core.errors import NothingToShow, SettingsError
from quadretto.core.imaging import PANEL_SIZE, PURE_PALETTE
from quadretto.core.plugin import RenderContext
from quadretto.core.preview import REQUESTS_DIR
from quadretto.core.registry import PluginRegistry
from quadretto.core.schema import validate_settings
from quadretto.plugins.quotes import layout
from quadretto.plugins.quotes.plugin import QuotesPlugin, pick
from tests import test_web_app
from tests.support import at

FIELDS = PluginRegistry().info("quotes").fields
DAY = dt.date(2026, 12, 18)


def row(text="Chi ben comincia è a metà dell'opera.", author="") -> dict:
    return {"text": text, "author": author}


def rows(count: int) -> list[dict]:
    return [row(f"frase numero {n}", f"autore {n}") for n in range(count)]


def settings(*quotes, **changes) -> dict:
    return validate_settings(FIELDS, {"quotes": list(quotes), **changes})


def render(values, day=DAY, preview=False):
    now = at(10).replace(year=day.year, month=day.month, day=day.day)
    context = RenderContext(size=PANEL_SIZE, now=now, data_dir=Path("."), state={}, rng=random.Random(1),
                            preview=preview)
    return QuotesPlugin().render(context, values)


class ValidationTest(unittest.TestCase):
    def setUp(self):
        self.field = next(field for field in FIELDS if field.key == "quotes")

    def test_defaults_are_an_empty_list_and_blue(self):
        info = PluginRegistry().info("quotes")
        self.assertFalse(info.photographic)
        self.assertEqual(validate_settings(FIELDS, {}), {"colour": "blue", "quotes": []})

    def test_bad_rows_and_values_are_refused(self):
        for bad in ("x", [5], [{**row(), "extra": 1}], [row("a" * 141)], [row(author="a" * 41)],
                    [row("due\nrighe")], [row(author="x\r")], [row("a\x00b")], [row()] * 101, [row(text=7)]):
            with self.subTest(str(bad)[:60]), self.assertRaises(SettingsError):
                self.field.validate(bad)
        with self.assertRaises(SettingsError):
            settings(colour="viola")

    def test_a_missing_key_takes_the_default(self):
        self.assertEqual(self.field.validate([{"text": "a"}]), [row("a")])

    def test_limits_are_accepted(self):
        self.assertEqual(len(self.field.validate([row("a" * 140, "b" * 40)] * 100)), 100)

    def test_check_refuses_empty_text(self):
        plugin = QuotesPlugin()
        self.assertEqual(plugin.check(settings(row()), DAY), [])
        self.assertTrue(plugin.check(settings(row("   ")), DAY))


class PickTest(unittest.TestCase):
    def test_every_cycle_shows_all_quotes_once(self):
        for count in (1, 2, 3, 4, 7, 20):
            quotes = rows(count)
            for cycle_start in (DAY.toordinal() // count * count, DAY.toordinal() // count * count + count):
                with self.subTest(count=count, start=cycle_start):
                    shown = [pick(quotes, dt.date.fromordinal(cycle_start + n))["text"] for n in range(count)]
                    self.assertEqual(sorted(shown), sorted(quote["text"] for quote in quotes))

    def test_never_the_same_quote_two_days_in_a_row(self):
        for count in (2, 3, 4, 5, 9):
            quotes = rows(count)
            shown = [pick(quotes, DAY + dt.timedelta(days=n))["text"] for n in range(count * 40)]
            with self.subTest(count=count):
                self.assertTrue(all(a != b for a, b in zip(shown, shown[1:])))

    def test_a_single_quote_is_always_shown(self):
        self.assertEqual(pick(rows(1), DAY)["text"], "frase numero 0")

    def test_same_day_same_quote_and_order_changes_between_cycles(self):
        quotes = rows(8)
        self.assertEqual(pick(quotes, DAY), pick(quotes, DAY))
        first = [pick(quotes, DAY + dt.timedelta(days=n))["text"] for n in range(8)]
        second = [pick(quotes, DAY + dt.timedelta(days=n + 8 * 3))["text"] for n in range(8)]
        self.assertNotEqual(first, second)

    def test_order_depends_on_content_and_not_on_position(self):
        quotes = rows(6)
        reordered = list(reversed(quotes))
        for n in range(12):
            day = DAY + dt.timedelta(days=n)
            self.assertEqual(pick(quotes, day), pick(reordered, day))

    def test_identical_rows_do_not_break_the_choice(self):
        self.assertEqual(pick([row("uguale")] * 5, DAY)["text"], "uguale")


class RenderTest(unittest.TestCase):
    def test_empty_list_has_nothing_to_show(self):
        with self.assertRaises(NothingToShow):
            render(settings())

    def test_rows_without_text_written_by_hand_are_ignored(self):
        values = {"colour": "red", "quotes": [row("   "), row("")]}
        with self.assertRaises(NothingToShow):
            render(values)
        values["quotes"].append(row("Ciao", "Nonna"))
        self.assertEqual(render(values).size, PANEL_SIZE)

    def test_only_pure_panel_colours_and_same_input_same_picture(self):
        for colour in ("red", "blue", "green", "orange", "black"):
            values = settings(row(author="Proverbio"), colour=colour)
            with self.subTest(colour):
                image = render(values)
                self.assertEqual(image.size, PANEL_SIZE)
                self.assertLessEqual({c for _, c in image.getcolors(1 << 20)}, set(PURE_PALETTE))
                self.assertEqual(image.tobytes(), render(values).tobytes())

    def test_preview_shows_the_same_quote_as_the_panel(self):
        values = settings(*rows(5))
        self.assertEqual(render(values).tobytes(), render(values, preview=True).tobytes())

    def test_the_picture_changes_with_the_day(self):
        values = settings(*rows(5))
        self.assertNotEqual(render(values).tobytes(), render(values, DAY + dt.timedelta(days=1)).tobytes())

    def test_extreme_texts_stay_inside_the_screen(self):
        for text, author in (("a" * 140, "b" * 40), ("Anticostituzionalissimamente" * 5, ""), ("Ciao", "Nonna"),
                             (("parola " * 20).strip(), "Un autore con un nome molto lungo, sì")):
            with self.subTest(text[:20]):
                image = render(settings(row(text, author)))
                self.assertEqual(image.size, PANEL_SIZE)
                bottom_strip = image.crop((0, PANEL_SIZE[1] - 8, PANEL_SIZE[0], PANEL_SIZE[1]))
                self.assertEqual(len(bottom_strip.getcolors()), 1)  # niente testo sul bordo inferiore

    def test_layout_uses_the_text_and_the_author(self):
        without = layout.quote(PANEL_SIZE, "Ciao", "", layout.BLACK)
        with_author = layout.quote(PANEL_SIZE, "Ciao", "Nonna", layout.BLACK)
        self.assertNotEqual(without.tobytes(), with_author.tobytes())

    def test_never_expires(self):
        self.assertFalse(QuotesPlugin().expired(settings(row()), dt.date(2100, 1, 1)))

    def test_describe_row(self):
        key, title, detail = QuotesPlugin().describe_row("quotes", row("Ciao", "Nonna"))
        self.assertEqual((title, detail), ("Ciao", "Nonna"))
        self.assertIsNotNone(key)


class ListPagesTest(test_web_app.WebTestCase):
    def setUp(self):
        super().setUp()
        self.login()
        self.post("/playlist/aggiungi", {"plugin": "quotes"})
        self.item_id = self.item().id
        self.base = f"/playlist/{self.item_id}/elenco/quotes"

    def item(self):
        return next(i for i in load_config(self.data / "settings.json").items if i.plugin == "quotes")

    def texts(self):
        return [quote["text"] for quote in self.item().settings["quotes"]]

    def form(self, text="Ciao", author=""):
        return {"r_text": text, "r_author": author}

    def page(self):
        return self.get(f"/playlist/{self.item_id}").get_data(as_text=True)

    def refs(self):
        return re.findall(r"/elenco/quotes/([0-9a-f]{16})\"", self.page())

    def test_add_edit_remove(self):
        self.assertEqual(self.post(self.base, self.form("Beta", "Nonna")).status_code, 303)
        self.post(self.base, self.form("Alfa"))
        self.assertEqual(self.texts(), ["Beta", "Alfa"])
        page = self.page()
        self.assertLess(page.index("<strong>Alfa"), page.index("<strong>Beta"))  # in ordine alfabetico
        beta = self.refs()[1]
        self.assertIn('value="Beta"', self.get(f"{self.base}/{beta}").get_data(as_text=True))
        self.post(f"{self.base}/{beta}", self.form("Beta due", "Nonno"))
        self.assertEqual(self.texts(), ["Beta due", "Alfa"])
        self.post(f"{self.base}/{self.refs()[1]}/elimina")
        self.assertEqual(self.texts(), ["Alfa"])
        self.assertTrue((self.data / REQUESTS_DIR / self.item_id).exists())

    def test_bad_rows_are_refused_and_text_is_escaped(self):
        for bad in (self.form(""), self.form("   "), self.form("a" * 141), self.form(author="a" * 41),
                    self.form("due\r\nrighe")):
            with self.subTest(str(bad)[:50]):
                self.post(self.base, bad)
                self.assertEqual(self.texts(), [])
        self.post(self.base, self.form("<b>x</b>", "<i>y</i>"))
        page = self.page()
        self.assertNotIn("<b>x</b>", page)
        self.assertNotIn("<i>y</i>", page)

    def test_the_list_is_capped(self):
        for n in range(101):
            self.post(self.base, self.form(f"frase {n}"))
        self.assertEqual(len(self.texts()), 100)

    def test_csrf_login_and_unknown_targets(self):
        self.assertEqual(self.post(self.base, self.form(), csrf=False).status_code, 400)
        self.assertEqual(self.post("/playlist/foto/elenco/quotes", self.form()).status_code, 404)
        self.assertEqual(self.post(f"/playlist/{self.item_id}/elenco/colour", self.form()).status_code, 404)
        self.post("/esci")
        self.assertEqual(self.post(self.base, self.form()).status_code, 401)
        self.assertEqual(self.texts(), [])


if __name__ == "__main__":
    unittest.main()
