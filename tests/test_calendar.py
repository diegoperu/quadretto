"""Calendario: indirizzo segreto, rete, file ostili, eventi, memoria, grafica e campo riservato nella web."""

from __future__ import annotations

import datetime as dt
import io
import json
import logging
import random
import time
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from quadretto.core import net
from quadretto.core.config import load_config
from quadretto.core.errors import NothingToShow, PluginError, SettingsError
from quadretto.core.imaging import PANEL_SIZE, PURE_PALETTE
from quadretto.core.net import NetworkError
from quadretto.core.plugin import RenderContext
from quadretto.core.registry import PluginRegistry
from quadretto.core.schema import Field, validate_settings
from quadretto.plugins.calendar import events as events_module
from quadretto.plugins.calendar import layout
from quadretto.plugins.calendar.events import CalendarError, clean_title, read_events
from quadretto.plugins.calendar.plugin import CalendarPlugin
from quadretto.plugins.calendar.source import AddressError, parse_address
from tests import test_web_app
from tests.support import ROME_WINTER, at

FIELDS = PluginRegistry().info("calendar").fields
NOW = at(10, 0, 18)  # venerdì 2026-12-18, 10:00 a Roma
SECRET = "private-0123456789abcdef0123456789abcdef"
GOOGLE = f"https://calendar.google.com/calendar/ical/famiglia%40example.com/{SECRET}/basic.ics"


def to_local(value: dt.datetime) -> dt.datetime:
    return value.astimezone(ROME_WINTER)


def ics(*bodies: str) -> bytes:
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//prova//IT"]
    for body in bodies:
        lines += ["BEGIN:VEVENT", "DTSTAMP:20260101T000000Z", *body.strip().splitlines(), "END:VEVENT"]
    return ("\r\n".join(lines + ["END:VCALENDAR"]) + "\r\n").encode()


def event(uid="a", summary="Prova", start="20261218T150000", end="20261218T160000", extra="") -> str:
    return f"UID:{uid}@prova\nSUMMARY:{summary}\nDTSTART;TZID=Europe/Rome:{start}\nDTEND;TZID=Europe/Rome:{end}\n{extra}"


def read(data: bytes, days=7, now=NOW):
    return read_events(data, now, days, to_local)


def titles(found) -> list[str]:
    return [item.title for item in found]


class AddressTest(unittest.TestCase):
    def test_the_three_services_are_accepted_and_webcal_becomes_https(self):
        for text in (GOOGLE, "https://outlook.office365.com/owa/calendar/abc@x.it/def/calendar.ics",
                     "https://outlook.live.com/owa/calendar/abc/calendar.ics",
                     "webcal://p42-caldav.icloud.com/published/2/ABCDEF", "  " + GOOGLE + "\n",
                     "HTTPS://Calendar.Google.com/calendar/ical/x/basic.ics?a=b"):
            with self.subTest(text[:50]):
                address = parse_address(text)
                self.assertIn(address.host, {"calendar.google.com", "outlook.office365.com", "outlook.live.com",
                                             "p42-caldav.icloud.com"})
                self.assertTrue(address.path.startswith("/"))

    def test_everything_else_is_refused_without_repeating_the_address(self):
        marker = "segretissimo"
        bad = (
            f"http://calendar.google.com/{marker}", f"ftp://calendar.google.com/{marker}", f"file:///{marker}",
            f"https://evil.example/{marker}", f"https://calendar.google.com.evil.example/{marker}",
            f"https://calendar.google.com@evil.example/{marker}", f"https://evil.example@calendar.google.com/{marker}",
            f"https://calendar.google.com\\@evil.example/{marker}", f"https://evil.example\\@calendar.google.com/{marker}",
            f"https://calendar.google.com:8443/{marker}", f"https://calendar.google.com/{marker}#x",
            f"https://calendar.google.com./{marker}", f"https://127.0.0.1/{marker}", f"https://[::1]/{marker}",
            f"https://p42-caldav.icloud.com.evil.example/{marker}", f"https://pxx-caldav.icloud.com/{marker}",
            f"https://evil-p42-caldav.icloud.com/{marker}", f"https://calendar.google.com/{marker} x",
            f"https://calendar.google.com/{marker}\nx", f"https://calendar.google.com/{marker}\x00",
            f"https://calendar.google.com/è{marker}", "https://calendar.google.com", "https://calendar.google.com/",
            "", "   ", "calendar.google.com/x", f"https://calendar.google.com/{'a' * 500}",
        )
        for text in bad:
            with self.subTest(text[:60]), self.assertRaises(AddressError) as caught:
                parse_address(text)
            self.assertNotIn(marker, str(caught.exception))

    def test_check_refuses_a_bad_address_and_accepts_an_empty_one(self):
        plugin = CalendarPlugin()
        values = validate_settings(FIELDS, {"url": GOOGLE})
        self.assertEqual(plugin.check(values, NOW.date()), [])
        self.assertEqual(plugin.check(validate_settings(FIELDS, {}), NOW.date()), [])
        problems = plugin.check(validate_settings(FIELDS, {"url": "https://evil.example/x"}), NOW.date())
        self.assertEqual(len(problems), 1)
        self.assertNotIn("evil", problems[0])


