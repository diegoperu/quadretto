import random
import unittest
from datetime import timedelta

from quadretto.core.config import NightPause
from quadretto.core.schedule import decide, in_night_pause
from quadretto.core.state import State

from .support import at, config_with, item


def ids(decision):
    return [entry.id for entry in decision.candidates]


class NightPauseTest(unittest.TestCase):
    def test_window_across_midnight(self):
        pause = NightPause(True, "23:00", "07:00")
        for hour, expected in ((22, False), (23, True), (0, True), (6, True), (7, False), (12, False)):
            with self.subTest(hour=hour):
                self.assertEqual(in_night_pause(pause, at(hour).time()), expected)

    def test_window_within_a_day_disabled_and_empty(self):
        self.assertTrue(in_night_pause(NightPause(True, "13:00", "15:00"), at(14).time()))
        self.assertFalse(in_night_pause(NightPause(True, "13:00", "15:00"), at(15).time()))
        self.assertFalse(in_night_pause(NightPause(False, "00:00", "23:59"), at(14).time()))
        self.assertFalse(in_night_pause(NightPause(True, "08:00", "08:00"), at(8).time()))


class DecideTest(unittest.TestCase):
    def setUp(self):
        self.rng = random.Random(1)
        self.config = config_with(item("a"), item("b"), item("c"))

    def decide(self, state, now, config=None, force=False):
        return decide(config or self.config, state, now, self.rng, force)

    def showing(self, item_id, minutes_ago, now):
        moment = now - timedelta(minutes=minutes_ago)
        return State(current_item=item_id, shown_at=moment, refreshed_at=moment)

    def test_empty_or_disabled_playlist(self):
        self.assertFalse(self.decide(State(), at(10), config_with()).refresh)
        self.assertFalse(self.decide(State(), at(10), config_with(item("a", enabled=False))).refresh)

    def test_first_run_refreshes_even_at_night(self):
        decision = self.decide(State(), at(2))
        self.assertTrue(decision.refresh)
        self.assertEqual(ids(decision), ["a", "b", "c"])

    def test_waits_for_the_item_duration_then_advances(self):
        now = at(12)
        self.assertFalse(self.decide(self.showing("a", 59, now), now).refresh)
        decision = self.decide(self.showing("a", 60, now), now)
        self.assertEqual(ids(decision), ["b", "c", "a"])
        self.assertFalse(decision.must_refresh)

    def test_tick_slightly_early_still_counts(self):
        now = at(12)
        state = self.showing("a", 60, now)
        state.shown_at += timedelta(seconds=20)
        self.assertTrue(self.decide(state, now).refresh)

    def test_never_faster_than_the_panel_allows_even_when_forced(self):
        now = at(12)
        decision = self.decide(self.showing("a", 2, now), now, force=True)
        self.assertFalse(decision.refresh)

    def test_force_skips_duration_and_night(self):
        now = at(2)
        decision = self.decide(self.showing("a", 5, now), now, force=True)
        self.assertEqual(ids(decision), ["b", "c", "a"])
        self.assertTrue(decision.must_refresh)

    def test_night_pause_holds_the_panel(self):
        now = at(1)
        self.assertEqual(self.decide(self.showing("a", 120, now), now).reason, "pausa notturna")

    def test_refreshes_at_least_once_a_day_keeping_the_item_during_pause(self):
        now = at(1)
        decision = self.decide(self.showing("b", 23 * 60, now), now)
        self.assertTrue(decision.must_refresh)
        self.assertEqual(ids(decision)[0], "b")

    def test_clock_gone_backwards_does_not_freeze_the_frame(self):
        now = at(12)
        decision = self.decide(self.showing("a", -3 * 24 * 60, now), now)
        self.assertTrue(decision.refresh)

    def test_small_clock_correction_does_not_cause_a_refresh(self):
        now = at(12)
        self.assertFalse(self.decide(self.showing("a", -1, now), now).refresh)

    def test_removed_or_disabled_current_item(self):
        now = at(12)
        config = config_with(item("a"), item("b", enabled=False), item("c"))
        self.assertEqual(ids(self.decide(self.showing("b", 5, now), now, config)), ["c", "a"])
        self.assertEqual(ids(self.decide(self.showing("gone", 5, now), now, config)), ["a", "c"])

    def test_random_order_never_repeats_the_current_item_first(self):
        now = at(12)
        config = config_with(item("a"), item("b"), item("c"), order="random")
        seen = set()
        for _ in range(50):
            order = ids(self.decide(self.showing("a", 60, now), now, config))
            self.assertEqual(order[-1], "a")
            seen.add(order[0])
        self.assertEqual(seen, {"b", "c"})


if __name__ == "__main__":
    unittest.main()
