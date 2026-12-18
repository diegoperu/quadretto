import unittest
from datetime import datetime, timedelta, timezone

from quadretto.core.config import NightPause, config_to_dict, parse_config
from quadretto.core.errors import SettingsError
from quadretto.core.schedule import decide, in_night_pause, manual_next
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
        self.config = config_with(item("a"), item("b"), item("c"))

    def decide(self, state, now, config=None, force=False):
        return decide(config or self.config, state, now, force)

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

    def test_requested_item_goes_first_even_at_night_but_not_within_180_seconds(self):
        now = at(2)
        decision = decide(self.config, self.showing("a", 5, now), now, force=True, requested_item="c")
        self.assertEqual(ids(decision), ["c", "a", "b"])
        self.assertTrue(decision.must_refresh)
        self.assertFalse(decide(self.config, self.showing("a", 2, now), now, True, "c").refresh)

    def test_requested_item_already_on_air_is_drawn_again(self):
        now = at(12)
        self.assertEqual(ids(decide(self.config, self.showing("a", 5, now), now, True, "a")), ["a", "b", "c"])

    def test_requested_item_off_or_unknown_or_without_force_is_ignored(self):
        now = at(12)
        config = config_with(item("a"), item("b"), item("c", enabled=False))
        for requested in ("c", "zz"):
            with self.subTest(requested):
                self.assertEqual(ids(decide(config, self.showing("a", 5, now), now, True, requested)), ["b", "a"])
        self.assertFalse(decide(self.config, self.showing("a", 5, now), now, False, "c").refresh)

    def test_manual_next_names_what_aggiorna_ora_tries_first(self):
        now = at(12)
        self.assertEqual(manual_next(self.config, self.showing("a", 5, now), now).id, "b")
        self.assertEqual(manual_next(config_with(item("a")), self.showing("a", 5, now), now).id, "a")
        self.assertIsNone(manual_next(config_with(), State(), now))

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

    def rotation(self, seed, current="a"):
        now = at(12)
        config = config_with(*(item(name) for name in "abcde"), order="random", shuffle_seed=seed)
        return ids(self.decide(self.showing(current, 60, now), now, config))

    def test_random_order_is_shuffled_but_repeatable(self):
        for seed in range(20):
            order = self.rotation(seed)
            self.assertEqual(order, self.rotation(seed))
            self.assertEqual(order[-1], "a")
            self.assertEqual(sorted(order), list("abcde"))
        self.assertGreater(len({tuple(self.rotation(seed)) for seed in range(20)}), 5)

    def test_random_order_follows_one_fixed_cycle(self):
        seen, current = [], "a"
        for _ in range(10):
            current = self.rotation(7, current)[0]
            seen.append(current)
        self.assertEqual(seen[:5], seen[5:])
        self.assertEqual(sorted(seen[:5]), list("abcde"))

    def test_shuffle_seed_is_validated(self):
        for bad in (-1, 2**32, "7", 1.5, True, None):
            with self.subTest(bad=bad), self.assertRaises(SettingsError):
                config_with(item("a"), shuffle_seed=bad)


class WakeItemTest(unittest.TestCase):
    def decide(self, shown_at, now, force=False, **general):
        config = config_with(item("a"), item("b"), item("c"), **{"wake_item": "c", **general})
        state = State(current_item="a", shown_at=shown_at, refreshed_at=shown_at)
        return decide(config, state, now, force)

    def test_first_change_after_the_pause_is_the_wake_item(self):
        decision = self.decide(at(22, 30), at(7, day=12))
        self.assertEqual(decision.reason, "risveglio")
        self.assertEqual(ids(decision), ["c", "a", "b"])
        self.assertFalse(decision.must_refresh)

    def test_wake_item_replaces_an_item_that_has_not_expired_yet(self):
        self.assertEqual(ids(self.decide(at(6, 30, day=12), at(7, 2, day=12)))[0], "c")

    def test_nothing_changes_during_the_pause(self):
        self.assertFalse(self.decide(at(22, 30), at(6, 55, day=12)).refresh)

    def test_only_once_after_each_pause(self):
        self.assertFalse(self.decide(at(7, 2, day=12), at(7, 7, day=12)).refresh)
        self.assertEqual(ids(self.decide(at(7, 2, day=12), at(8, 2, day=12))), ["b", "c", "a"])

    def test_manual_refresh_as_first_change_after_the_pause(self):
        decision = self.decide(at(22, 30), at(7, 1, day=12), force=True)
        self.assertEqual(ids(decision)[0], "c")
        self.assertTrue(decision.must_refresh)

    def test_manual_refresh_during_the_pause_keeps_the_rotation(self):
        self.assertEqual(ids(self.decide(at(22, 30), at(2, day=12), force=True))[0], "b")

    def test_no_effect_without_a_usable_item_or_pause(self):
        shown, now = at(6, 30, day=12), at(7, 2, day=12)
        self.assertFalse(self.decide(shown, now, wake_item="").refresh)
        self.assertFalse(self.decide(shown, now, wake_item="tolto").refresh)
        self.assertFalse(self.decide(shown, now, night_pause={"enabled": False}).refresh)
        disabled = config_with(item("a"), item("c", enabled=False), wake_item="c")
        state = State(current_item="a", shown_at=shown, refreshed_at=shown)
        self.assertFalse(decide(disabled, state, now).refresh)

    def test_change_of_the_clock_does_not_lose_the_wake_up(self):
        summer = timezone(timedelta(hours=2))
        now = datetime(2027, 3, 28, 7, 2, tzinfo=summer)
        shown = datetime(2027, 3, 27, 22, 30, tzinfo=timezone(timedelta(hours=1)))
        self.assertEqual(ids(self.decide(shown, now))[0], "c")

    def test_setting_is_saved_and_validated(self):
        config = config_with(item("a"), wake_item="a")
        self.assertEqual(parse_config(config_to_dict(config)).wake_item, "a")
        for bad in ("../x", "A", 3, None):
            with self.subTest(bad=bad), self.assertRaises(SettingsError):
                config_with(item("a"), wake_item=bad)


if __name__ == "__main__":
    unittest.main()
