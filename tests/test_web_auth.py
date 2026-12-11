"""Password, limite ai tentativi e sessioni dell'interfaccia web."""

import json
import os
import unittest

from argon2 import PasswordHasher

from quadretto.web.auth import (
    LoginThrottle,
    PasswordError,
    PasswordStore,
    SessionStore,
    check_new_password,
    load_or_create_secret,
)
from tests.support import TempDirTestCase

FAST = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)


class Clock:
    def __init__(self, start: float = 1_000_000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now


class PasswordStoreTest(TempDirTestCase):
    def setUp(self):
        super().setUp()
        self.store = PasswordStore(self.tmp / "web" / "password", FAST)

    def test_not_set_refuses_everything(self):
        self.assertFalse(self.store.is_set())
        self.assertFalse(self.store.verify("qualunque cosa"))

    def test_set_and_verify(self):
        self.store.set("una password lunga")
        self.assertTrue(self.store.verify("una password lunga"))
        self.assertFalse(self.store.verify("una password lungA"))
        self.assertFalse(self.store.verify(""))

    def test_file_holds_only_an_argon2id_hash(self):
        self.store.set("una password lunga")
        content = (self.tmp / "web" / "password").read_text(encoding="ascii")
        self.assertTrue(content.startswith("$argon2id$"))
        self.assertNotIn("una password lunga", content)

    @unittest.skipIf(os.name == "nt", "permessi POSIX")
    def test_file_readable_only_by_the_owner(self):
        self.store.set("una password lunga")
        self.assertEqual((self.tmp / "web" / "password").stat().st_mode & 0o777, 0o600)

    def test_overlong_password_rejected_without_hashing(self):
        self.store.set("una password lunga")
        self.assertFalse(self.store.verify("x" * 129))

    def test_corrupt_hash_refuses(self):
        (self.tmp / "web").mkdir()
        (self.tmp / "web" / "password").write_text("non è un hash", encoding="utf-8")
        with self.assertLogs("quadretto.web.auth", "ERROR"):
            self.assertFalse(self.store.verify("non è un hash"))

    def test_weak_hash_parameters_are_upgraded_on_login(self):
        PasswordStore(self.tmp / "web" / "password", FAST).set("una password lunga")
        stronger = PasswordHasher(time_cost=2, memory_cost=16, parallelism=1)
        store = PasswordStore(self.tmp / "web" / "password", stronger)
        self.assertTrue(store.verify("una password lunga"))
        content = (self.tmp / "web" / "password").read_text(encoding="ascii")
        self.assertIn("m=16,t=2", content)


class NewPasswordRulesTest(unittest.TestCase):
    def test_rules(self):
        check_new_password("abcdefghij")
        for bad in ("corta", "x" * 129, " spazio iniziale", "spazio finale "):
            with self.subTest(bad), self.assertRaises(PasswordError):
                check_new_password(bad)


class LoginThrottleTest(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.throttle = LoginThrottle(self.clock)

    def fail(self, address="192.168.1.50", times=1):
        for _ in range(times):
            self.throttle.failure(address)

    def test_five_free_failures_then_wait(self):
        self.fail(times=4)
        self.assertEqual(self.throttle.retry_after("192.168.1.50"), 0)
        self.fail()
        self.assertEqual(self.throttle.retry_after("192.168.1.50"), 60)

    def test_wait_grows_and_is_capped(self):
        self.fail(times=6)
        self.assertEqual(self.throttle.retry_after("192.168.1.50"), 120)
        self.fail(times=10)
        self.assertEqual(self.throttle.retry_after("192.168.1.50"), 15 * 60)

    def test_other_addresses_unaffected(self):
        self.fail(times=5)
        self.assertEqual(self.throttle.retry_after("192.168.1.51"), 0)

    def test_failures_expire_after_the_window(self):
        self.fail(times=5)
        self.clock.now += 15 * 60 + 1
        self.assertEqual(self.throttle.retry_after("192.168.1.50"), 0)

    def test_success_clears_the_address(self):
        self.fail(times=5)
        self.throttle.success("192.168.1.50")
        self.assertEqual(self.throttle.retry_after("192.168.1.50"), 0)

    def test_global_cap_blocks_everyone(self):
        for n in range(30):
            self.fail(f"192.168.1.{n + 1}")
            self.clock.now += 1
        self.assertGreater(self.throttle.retry_after("192.168.1.200"), 0)
        self.clock.now += 3600
        self.assertEqual(self.throttle.retry_after("192.168.1.200"), 0)

    def test_tracked_addresses_are_bounded(self):
        for n in range(LoginThrottle.MAX_ADDRESSES + 10):
            self.throttle.failure(f"10.0.{n // 256}.{n % 256}")
        self.assertLessEqual(len(self.throttle._by_address), LoginThrottle.MAX_ADDRESSES)


class SessionStoreTest(TempDirTestCase):
    def setUp(self):
        super().setUp()
        self.clock = Clock()
        self.path = self.tmp / "sessions.json"
        self.store = SessionStore(self.path, self.clock)

    def test_new_token_is_valid_and_stored_only_as_digest(self):
        token = self.store.create()
        self.assertEqual(self.store.check(token), (True, False))
        self.assertNotIn(token, self.path.read_text(encoding="utf-8"))

    def test_unknown_and_malformed_tokens(self):
        self.store.create()
        for token in (None, "", "x" * 43, "a b", "x" * 500):
            with self.subTest(token=token):
                self.assertEqual(self.store.check(token), (False, False))

    def test_sliding_expiry(self):
        token = self.store.create()
        self.clock.now += 29 * 24 * 3600
        self.assertEqual(self.store.check(token), (True, True))
        self.clock.now += 29 * 24 * 3600
        self.assertEqual(self.store.check(token), (True, True))
        self.clock.now += 30 * 24 * 3600
        self.assertEqual(self.store.check(token), (False, False))

    def test_revoke_and_revoke_all(self):
        first, second, third = self.store.create(), self.store.create(), self.store.create()
        self.store.revoke(first)
        self.assertFalse(self.store.check(first)[0])
        self.assertTrue(self.store.check(second)[0])
        self.store.revoke_all()
        self.assertFalse(self.store.check(second)[0])
        self.assertFalse(self.store.check(third)[0])

    def test_sessions_survive_a_restart(self):
        token = self.store.create()
        self.assertTrue(SessionStore(self.path, self.clock).check(token)[0])

    def test_revocation_by_another_process_is_seen(self):
        token = self.store.create()
        SessionStore(self.path, self.clock).revoke_all()
        self.assertFalse(self.store.check(token)[0])

    def test_number_of_sessions_is_bounded(self):
        tokens = [self.store.create() for _ in range(SessionStore.MAX_SESSIONS + 5)]
        self.assertEqual(self.store.count(), SessionStore.MAX_SESSIONS)
        self.assertTrue(self.store.check(tokens[-1])[0])

    def test_corrupt_file_means_nobody_is_logged_in(self):
        self.path.write_text(json.dumps({"x": 1}), encoding="utf-8")
        with self.assertLogs("quadretto.web.auth", "WARNING"):
            store = SessionStore(self.path, self.clock)
        self.assertEqual(store.count(), 0)


class SecretKeyTest(TempDirTestCase):
    def test_created_once_and_reused(self):
        path = self.tmp / "secret_key"
        first = load_or_create_secret(path)
        self.assertEqual(len(first), 32)
        self.assertEqual(load_or_create_secret(path), first)

    def test_short_key_is_replaced(self):
        path = self.tmp / "secret_key"
        path.write_text("abcd", encoding="ascii")
        with self.assertLogs("quadretto.web.auth", "WARNING"):
            self.assertEqual(len(load_or_create_secret(path)), 32)


if __name__ == "__main__":
    unittest.main()