class SecretFieldTest(unittest.TestCase):
    def test_validated_as_text_with_a_length_limit(self):
        field = Field("url", "secret", "Indirizzo", "", max_length=10)
        self.assertEqual(field.validate("abc"), "abc")
        for bad in (5, None, "a" * 11, "a\nb", "a\x00"):
            with self.subTest(bad), self.assertRaises(SettingsError):
                field.validate(bad)

    def test_error_messages_never_contain_the_value(self):
        field = Field("url", "secret", "Indirizzo", "", max_length=5)
        with self.assertRaises(SettingsError) as caught:
            field.validate("segretissimo")
        self.assertNotIn("segretissimo", str(caught.exception))

    def test_secret_fields_cannot_be_list_columns(self):
        from quadretto.core.schema import parse_field
        inner = {"key": "a", "type": "list", "label": "A", "default": [], "max_items": 3,
                 "fields": [{"key": "b", "type": "secret", "label": "B", "default": "", "max_length": 5}]}
        with self.assertRaises(SettingsError):
            parse_field(inner)


class NetworkTest(unittest.TestCase):
    def failing_opener(self, error):
        opener = mock.Mock()
        opener.open.side_effect = error
        return opener

    def test_secret_requests_log_only_the_host_and_hide_the_cause(self):
        for error in (urllib.error.URLError(f"boh {SECRET}"), OSError(f"boh {SECRET}"),
                      net.http.client.InvalidURL(f"boh {SECRET}")):
            with self.subTest(type(error).__name__), mock.patch.object(net, "_opener",
                                                                      return_value=self.failing_opener(error)):
                with self.assertLogs("quadretto.core.net", level="WARNING") as logs, self.assertRaises(
                        NetworkError) as caught:
                    net.fetch_bytes("calendar.google.com", f"/{SECRET}/basic.ics", "a=b", "text/calendar",
                                    ("text/calendar",), secret_path=True)
                text = "\n".join(f"{record.getMessage()} {record.exc_text or ''}" for record in logs.records)
                self.assertNotIn(SECRET, text)
                self.assertNotIn(SECRET, str(caught.exception))
                self.assertIn("calendar.google.com", text)
                self.assertIsNone(caught.exception.__cause__)
                self.assertTrue(caught.exception.__suppress_context__)

    def test_wrong_status_or_type_and_oversize_are_errors(self):
        def response(status=200, kind="text/calendar", body=b"x"):
            reply = mock.MagicMock()
            reply.status = status
            reply.headers.get_content_type.return_value = kind
            reply.read = io.BytesIO(body).read
            reply.__enter__.return_value = reply
            return reply

        for reply in (response(status=500), response(kind="text/html"), response(body=b"x" * 100)):
            opener = mock.Mock()
            opener.open.return_value = reply
            with self.subTest(), mock.patch.object(net, "_opener", return_value=opener), \
                    self.assertRaises(NetworkError):
                net.fetch_bytes("calendar.google.com", "/x", "", "text/calendar", ("text/calendar",),
                                max_bytes=50, secret_path=True)

    def test_a_good_answer_is_returned_and_json_still_works(self):
        reply = mock.MagicMock()
        reply.status = 200
        reply.headers.get_content_type.return_value = "text/calendar"
        reply.read = io.BytesIO(b"BEGIN:VCALENDAR").read
        reply.__enter__.return_value = reply
        opener = mock.Mock()
        opener.open.return_value = reply
        with mock.patch.object(net, "_opener", return_value=opener):
            self.assertEqual(net.fetch_bytes("calendar.google.com", "/x", "a=b", "text/calendar", ("text/calendar",)),
                             b"BEGIN:VCALENDAR")
        self.assertEqual(opener.open.call_args.args[0].full_url, "https://calendar.google.com/x?a=b")


