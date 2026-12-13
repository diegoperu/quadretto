"""Ricorrenze: campo elenco, scelta di cosa mostrare, grafiche e pagine."""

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
from quadretto.core.schema import parse_field, validate_settings
from quadretto.plugins.recurrences import layout
from quadretto.plugins.recurrences.plugin import RecurrencesPlugin, next_date, upcoming
from tests import test_web_app
from tests.support import at

FIELDS = PluginRegistry().info("recurrences").fields
TODAY = at(10).date()  # 2026-12-11


def entry(name="Marco", day=14, month=12, kind="birthday", year=2018) -> dict:
    return {"kind": kind, "name": name, "day": day, "month": str(month), "year": year}


def settings(*entries, **changes) -> dict:
    return validate_settings(FIELDS, {"christmas": False, "new_year": False, "entries": list(entries), **changes})


def render(values, memory=None, preview=False, now=None):
    context = RenderContext(size=PANEL_SIZE, now=now or at(10), data_dir=Path("."),
                            state={} if memory is None else memory, rng=random.Random(1), preview=preview)
    return RecurrencesPlugin().render(context, values)


class ListFieldTest(unittest.TestCase):
    def setUp(self):
        self.field = next(field for field in FIELDS if field.key == "entries")

    def test_rows_are_validated_one_by_one(self):
        for bad in ("x", [5], [{**entry(), "extra": 1}], [entry(day=32)], [entry(month=13)], [entry(year=1800)],
                    [entry(name="a" * 31)], [entry(name="a\nb")], [entry()] * 51):
            with self.subTest(str(bad)[:60]), self.assertRaises(SettingsError):
                self.field.validate(bad)
        self.assertEqual(self.field.validate([entry(year="")])[0]["year"], "")

    def test_default_is_never_shared(self):
        first = validate_settings(FIELDS, {})["entries"]
        first.append("sporco")
        self.assertEqual(validate_settings(FIELDS, {})["entries"], [])

    def test_no_lists_inside_lists(self):
        inner = {"key": "a", "type": "list", "label": "A", "default": [], "max_items": 3,
                 "fields": [{"key": "b", "type": "bool", "label": "B", "default": True}]}
        parse_field(inner)
        for broken in ({**inner, "fields": [inner]}, {**inner, "max_items": 0}, {**inner, "max_items": 1000},
                       {**inner, "fields": []}):
            with self.subTest(str(broken)[:80]), self.assertRaises(SettingsError):
                parse_field(broken)


class PluginTest(unittest.TestCase):
    def test_next_date_includes_today_and_handles_leap_day(self):
        self.assertEqual(next_date(TODAY, 12, 11), TODAY)
        self.assertEqual(next_date(TODAY, 12, 10), dt.date(2027, 12, 10))
        self.assertEqual(next_date(TODAY, 2, 29), dt.date(2027, 2, 28))
        self.assertEqual(next_date(dt.date(2028, 1, 1), 2, 29), dt.date(2028, 2, 29))

    def test_shown_only_within_the_notice(self):
        render(settings(entry(day=18)))
        with self.assertRaises(NothingToShow):
            render(settings(entry(day=19)))
        render(settings(christmas=True))  # 14 giorni, anticipo 30
        with self.assertRaises(NothingToShow):
            render(settings(new_year=True))  # 21 giorni, anticipo 10
        with self.assertRaises(NothingToShow):
            render(settings())

    def test_one_per_turn_starting_from_today_each_day(self):
        values = settings(entry("Dopo", day=15), entry("Oggi", day=11))
        memory, seen = {}, []
        for _ in range(3):
            render(values, memory)
            seen.append(memory["last"].rsplit(":", 1)[1])
        self.assertEqual(seen, ["Oggi", "Dopo", "Oggi"])
        render(values, memory, now=at(10, day=12))
        self.assertEqual(memory["last"].rsplit(":", 1)[1], "Dopo")

    def test_preview_shows_the_next_one_even_far_away_without_advancing(self):
        memory = {}
        render(settings(entry(month=6)), memory, preview=True)
        self.assertEqual(memory, {})
        with self.assertRaises(NothingToShow):
            render(settings(), preview=True)

    def test_impossible_rows_written_by_hand_are_skipped(self):
        self.assertEqual(len(upcoming(settings(entry(), entry(day=31, month=4), entry(name=" ")), TODAY)), 1)

    def test_check_refuses_impossible_values(self):
        plugin = RecurrencesPlugin()
        self.assertEqual(plugin.check(settings(entry(), entry(day=29, month=2, year="")), TODAY), [])
        for bad in (entry(name="  "), entry(day=31, month=4), entry(day=29, month=2, year=2019), entry(year=2030)):
            with self.subTest(bad):
                self.assertTrue(plugin.check(settings(bad), TODAY))

    def test_never_expires(self):
        self.assertFalse(RecurrencesPlugin().expired(settings(entry()), dt.date(2099, 1, 1)))


