"""Richiesta di «aggiorna ora» tra web e renderer (D53): elemento e contenuto chiesti, formato vecchio, file ostili."""

import json
import os
import unittest

from quadretto.core.paths import REFRESH_REQUEST_FILE
from quadretto.core.refresh import MAX_REQUEST_BYTES, RefreshRequest, consume_request, write_request

from .support import TempDirTestCase, at


class RefreshRequestTest(TempDirTestCase):
    def path(self):
        return self.tmp / REFRESH_REQUEST_FILE

    def test_no_request(self):
        self.assertIsNone(consume_request(self.tmp))

    def test_plain_request_round_trip_and_file_is_consumed(self):
        write_request(self.tmp, at(10))
        self.assertEqual(consume_request(self.tmp), RefreshRequest())
        self.assertFalse(self.path().exists())
        self.assertIsNone(consume_request(self.tmp))

    def test_item_and_content(self):
        write_request(self.tmp, at(10), "foto", "20261211000000000000-0000000a")
        self.assertEqual(consume_request(self.tmp), RefreshRequest("foto", "20261211000000000000-0000000a"))

    def test_old_format_and_garbage_count_as_plain_requests(self):
        for raw in (b"", b"2026-12-11T10:00:00+01:00", b"\xff\xfe", b"[1, 2]", b'{"item": 5}',
                    b'{"item": "../x"}', b'{"item": "a b"}', b"x" * (MAX_REQUEST_BYTES + 1)):
            with self.subTest(raw=raw[:20]):
                self.path().write_bytes(raw)
                self.assertEqual(consume_request(self.tmp), RefreshRequest())
                self.assertFalse(self.path().exists())

    def test_bad_content_is_dropped_but_the_item_kept(self):
        self.path().write_text(json.dumps({"item": "foto", "show": "../../etc/passwd"}), encoding="ascii")
        self.assertEqual(consume_request(self.tmp), RefreshRequest("foto", None))

    def test_writer_refuses_bad_values(self):
        for item, show in (("../x", None), ("a b", None), (None, "abc"), ("foto", "a/b"), ("foto", "x" * 65)):
            with self.subTest(item=item, show=show), self.assertRaises(ValueError):
                write_request(self.tmp, at(10), item, show)
        self.assertFalse(self.path().exists())

    @unittest.skipUnless(hasattr(os, "O_NOFOLLOW"), "solo POSIX")
    def test_symlink_is_not_followed(self):
        secret = self.tmp / "segreto"
        secret.write_text('{"item": "foto", "show": "abc"}', encoding="ascii")
        self.path().symlink_to(secret)
        self.assertEqual(consume_request(self.tmp), RefreshRequest())
        self.assertFalse(self.path().exists())
        self.assertTrue(secret.exists())


if __name__ == "__main__":
    unittest.main()