class EventsTest(unittest.TestCase):
    def test_a_timed_event_in_another_zone_is_shown_in_local_time(self):
        found = read(ics("UID:z@p\nSUMMARY:Londra\nDTSTART:20261218T140000Z\nDTEND:20261218T150000Z"))
        self.assertEqual((found[0].start.hour, found[0].all_day), (15, False))

    def test_all_day_and_multi_day_events(self):
        found = read(ics("UID:g@p\nSUMMARY:Gita\nDTSTART;VALUE=DATE:20261219\nDTEND;VALUE=DATE:20261221"))
        self.assertEqual((found[0].all_day, found[0].start, found[0].end), (True, dt.date(2026, 12, 19),
                                                                            dt.date(2026, 12, 21)))

    def test_events_already_over_far_away_or_out_of_the_window_are_not_listed(self):
        found = read(ics(event("a", "finito", "20261218T080000", "20261218T090000"),
                         event("b", "ieri", "20261217T080000", "20261217T090000"),
                         event("c", "lontano", "20270201T080000", "20270201T090000"),
                         event("d", "in corso", "20261218T090000", "20261218T120000"),
                         event("e", "dopo", "20261218T180000", "20261218T190000")))
        self.assertEqual(titles(found), ["in corso", "dopo"])

    def test_weekly_series_with_an_exception_and_a_moved_occurrence(self):
        series = event("s", "Nuoto", "20261101T180000", "20261101T190000",
                       "RRULE:FREQ=WEEKLY;BYDAY=MO,WE\nEXDATE;TZID=Europe/Rome:20261221T180000")
        moved = event("s", "Nuoto spostato", "20261223T200000", "20261223T210000",
                      "RECURRENCE-ID;TZID=Europe/Rome:20261223T180000")
        found = read(ics(series, moved), days=7)
        # Lunedì 21 è escluso, mercoledì 23 è spostato alle 20:00, lunedì 28 è fuori dai 7 giorni.
        self.assertEqual([(item.start.day, item.start.hour, item.title) for item in found], [(23, 20, "Nuoto spostato")])

    def test_private_and_cancelled_events_never_appear_not_even_their_overrides(self):
        found = read(ics(event("p", "segreto", extra="CLASS:PRIVATE"), event("c", "riservato", extra="CLASS:CONFIDENTIAL"),
                         event("x", "annullato", extra="STATUS:CANCELLED"), event("o", "pubblico", extra="CLASS:PUBLIC"),
                         event("p", "variante del segreto", "20261219T100000", "20261219T110000")))
        self.assertEqual(titles(found), ["pubblico"])

    def test_floating_time_means_local_time(self):
        found = read(ics("UID:f@p\nSUMMARY:Locale\nDTSTART:20261218T180000\nDTEND:20261218T190000"))
        self.assertEqual(found[0].start.hour, 18)

    def test_order_is_by_day_then_all_day_first_then_time(self):
        found = read(ics(event("t2", "B tardi", "20261218T200000", "20261218T210000"),
                         event("t1", "A presto", "20261218T110000", "20261218T120000"),
                         "UID:g@p\nSUMMARY:Tutto il giorno\nDTSTART;VALUE=DATE:20261218\nDTEND;VALUE=DATE:20261219"))
        self.assertEqual(titles(found), ["Tutto il giorno", "A presto", "B tardi"])

    def test_at_most_fifty_events(self):
        bodies = [event(f"e{n}", f"Evento {n}", "20261219T100000", "20261219T110000") for n in range(80)]
        self.assertEqual(len(read(ics(*bodies))), events_module.MAX_EVENTS)

    def test_titles_are_cleaned(self):
        self.assertEqual(clean_title("a\x00b‮ c\n d\t\te"), "ab c d e")
        self.assertEqual(clean_title("   "), events_module.UNTITLED)
        self.assertEqual(clean_title(""), events_module.UNTITLED)
        long = clean_title("x" * 500)
        self.assertEqual(len(long), events_module.MAX_TITLE_LENGTH)
        self.assertTrue(long.endswith("…"))

    def test_not_a_calendar_or_garbage_is_a_generic_error(self):
        for data in (b"", b"<html>no</html>", b"BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nDTSTART:boh\r\nEND:VEVENT\r\n",
                     b"BEGIN:VCALENDAR\r\n" + b"BEGIN:VEVENT\r\n" * 5000, b"\xff\xfe" * 100):
            with self.subTest(data[:30]), self.assertRaises(CalendarError) as caught:
                read(data)
            self.assertNotIn("Traceback", str(caught.exception))

    def test_too_many_events_in_the_file_is_refused(self):
        with mock.patch.object(events_module, "MAX_VEVENTS", 3), self.assertRaises(CalendarError):
            read(ics(*[event(f"e{n}") for n in range(4)]))

    def test_hostile_repetition_rules_are_dropped_quickly(self):
        rules = (
            "FREQ=SECONDLY;COUNT=2000000000", "FREQ=MINUTELY", "FREQ=HOURLY;INTERVAL=1",
            "FREQ=DAILY;BYHOUR=0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23;"
            "BYMINUTE=" + ",".join(map(str, range(60))) + ";BYSECOND=" + ",".join(map(str, range(60))),
            "FREQ=DAILY;BYYEARDAY=1", "FREQ=WEEKLY;INTERVAL=0", "FREQ=WEEKLY;INTERVAL=x", "FREQ=NOPE", "COUNT=5",
            "FREQ=DAILY;BYMONTHDAY=" + ",".join(["1"] * 200), "FREQ=DAILY;X-BOMBA=1",
        )
        for rule in rules:
            with self.subTest(rule[:50]):
                started = time.monotonic()
                found = read(ics(event("r", "bomba", "20200101T000000", "20200101T000001", f"RRULE:{rule}"),
                                 event("ok", "normale", "20261218T150000", "20261218T160000")))
                self.assertLess(time.monotonic() - started, 5)
                self.assertEqual(titles(found), ["normale"])

    def test_events_hidden_inside_other_components_are_dropped_quickly(self):
        bomb = event("b", "bomba", "20200101T000000", "20200101T000001", "RRULE:FREQ=SECONDLY")
        block = "BEGIN:VEVENT\nDTSTAMP:20260101T000000Z\n" + bomb.strip() + "\nEND:VEVENT"
        for wrapper in ("X-QUALCOSA", "VTODO", "VJOURNAL"):
            data = ics(event("ok", "normale")).replace(
                b"END:VCALENDAR", f"BEGIN:{wrapper}\r\n{block}\r\nEND:{wrapper}\r\nEND:VCALENDAR".replace("\n", "\r\n")
                .replace("\r\r", "\r").encode())
            with self.subTest(wrapper):
                started = time.monotonic()
                self.assertEqual(titles(read(data)), ["normale"])
                self.assertLess(time.monotonic() - started, 5)
        nested = ics(event("o", "contenitore") + "\n" + block)
        started = time.monotonic()
        self.assertEqual(read(nested), [])
        self.assertLess(time.monotonic() - started, 5)

    def test_time_zones_with_odd_rules_or_events_inside_are_dropped(self):
        zone = ("BEGIN:VTIMEZONE\r\nTZID:Strano\r\nBEGIN:STANDARD\r\nDTSTART:19700101T000000\r\n"
                "RRULE:FREQ=SECONDLY\r\nTZOFFSETFROM:+0100\r\nTZOFFSETTO:+0100\r\nEND:STANDARD\r\nEND:VTIMEZONE\r\n")
        data = ics(event("ok", "normale")).replace(b"BEGIN:VEVENT", zone.encode() + b"BEGIN:VEVENT", 1)
        self.assertEqual(titles(read(data)), ["normale"])
        from quadretto.plugins.calendar.events import _timezone_is_safe
        import icalendar
        self.assertFalse(_timezone_is_safe(icalendar.Calendar.from_ical(data).walk("VTIMEZONE")[0]))
        rome = icalendar.Timezone.from_ical(
            "BEGIN:VTIMEZONE\r\nTZID:Europe/Rome\r\nBEGIN:STANDARD\r\nDTSTART:19701025T030000\r\n"
            "RRULE:FREQ=YEARLY;BYMONTH=10;BYDAY=-1SU\r\nTZOFFSETFROM:+0200\r\nTZOFFSETTO:+0100\r\nEND:STANDARD\r\n"
            "END:VTIMEZONE\r\n")
        self.assertTrue(_timezone_is_safe(rome))

    def test_a_broken_rule_skips_only_its_event(self):
        for rule in ("FREQ=DAILY;COUNT=abc", "FREQ=DAILY;UNTIL=boh"):
            with self.subTest(rule):
                found = read(ics(event("r", "rotto", extra=f"RRULE:{rule}"), event("ok", "normale")))
                self.assertEqual(titles(found), ["normale"])

    def test_a_daily_series_from_the_year_one_is_dropped(self):
        found = read(ics(event("v", "antico", "00010101T000000", "00010101T010000", "RRULE:FREQ=DAILY"),
                         event("ok", "normale")))
        self.assertEqual(titles(found), ["normale"])

    def test_a_long_yearly_series_is_kept(self):
        found = read(ics("UID:n@p\nSUMMARY:Compleanno\nDTSTART;VALUE=DATE:19501218\nDTEND;VALUE=DATE:19501219\n"
                         "RRULE:FREQ=YEARLY"))
        self.assertEqual((titles(found), found[0].start), (["Compleanno"], dt.date(2026, 12, 18)))

    def test_too_many_excluded_dates_are_dropped(self):
        many = "EXDATE;VALUE=DATE:" + ",".join((dt.date(2020, 1, 1) + dt.timedelta(days=n)).strftime("%Y%m%d")
                                                  for n in range(2100))
        found = read(ics(event("e", "troppi", "20200101T100000", "20200101T110000", f"RRULE:FREQ=DAILY\n{many}")))
        self.assertEqual(found, [])


