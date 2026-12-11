"""Anteprime degli elementi (D35): richiesta dalla web, disegno senza pannello né stato, pagine."""

from __future__ import annotations

import json
import random
import re
from datetime import timedelta

from PIL import Image

from quadretto.core import preview
from quadretto.core.registry import PluginRegistry
from tests.support import TempDirTestCase, at
from tests.test_web_app import WebTestCase


def write_settings(data_dir, *items):
    (data_dir / "settings.json").write_text(json.dumps({"version": 1, "playlist": list(items)}), encoding="utf-8")


COUNTDOWN = {"id": "conto-1", "plugin": "countdown", "settings": {"title": "Vacanze", "date": "2027-07-01"}}
PAST = {"id": "passato", "plugin": "countdown", "settings": {"title": "Ieri", "date": "2026-01-01"}}


class PreviewMakerTest(TempDirTestCase):
    def setUp(self):
        super().setUp()
        self.data = self.tmp
        write_settings(self.data, COUNTDOWN, PAST)

    def make(self, now=None):
        return preview.make_previews(PluginRegistry(), self.data, now or at(14, 40), random.Random(1))

    def test_request_is_consumed_and_the_image_written_without_touching_state(self):
        preview.request_preview(self.data, "conto-1")
        self.assertTrue(preview.read_status(self.data, "conto-1").pending)
        self.assertEqual(self.make(), 1)

        status = preview.read_status(self.data, "conto-1")
        self.assertFalse(status.pending)
        self.assertTrue(status.has_image)
        self.assertIsNone(status.error)
        self.assertEqual(status.made_at, at(14, 40))
        with Image.open(preview.image_path(self.data, "conto-1")) as image:
            self.assertEqual((image.size, image.mode), ((800, 480), "P"))
        self.assertFalse((self.data / "state.json").exists())
        self.assertEqual(list((self.data / preview.REQUESTS_DIR).iterdir()), [])

    def test_failure_is_reported_and_an_old_image_removed(self):
        preview.request_preview(self.data, "passato")
        folder = self.data / preview.PREVIEWS_DIR
        folder.mkdir()
        (folder / "passato.png").write_bytes(b"vecchia")
        self.assertEqual(self.make(), 0)
        status = preview.read_status(self.data, "passato")
        self.assertFalse(status.has_image)
        self.assertIn("la data è passata", status.error)

    def test_unknown_or_malformed_requests_are_dropped(self):
        folder = self.data / preview.REQUESTS_DIR
        folder.mkdir()
        for name in ("non-esiste", ".nascosto", "Maiuscolo", "a" * 40):
            (folder / name).touch()
        self.assertEqual(self.make(), 0)
        self.assertEqual(list(folder.iterdir()), [])
        self.assertFalse((self.data / preview.PREVIEWS_DIR / "non-esiste.json").exists())

    def test_previews_of_removed_items_are_pruned(self):
        folder = self.data / preview.PREVIEWS_DIR
        folder.mkdir()
        for name in ("tolto.png", "tolto.json", "conto-1.json", "altro.txt"):
            (folder / name).write_text("{}", encoding="utf-8")
        self.make()
        self.assertEqual(sorted(entry.name for entry in folder.iterdir()), ["altro.txt", "conto-1.json"])

    def test_ids_are_checked_before_becoming_file_names(self):
        for item_id in ("../settings", "a/b", "", ".x"):
            with self.subTest(item_id), self.assertRaises(ValueError):
                preview.request_preview(self.data, item_id)

    def test_broken_status_file_reads_as_no_preview(self):
        folder = self.data / preview.PREVIEWS_DIR
        folder.mkdir()
        for content in ("{", "[]", json.dumps({"made_at": "ieri", "error": None}),
                        json.dumps({"made_at": "2026-12-11T14:40:00", "error": None}),
                        json.dumps({"made_at": at(14, 0).isoformat(), "error": "x" * 1000})):
            with self.subTest(content):
                (folder / "conto-1.json").write_text(content, encoding="utf-8")
                status = preview.read_status(self.data, "conto-1")
                if status.made_at is not None:
                    self.assertEqual(status.error, "anteprima non riuscita")
                else:
                    self.assertIsNone(status.made_at)


class PreviewPagesTest(WebTestCase):
    def setUp(self):
        super().setUp()
        self.login()

    def requests(self):
        folder = self.data / preview.REQUESTS_DIR
        return sorted(entry.name for entry in folder.iterdir()) if folder.is_dir() else []

    def test_saving_or_adding_asks_for_a_preview(self):
        response = self.post("/playlist/capodanno", {"enabled": "1", "duration_minutes": "30", "s_title": "Festa",
                                                     "s_date": "2027-03-14", "s_colour": "blue"})
        self.assertTrue(response.headers["Location"].endswith("/playlist/capodanno"))
        self.assertEqual(self.requests(), ["capodanno"])
        self.post("/playlist/aggiungi", {"plugin": "countdown"})
        self.assertEqual(len(self.requests()), 2)

    def test_button_request_and_pause_between_previews(self):
        answer = self.post("/playlist/capodanno/anteprima", headers={"Accept": "application/json"})
        self.assertEqual(answer.status_code, 200)
        self.assertTrue(answer.get_json()["pending"])

        preview.make_previews(PluginRegistry(), self.data, self.now, random.Random(1))
        too_soon = self.post("/playlist/capodanno/anteprima", headers={"Accept": "application/json"})
        self.assertEqual(too_soon.status_code, 409)
        self.now += timedelta(seconds=20)
        self.assertEqual(self.post("/playlist/capodanno/anteprima").status_code, 303)

    def test_image_status_and_pages(self):
        self.assertEqual(self.get("/playlist/capodanno/anteprima.png").status_code, 404)
        preview.request_preview(self.data, "capodanno")
        preview.make_previews(PluginRegistry(), self.data, self.now, random.Random(1))

        state = self.get("/playlist/capodanno/anteprima.json").get_json()
        self.assertFalse(state["pending"])
        self.assertIsNone(state["error"])
        image = self.get(state["image"])
        self.assertEqual((image.status_code, image.mimetype), (200, "image/png"))
        image.close()

        page = self.get("/playlist/capodanno").get_data(as_text=True)
        self.assertIn("Anteprima delle 14:40", page)
        listing = self.get("/playlist").get_data(as_text=True)
        self.assertRegex(listing, re.escape("/playlist/capodanno/anteprima.png?v="))

    def test_only_existing_items_and_logged_in_users(self):
        for path in ("/playlist/non-esiste/anteprima.png", "/playlist/non-esiste/anteprima.json",
                     "/playlist/..%2Fsettings/anteprima.png"):
            with self.subTest(path):
                self.assertEqual(self.get(path).status_code, 404)
        self.assertEqual(self.post("/playlist/non-esiste/anteprima").status_code, 404)
        self.assertEqual(self.requests(), [])

        self.client.delete_cookie("quadretto", domain="quadretto.local")
        self.assertNotEqual(self.get("/playlist/capodanno/anteprima.json").status_code, 200)
        self.assertEqual(self.post("/playlist/capodanno/anteprima", csrf=False).status_code, 401)
        self.assertEqual(self.requests(), [])

    def test_request_without_csrf_is_refused(self):
        self.assertEqual(self.post("/playlist/capodanno/anteprima", csrf=False).status_code, 400)
        self.assertEqual(self.requests(), [])
