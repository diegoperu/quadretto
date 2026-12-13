"""Storia di ciò che è andato in onda, dentro `state.json`."""

import json
import unittest
from datetime import timedelta

from quadretto.core.state import MAX_HISTORY, State, load_state, save_state
from tests.support import TempDirTestCase, at


class HistoryTest(TempDirTestCase):
    def test_saved_and_read_back(self):
        state = State()
        state.record(at(7), "weather")
        state.record(at(8), "photos")
        save_state(self.tmp / "state.json", state)
        self.assertEqual(load_state(self.tmp / "state.json").history, state.history)

    def test_old_entries_future_entries_and_excess_are_dropped(self):
        state = State()
        state.record(at(7, day=8), "vecchio")
        state.record(at(20), "futuro")
        state.record(at(10), "ora")
        self.assertEqual([entry.plugin for entry in state.history], ["ora"])
        for n in range(MAX_HISTORY + 20):
            state.record(at(10) + timedelta(seconds=n), "photos")
        self.assertEqual(len(state.history), MAX_HISTORY)

    def test_state_saved_before_the_history_existed_is_kept(self):
        (self.tmp / "state.json").write_text(json.dumps({
            "current_item": "a", "shown_at": at(7).isoformat(), "refreshed_at": None, "image_digest": None,
            "last_error": None, "plugin_state": {},
        }), encoding="utf-8")
        loaded = load_state(self.tmp / "state.json")
        self.assertEqual((loaded.current_item, loaded.history), ("a", []))


if __name__ == "__main__":
    unittest.main()