class FakeFetch:
    def __init__(self, data=None, error=None):
        self.data, self.error, self.calls = data, error, 0

    def __call__(self, address):
        self.calls += 1
        if self.error:
            raise self.error
        return self.data


def make_context(state, now=NOW, preview=False):
    return RenderContext(size=PANEL_SIZE, now=now, data_dir=Path("."), state=state, rng=random.Random(1),
                         preview=preview)


def values(**changes):
    return validate_settings(FIELDS, {"url": GOOGLE, **changes})


FAMILY = ics(event("a", "Dentista", "20261218T150000", "20261218T160000"),
             event("b", "Nuoto", "20261219T180000", "20261219T190000"))


class PluginTest(unittest.TestCase):
    def plugin(self, fetch):
        return CalendarPlugin(fetch, to_local)

    def test_without_an_address_there_is_nothing_to_show(self):
        with self.assertRaises(NothingToShow):
            self.plugin(FakeFetch(FAMILY)).render(make_context({}), values(url=""))

    def test_a_refused_address_is_an_error_that_does_not_repeat_it(self):
        fetch = FakeFetch(FAMILY)
        with self.assertRaises(PluginError) as caught:
            self.plugin(fetch).render(make_context({}), values(url="https://evil.example/segretissimo"))
        self.assertNotIn("segretissimo", str(caught.exception))
        self.assertEqual(fetch.calls, 0)

    def test_the_picture_is_made_and_the_address_is_not_in_the_memory(self):
        state, fetch = {}, FakeFetch(FAMILY)
        image = self.plugin(fetch).render(make_context(state), values())
        self.assertEqual(image.size, PANEL_SIZE)
        self.assertLessEqual({c for _, c in image.getcolors(1 << 20)}, set(PURE_PALETTE))
        self.assertNotIn(SECRET, json.dumps(state))
        self.assertNotIn("google", json.dumps(state))
        self.assertEqual([item["title"] for item in state["events"]], ["Dentista", "Nuoto"])

    def test_fresh_memory_is_reused_for_15_minutes_then_downloaded_again(self):
        state, fetch = {}, FakeFetch(FAMILY)
        plugin = self.plugin(fetch)
        plugin.render(make_context(state), values())
        plugin.render(make_context(state, NOW + dt.timedelta(minutes=14)), values())
        self.assertEqual(fetch.calls, 1)
        plugin.render(make_context(state, NOW + dt.timedelta(minutes=16)), values())
        self.assertEqual(fetch.calls, 2)

    def test_changing_the_address_downloads_again(self):
        state, fetch = {}, FakeFetch(FAMILY)
        plugin = self.plugin(fetch)
        plugin.render(make_context(state), values())
        plugin.render(make_context(state), values(url=GOOGLE.replace("0123", "9999")))
        self.assertEqual(fetch.calls, 2)

    def test_without_network_the_old_events_are_shown_with_a_red_label_for_24_hours(self):
        state = {}
        self.plugin(FakeFetch(FAMILY)).render(make_context(state), values())
        offline = FakeFetch(error=NetworkError("giù"))
        later = NOW + dt.timedelta(hours=3)
        with self.assertLogs("quadretto.plugins.calendar.plugin", level="WARNING"):
            image = self.plugin(offline).render(make_context(state, later), values())
        self.assertEqual(offline.calls, 1)
        red = sum(count for count, colour in image.getcolors(1 << 20) if colour == (255, 0, 0))
        self.assertGreater(red, 20)  # «dati delle 10:00»
        with self.assertRaises(PluginError) as caught:
            self.plugin(offline).render(make_context(state, NOW + dt.timedelta(hours=25)), values())
        self.assertEqual(str(caught.exception), "Il calendario non è raggiungibile.")

    def test_without_network_and_without_memory_it_fails_with_a_generic_message(self):
        with self.assertRaises(PluginError) as caught:
            self.plugin(FakeFetch(error=NetworkError("servizio non raggiungibile"))).render(make_context({}), values())
        self.assertNotIn(SECRET, str(caught.exception))

    def test_a_file_that_is_not_a_calendar_is_an_error_even_with_memory_of_another_address(self):
        state = {}
        self.plugin(FakeFetch(FAMILY)).render(make_context(state), values())
        with self.assertRaises(PluginError):
            self.plugin(FakeFetch(b"<html>")).render(make_context({}), values())

    def test_corrupt_or_foreign_memory_is_ignored(self):
        for memory in ({"source": "x"}, {"source": "x", "fetched_at": "boh", "events": []},
                       {"source": "x", "fetched_at": NOW.isoformat(), "events": [{"title": "x"}]}, {"events": 5}):
            fetch = FakeFetch(FAMILY)
            with self.subTest(memory):
                self.plugin(fetch).render(make_context(dict(memory)), values())
                self.assertEqual(fetch.calls, 1)

    def test_corrupt_titles_in_the_memory_are_not_trusted(self):
        state = {}
        self.plugin(FakeFetch(FAMILY)).render(make_context(state), values())
        state["events"][0]["title"] = "a\x00b"
        fetch = FakeFetch(FAMILY)
        self.plugin(fetch).render(make_context(state), values())
        self.assertEqual(fetch.calls, 1)

    def test_titles_can_be_hidden_and_days_limit_the_list(self):
        plain = self.plugin(FakeFetch(FAMILY)).render(make_context({}), values())
        hidden = self.plugin(FakeFetch(FAMILY)).render(make_context({}), values(show_titles=False))
        one_day = self.plugin(FakeFetch(FAMILY)).render(make_context({}), values(days=1))
        self.assertNotEqual(plain.tobytes(), hidden.tobytes())
        self.assertNotEqual(plain.tobytes(), one_day.tobytes())

    def test_same_input_same_picture(self):
        a = self.plugin(FakeFetch(FAMILY)).render(make_context({}), values())
        b = self.plugin(FakeFetch(FAMILY)).render(make_context({}), values())
        self.assertEqual(a.tobytes(), b.tobytes())

    def test_never_expires(self):
        self.assertFalse(CalendarPlugin().expired(values(), dt.date(2100, 1, 1)))

    def test_an_endless_all_day_event_is_cut_at_the_last_day_shown(self):
        from quadretto.plugins.calendar.events import Event
        from quadretto.plugins.calendar.plugin import _rows_by_day
        started = time.monotonic()
        days = _rows_by_day([Event(dt.date(2026, 12, 1), dt.date(9999, 1, 1), "eterno", True)], NOW, 7, True)
        self.assertLess(time.monotonic() - started, 0.5)
        self.assertEqual([entry.day for entry in days], [NOW.date() + dt.timedelta(days=n) for n in range(7)])


