"""Gli elementi scaduti per sempre si tolgono dalla playlist."""

from __future__ import annotations

import os
import random
import unittest
from unittest import mock

from quadretto.core import config as config_module
from quadretto.core.config import load_config, save_config, update_config
from quadretto.core.errors import AlreadyRunning
from quadretto.core.expiry import remove_expired
from quadretto.core.lock import shared_lock_file
from quadretto.core.registry import PluginRegistry
from quadretto.core.runner import SETTINGS_FILE, STATE_FILE, Outcome, Runner
from quadretto.core.state import load_state

from .support import FakeDisplay, TempDirTestCase, at, config_with, item

TODAY = at(10).date()  # 2026-12-11


def countdown(item_id: str, date: str, **extra) -> dict:
    return item(item_id, "countdown", settings={"date": date}, **extra)


def board(item_id: str, until: str) -> dict:
    return item(item_id, "board", settings={"until": until})


class ExpiryTest(TempDirTestCase):
    def setUp(self):
        super().setUp()
        self.path = self.tmp / SETTINGS_FILE
        self.registry = PluginRegistry()

    def configure(self, *items, **general):
        save_config(self.path, config_with(*items, **general))

    def ids(self):
        return [entry.id for entry in load_config(self.path).items]

    def test_only_what_is_over_for_good_is_removed(self):
        self.configure(
            countdown("ieri", "2026-12-10"), countdown("oggi", "2026-12-11"), countdown("domani", "2026-12-12"),
            board("avviso-vecchio", "2026-12-10"), board("avviso-oggi", "2026-12-11"), board("sempre", ""),
            countdown("spento", "2026-01-01", enabled=False), item("data", "today"), item("foto", "photos"),
        )
        self.assertEqual(remove_expired(self.registry, self.path, TODAY), ["ieri", "avviso-vecchio", "spento"])
        self.assertEqual(self.ids(), ["oggi", "domani", "avviso-oggi", "sempre", "data", "foto"])

    def test_what_cannot_be_checked_is_kept(self):
        self.configure(item("x", "sconosciuto"), countdown("guasto", "non-una-data"))
        with self.assertLogs("quadretto.core.expiry", "WARNING"):
            self.assertEqual(remove_expired(self.registry, self.path, TODAY), [])
        self.assertEqual(self.ids(), ["x", "guasto"])

    def test_nothing_expired_means_nothing_written(self):
        self.configure(countdown("domani", "2026-12-12"))
        with mock.patch.object(config_module, "write_json") as write:
            remove_expired(self.registry, self.path, TODAY)
        write.assert_not_called()

    def test_renderer_removes_and_moves_on_even_during_the_night_pause(self):
        display = FakeDisplay()
        runner = Runner(self.registry, display, self.tmp, random.Random(1))
        self.configure(countdown("natale", "2026-12-11"), item("data", "today"))
        runner.run_once(at(10))
        self.assertEqual(load_state(self.tmp / STATE_FILE).current_item, "natale")
        self.assertEqual(runner.run_once(at(0, 5, day=12)).outcome, Outcome.SKIPPED)
        self.assertEqual(self.ids(), ["data"])
        self.assertEqual(runner.run_once(at(7, 5, day=12)).outcome, Outcome.UPDATED)
        self.assertEqual(load_state(self.tmp / STATE_FILE).current_item, "data")

    def test_screen_still_updates_when_the_playlist_cannot_be_written(self):
        display = FakeDisplay()
        runner = Runner(self.registry, display, self.tmp, random.Random(1))
        self.configure(countdown("ieri", "2026-12-10"), item("data", "today"))
        with mock.patch.object(config_module, "write_json", side_effect=PermissionError), \
                self.assertLogs("quadretto.core.runner", "WARNING"):
            self.assertEqual(runner.run_once(at(10)).outcome, Outcome.UPDATED)

    def test_settings_are_changed_by_one_writer_at_a_time(self):
        self.configure(item("data", "today"))
        lock = self.path.with_name(f"{SETTINGS_FILE}.lock")
        with shared_lock_file(lock), self.assertRaises(AlreadyRunning), shared_lock_file(lock, timeout=0.1):
            pass
        self.assertEqual(update_config(self.path, lambda config: config).items[0].id, "data")

    @unittest.skipIf(os.name == "nt", "O_NOFOLLOW solo su POSIX")
    def test_lock_file_never_follows_a_symlink(self):
        target = self.tmp / "altrove"
        link = self.tmp / "settings.json.lock"
        link.symlink_to(target)
        with self.assertRaises(OSError), shared_lock_file(link):
            pass
        self.assertFalse(target.exists())

    def test_new_countdown_is_never_born_expired(self):
        plugin = self.registry.create("countdown")
        for today in (TODAY, TODAY.replace(year=2030, month=1, day=2)):
            with self.subTest(today):
                self.assertFalse(plugin.expired(plugin.initial_settings(today), today))
        self.assertEqual(plugin.initial_settings(TODAY), {"date": "2027-01-01"})
