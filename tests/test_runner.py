import random
import unittest

from quadretto.core.config import save_config
from quadretto.core.registry import PluginRegistry
from quadretto.core.runner import SETTINGS_FILE, STATE_FILE, Outcome, Runner
from quadretto.core.refresh import RefreshRequest
from quadretto.core.state import load_state

from .support import BROKEN, EMPTY, SOLID, FakeDisplay, TempDirTestCase, at, config_with, item, manifest


# Ricorda il contenuto chiesto dalla web, per vedere a chi arriva.
ECHO = SOLID.replace('context.state["count"] = context.state.get("count", 0) + 1',
                     'context.state["requested"] = context.requested')


class RunnerTest(TempDirTestCase):
    def setUp(self):
        super().setUp()
        package = self.plugin_package({
            "solid": (manifest("solid"), SOLID),
            "broken": (manifest("broken"), BROKEN),
            "empty": (manifest("empty"), EMPTY),
            "echo": (manifest("echo"), ECHO),
        })
        self.display = FakeDisplay()
        self.data = self.tmp / "data"
        self.runner = Runner(PluginRegistry(package), self.display, self.data, random.Random(1))

    def configure(self, *items, **general):
        save_config(self.data / SETTINGS_FILE, config_with(*items, **general))

    def state(self):
        return load_state(self.data / STATE_FILE)

    def test_shows_and_remembers(self):
        self.configure(item("a", settings={"colour": "blue"}))
        self.assertEqual(self.runner.run_once(at(10)).outcome, Outcome.UPDATED)
        image, upside_down = self.display.shown[0]
        self.assertEqual(image.getpixel((0, 0)), 3)
        self.assertFalse(upside_down)
        self.assertEqual(self.state().current_item, "a")
        self.assertEqual(self.state().plugin_state, {"a": {"count": 1}})

    def test_requested_item_and_content_reach_only_that_item(self):
        self.configure(item("a", "echo"), item("b", "echo"), item("c", "echo", settings={"colour": "blue"}))
        self.runner.run_once(at(10))
        self.runner.run_once(at(11), force=True, request=RefreshRequest("c", "foto-1"))
        self.assertEqual(self.state().current_item, "c")
        self.assertEqual(self.state().plugin_state["c"], {"requested": "foto-1"})
        self.runner.run_once(at(12), force=True, request=RefreshRequest())
        self.assertEqual(self.state().current_item, "a")
        self.assertEqual(self.state().plugin_state["a"], {"requested": None})

    def test_identical_image_does_not_flash_the_panel_until_a_day_has_passed(self):
        self.configure(item("a"), night_pause={"enabled": False})
        self.runner.run_once(at(8))
        self.assertEqual(self.runner.run_once(at(9)).outcome, Outcome.UNCHANGED)
        self.assertEqual(len(self.display.shown), 1)
        self.assertEqual(self.state().plugin_state["a"]["count"], 2)
        self.assertEqual(self.runner.run_once(at(8, day=12)).outcome, Outcome.UPDATED)
        self.assertEqual(len(self.display.shown), 2)

    def test_broken_and_empty_plugins_are_skipped_without_leaking_details(self):
        self.configure(item("x", "broken"), item("y", "empty"), item("z", "solid"))
        with self.assertLogs("quadretto.core.runner", "ERROR"):
            self.assertEqual(self.runner.run_once(at(10)).outcome, Outcome.UPDATED)
        state = self.state()
        self.assertEqual(state.current_item, "z")
        self.assertEqual(state.last_error, "x: RuntimeError")
        self.assertNotIn("x", state.plugin_state)

    def test_all_failing_leaves_the_panel_alone(self):
        self.configure(item("x", "broken"), item("w", "missing"), item("v", settings={"colour": "pink"}))
        with self.assertLogs("quadretto.core.runner", "ERROR"):
            result = self.runner.run_once(at(10))
        self.assertEqual(result.outcome, Outcome.FAILED)
        self.assertEqual(self.display.shown, [])
        self.assertIn("plugin non installato", result.detail)
        self.assertIsNone(self.state().refreshed_at)

    def test_only_empty_plugins_is_not_an_error(self):
        self.configure(item("y", "empty"))
        self.assertEqual(self.runner.run_once(at(10)).outcome, Outcome.SKIPPED)

    def test_panel_failure_is_retried(self):
        self.configure(item("a"))
        self.display.fail = True
        with self.assertRaises(OSError):
            self.runner.run_once(at(10))
        self.display.fail = False
        self.assertEqual(self.runner.run_once(at(10, 5)).outcome, Outcome.UPDATED)

    def test_state_of_removed_items_is_forgotten(self):
        self.configure(item("a"), item("b"))
        self.runner.run_once(at(10))
        self.configure(item("b"))
        self.runner.run_once(at(12))
        self.assertEqual(set(self.state().plugin_state), {"b"})


if __name__ == "__main__":
    unittest.main()