class GraphicsTest(unittest.TestCase):
    D, R = layout.AgendaDay, layout.AgendaRow

    def test_extreme_content_stays_inside_pure_colours_and_the_screen(self):
        today = NOW.date()
        many = [self.D(today + dt.timedelta(days=n), tuple(self.R("09:30", "x" * 80) for _ in range(9)))
                for n in range(7)]
        for name, days in (("vuoto", []), ("molti", many), ("solo domani", [self.D(today + dt.timedelta(days=1),
                                                                                    (self.R("08:00", "ok"),))])):
            with self.subTest(name):
                image = layout.agenda(PANEL_SIZE, "n" * 40, days, today, 7, (255, 0, 0), "dati delle 09:40")
                self.assertEqual(image.size, PANEL_SIZE)
                self.assertLessEqual({c for _, c in image.getcolors(1 << 20)}, set(PURE_PALETTE))
                bottom = image.crop((0, PANEL_SIZE[1] - 4, PANEL_SIZE[0], PANEL_SIZE[1]))
                self.assertEqual(len(bottom.getcolors()), 1)

    def test_what_does_not_fit_is_counted(self):
        today = NOW.date()
        days = [self.D(today, tuple(self.R("09:30", f"r{n}") for n in range(30)))]
        placed, hidden = layout._place(days, today, layout.BODY_BOTTOM)
        self.assertGreater(hidden, 0)
        self.assertEqual(placed[0][1] + hidden, 30)