class GraphicsTest(unittest.TestCase):
    def test_only_pure_panel_colours_and_same_input_same_picture(self):
        day = dt.date(2027, 1, 1)
        for days in (0, 1, 12):
            for name, draw in (
                ("natale", lambda: layout.christmas(PANEL_SIZE, day, days)),
                ("capodanno", lambda: layout.new_year(PANEL_SIZE, day, days)),
                ("compleanno", lambda: layout.birthday(PANEL_SIZE, "Maximiliano Alessandrini", day, days, 1)),
                ("senza età", lambda: layout.birthday(PANEL_SIZE, "Ada", day, days, None)),
                ("altro", lambda: layout.other(PANEL_SIZE, "Anniversario", day, days)),
            ):
                with self.subTest(name, days=days):
                    image = draw()
                    self.assertEqual(image.size, PANEL_SIZE)
                    self.assertLessEqual({c for _, c in image.getcolors(1 << 20)}, set(PURE_PALETTE))
                    self.assertEqual(image.tobytes(), draw().tobytes())


class ListPagesTest(test_web_app.WebTestCase):
    def setUp(self):
        super().setUp()
        self.login()
        self.post("/playlist/aggiungi", {"plugin": "recurrences"})
        self.item_id = self.item().id
        self.base = f"/playlist/{self.item_id}/elenco/entries"

    def item(self):
        return next(i for i in load_config(self.data / "settings.json").items if i.plugin == "recurrences")

    def names(self):
        return [row["name"] for row in self.item().settings["entries"]]

    def row_form(self, name="Marco", day="14", month="3", year="2018", kind="birthday"):
        return {"r_kind": kind, "r_name": name, "r_day": day, "r_month": month, "r_year": year}

    def page(self):
        return self.get(f"/playlist/{self.item_id}").get_data(as_text=True)

    def refs(self):
        return re.findall(r"/elenco/entries/([0-9a-f]{16})\"", self.page())

    def test_add_edit_remove(self):
        self.assertEqual(self.post(self.base, self.row_form()).status_code, 303)
        self.post(self.base, self.row_form("Ada", "2", "1", ""))
        self.assertEqual(self.names(), ["Marco", "Ada"])
        page = self.page()
        self.assertLess(page.index("<strong>Ada"), page.index("<strong>Marco"))  # in ordine di calendario
        marco = self.refs()[1]
        self.assertIn('value="Marco"', self.get(f"{self.base}/{marco}").get_data(as_text=True))
        self.post(f"{self.base}/{marco}", self.row_form("Marco P", "15"))
        self.assertEqual(self.names(), ["Marco P", "Ada"])
        self.post(f"{self.base}/{self.refs()[1]}/elimina")
        self.assertEqual(self.names(), ["Ada"])
        self.assertTrue((self.data / REQUESTS_DIR / self.item_id).exists())

    def test_saving_the_other_settings_keeps_the_list(self):
        self.post(self.base, self.row_form())
        self.post(f"/playlist/{self.item_id}", {
            "enabled": "1", "duration_minutes": "30", "s_christmas": "1", "s_christmas_days": "20",
            "s_new_year_days": "5", "s_entry_days": "3"})
        saved = self.item().settings
        self.assertEqual((saved["christmas_days"], saved["new_year"]), (20, False))
        self.assertEqual(self.names(), ["Marco"])

    def test_bad_rows_are_refused_and_names_escaped(self):
        for bad in (self.row_form(name=""), self.row_form(day="31", month="4"), self.row_form(day="x"),
                    self.row_form(month="13"), self.row_form(year="2090")):
            with self.subTest(bad):
                self.post(self.base, bad)
                self.assertEqual(self.names(), [])
        self.post(self.base, self.row_form(name="<b>x</b>"))
        self.assertNotIn("<b>x</b>", self.page())

    def test_stale_reference_changes_nothing(self):
        self.post(self.base, self.row_form())
        ref = self.refs()[0]
        self.post(f"{self.base}/{ref}", self.row_form("Nuovo"))
        self.post(f"{self.base}/{ref}/elimina")
        self.assertEqual(self.names(), ["Nuovo"])
        self.assertIn("cambiata nel frattempo", self.page())

    def test_csrf_login_and_unknown_targets(self):
        self.assertEqual(self.post(self.base, self.row_form(), csrf=False).status_code, 400)
        self.assertEqual(self.post("/playlist/foto/elenco/entries", self.row_form()).status_code, 404)
        self.assertEqual(self.post(f"/playlist/{self.item_id}/elenco/christmas", self.row_form()).status_code, 404)
        self.post("/esci")
        self.assertEqual(self.post(self.base, self.row_form()).status_code, 401)
        self.assertEqual(self.names(), [])
