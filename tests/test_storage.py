import json
import unittest

from quadretto.core.config import config_to_dict, default_config, load_config, parse_config, save_config
from quadretto.core.errors import AlreadyRunning, SettingsError
from quadretto.core.jsonfile import write_atomic
from quadretto.core.lock import exclusive_lock
from quadretto.core.state import State, load_state, save_state

from .support import TempDirTestCase, at, config_with, item


class ConfigTest(TempDirTestCase):
    def test_missing_file_gives_defaults(self):
        config = load_config(self.tmp / "settings.json")
        self.assertEqual(config, default_config())
        self.assertEqual(config.items, ())

    def test_round_trip(self):
        config = config_with(item("a", duration_minutes=15), order="random")
        save_config(self.tmp / "settings.json", config)
        self.assertEqual(load_config(self.tmp / "settings.json"), config)

    def test_corrupt_files_raise_and_are_left_untouched(self):
        path = self.tmp / "settings.json"
        for content in (b"{", b"\xff\xfe", b"[" * 100_000, b" " * (300 * 1024)):
            path.write_bytes(content)
            with self.subTest(content=content[:10]), self.assertRaises(SettingsError):
                load_config(path)
            self.assertEqual(path.read_bytes(), content)

    def test_invalid_structures_are_rejected(self):
        broken = [
            [],
            {"version": 2},
            {"version": True},
            {"version": 1, "extra": 1},
            {"version": 1, "order": "alfabetico"},
            {"version": 1, "playlist": [item("a"), item("a")]},
            {"version": 1, "playlist": [item("../etc")]},
            {"version": 1, "playlist": [item("a", plugin="os.path")]},
            {"version": 1, "playlist": [item("a", duration_minutes=14)]},
            {"version": 1, "playlist": [item("a", duration_minutes=1441)]},
            {"version": 1, "playlist": [item("a", settings=[1])]},
            {"version": 1, "playlist": [item(f"i{n}") for n in range(33)]},
            {"version": 1, "display": {"saturation": 2}},
            {"version": 1, "night_pause": {"start": "sera"}},
        ]
        for raw in broken:
            with self.subTest(raw=str(raw)[:80]), self.assertRaises(SettingsError):
                parse_config(raw)

    def test_serialised_form_is_json(self):
        json.dumps(config_to_dict(config_with(item("a"))))


class StateTest(TempDirTestCase):
    def test_round_trip(self):
        state = State(current_item="a", shown_at=at(10), refreshed_at=at(10), plugin_state={"a": {"n": 1}})
        save_state(self.tmp / "state.json", state)
        self.assertEqual(load_state(self.tmp / "state.json"), state)

    def test_corrupt_state_starts_over(self):
        path = self.tmp / "state.json"
        for content in ("{", "[]", '{"current_item": 3}', "null"):
            path.write_text(content, encoding="utf-8")
            with self.subTest(content=content), self.assertLogs("quadretto.core.state", "WARNING"):
                self.assertEqual(load_state(path), State())


class AtomicWriteTest(TempDirTestCase):
    def test_failed_write_keeps_the_old_file_and_leaves_no_temporary(self):
        path = self.tmp / "data.bin"
        path.write_bytes(b"vecchio")

        def explode(handle):
            handle.write(b"met")
            raise OSError("disco pieno")

        with self.assertRaises(OSError):
            write_atomic(path, explode)
        self.assertEqual(path.read_bytes(), b"vecchio")
        self.assertEqual([p.name for p in self.tmp.iterdir()], ["data.bin"])


class LockTest(TempDirTestCase):
    def test_second_holder_is_refused_until_release(self):
        path = self.tmp / "render.lock"
        with exclusive_lock(path):
            with self.assertRaises(AlreadyRunning):
                with exclusive_lock(path):
                    self.fail("il secondo blocco non doveva riuscire")
        with exclusive_lock(path):
            pass


if __name__ == "__main__":
    unittest.main()