class WebSecretTest(test_web_app.WebTestCase):
    def setUp(self):
        super().setUp()
        self.login()
        self.post("/playlist/aggiungi", {"plugin": "calendar"})
        self.item_id = next(i for i in load_config(self.data / "settings.json").items if i.plugin == "calendar").id
        self.path = f"/playlist/{self.item_id}"

    def saved(self):
        return next(i for i in load_config(self.data / "settings.json").items if i.id == self.item_id).settings

    def form(self, url="", **extra):
        return {"enabled": "1", "duration_minutes": "30", "s_name": "Famiglia", "s_url": url, "s_days": "7",
                "s_show_titles": "1", "s_colour": "blue", **extra}

    def everything(self) -> str:
        pages = [self.get(path).get_data(as_text=True)
                 for path in (self.path, "/playlist", "/", "/sistema", f"{self.path}/anteprima.json",
                              f"{self.path}/anteprima")]
        return "\n".join(pages)

    def test_the_address_is_saved_but_no_page_ever_shows_it(self):
        with self.assertLogs(level="DEBUG") as logs:
            logging.getLogger("prova").debug("avvio")
            response = self.post(self.path, self.form(GOOGLE))
        self.assertEqual(response.status_code, 303)
        self.assertEqual(self.saved()["url"], GOOGLE)
        text = self.everything()
        for piece in (SECRET, "famiglia%40example.com", "calendar.google.com"):
            self.assertNotIn(piece, text)
        page = self.get(self.path).get_data(as_text=True)
        self.assertIn("non viene mostrato", page)
        self.assertNotIn('type="password"', page)  # il browser non deve confonderlo con la password di accesso
        self.assertNotIn(SECRET, "\n".join(record.getMessage() for record in logs.records))

    def test_leaving_the_field_empty_keeps_the_saved_address(self):
        self.post(self.path, self.form(GOOGLE))
        self.post(self.path, self.form("", s_days="3"))
        saved = self.saved()
        self.assertEqual((saved["url"], saved["days"]), (GOOGLE, 3))

    def test_a_new_address_replaces_it_and_the_box_removes_it(self):
        self.post(self.path, self.form(GOOGLE))
        other = "https://outlook.live.com/owa/calendar/x/calendar.ics"
        self.post(self.path, self.form(other))
        self.assertEqual(self.saved()["url"], other)
        self.post(self.path, self.form("", s_url__togli="1"))
        self.assertEqual(self.saved()["url"], "")

    def test_a_refused_address_is_not_saved_and_the_message_does_not_repeat_it(self):
        bad = "https://evil.example/segretissimo"
        response = self.post(self.path, self.form(bad), follow_redirects=True)
        self.assertEqual(self.saved()["url"], "")
        page = response.get_data(as_text=True)
        self.assertNotIn("segretissimo", page)
        self.assertIn("Google, iCloud e Outlook", page)

    def test_csrf_and_login_are_required(self):
        self.assertEqual(self.post(self.path, self.form(GOOGLE), csrf=False).status_code, 400)
        self.post("/esci")
        self.assertEqual(self.post(self.path, self.form(GOOGLE)).status_code, 401)
        self.assertEqual(self.saved()["url"], "")


if __name__ == "__main__":
    unittest.main()
