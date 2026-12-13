"""Luna e sole: calcoli contro valori pubblicati, plugin e grafica.

I riferimenti sono dell'US Naval Observatory (aa.usno.navy.mil, "Astronomical Applications API"), in tempo universale.
"""

from __future__ import annotations

import datetime as dt
import random
import unittest
from dataclasses import replace
from pathlib import Path

from quadretto.core.errors import PluginError
from quadretto.core.imaging import PANEL_SIZE, PURE_PALETTE, YELLOW
from quadretto.core.net import NetworkError
from quadretto.core.places import Place
from quadretto.core.plugin import RenderContext
from quadretto.core.registry import PluginRegistry
from quadretto.core.schema import validate_settings
from quadretto.plugins.sun_moon.astro import Quarter, Sky, illuminated_fraction, phase_events, sun_day
from quadretto.plugins.sun_moon.layout import MOON_CENTRE_Y, draw_sky
from quadretto.plugins.sun_moon.plugin import SunMoonPlugin, moon_today, sky_view
from tests.support import ROME_WINTER, at

UTC = dt.timezone.utc
ROME = Place("Roma", "Lazio", "Italia", 41.90, 12.50)


def utc(*parts) -> dt.datetime:
    return dt.datetime(*parts, tzinfo=UTC)


def rome_time(moment: dt.datetime) -> dt.datetime:
    return moment.astimezone(ROME_WINTER)


class SunTest(unittest.TestCase):
    def test_rise_and_set_match_published_values(self):
        for day, latitude, longitude, rise, fall in (
            (dt.date(2026, 12, 21), 41.90, 12.50, (6, 34), (15, 42)),
            (dt.date(2027, 6, 21), 41.90, 12.50, (3, 35), (18, 49)),
            (dt.date(2027, 3, 20), 59.91, 10.75, (5, 20), (17, 31)),
            (dt.date(2027, 1, 10), 41.90, 12.50, (6, 37), (15, 58)),
        ):
            with self.subTest(day):
                sun = sun_day(day, latitude, longitude)
                for found, (hour, minute) in ((sun.sunrise, rise), (sun.sunset, fall)):
                    expected = utc(day.year, day.month, day.day, hour, minute)
                    self.assertLessEqual(abs(found - expected), dt.timedelta(minutes=2))

    def test_polar_day_and_night(self):
        self.assertIs(sun_day(dt.date(2027, 6, 21), 78.2, 15.6).sky, Sky.ALWAYS_UP)
        night = sun_day(dt.date(2026, 12, 21), 78.2, 15.6)
        self.assertIs(night.sky, Sky.ALWAYS_DOWN)
        self.assertEqual(night.length, dt.timedelta(0))


class MoonTest(unittest.TestCase):
    def test_phases_match_published_values(self):
        published = (
            (Quarter.LAST, utc(2026, 12, 1, 6, 8)), (Quarter.NEW, utc(2026, 12, 9, 0, 52)),
            (Quarter.FIRST, utc(2026, 12, 17, 5, 42)), (Quarter.FULL, utc(2026, 12, 24, 1, 28)),
            (Quarter.LAST, utc(2026, 12, 30, 18, 59)), (Quarter.NEW, utc(2027, 1, 7, 20, 24)),
            (Quarter.FIRST, utc(2027, 1, 15, 20, 34)), (Quarter.FULL, utc(2027, 1, 22, 12, 17)),
            (Quarter.LAST, utc(2027, 1, 29, 10, 55)), (Quarter.NEW, utc(2027, 2, 6, 15, 56)),
            (Quarter.FIRST, utc(2027, 2, 14, 7, 58)), (Quarter.FULL, utc(2027, 2, 20, 23, 23)),
        )
        found = phase_events(utc(2026, 12, 1), utc(2027, 2, 21))
        self.assertEqual([event.quarter for event in found], [quarter for quarter, _ in published])
        for event, (_, moment) in zip(found, published):
            with self.subTest(moment):
                self.assertLessEqual(abs(event.moment - moment), dt.timedelta(minutes=10))

    def test_illumination_matches_published_values(self):
        for moment, percent in ((utc(2026, 12, 21, 12), 90), (utc(2027, 6, 21, 12), 95),
                                (utc(2027, 3, 20, 12), 95), (utc(2027, 1, 10, 12), 6)):
            with self.subTest(moment):
                self.assertAlmostEqual(illuminated_fraction(moment) * 100, percent, delta=2)

    def test_name_direction_and_next_phase(self):
        events = phase_events(utc(2026, 11, 1), utc(2027, 2, 1))
        for day, expected in (
            (dt.date(2026, 12, 11), ("Falce crescente", True, "Luna piena il 24 dicembre")),
            (dt.date(2026, 12, 17), ("Primo quarto", True, "Luna piena il 24 dicembre")),
            (dt.date(2026, 12, 24), ("Luna piena", False, "Luna nuova il 7 gennaio")),
            (dt.date(2026, 12, 26), ("Gibbosa calante", False, "Luna nuova il 7 gennaio")),
            (dt.date(2027, 1, 7), ("Luna nuova", True, "Luna piena il 22 gennaio")),
        ):
            with self.subTest(day):
                self.assertEqual(moon_today(day, events, rome_time), expected)


class FakeSearch:
    def __init__(self):
        self.calls, self.error = [], None

    def __call__(self, name, hint, country):
        self.calls.append((name, hint, country))
        if self.error:
            raise self.error
        return ROME


class PluginTest(unittest.TestCase):
    def setUp(self):
        self.search = FakeSearch()
        self.plugin = SunMoonPlugin(self.search, rome_time)
        self.fields = PluginRegistry().info("sun_moon").fields

    def render(self, memory, city="Roma"):
        context = RenderContext(size=PANEL_SIZE, now=at(10), data_dir=Path("."), state=memory, rng=random.Random(1))
        return self.plugin.render(context, validate_settings(self.fields, {"city": city}))

    def test_city_is_searched_once(self):
        memory = {}
        first = self.render(memory)
        self.assertEqual(self.render(memory).tobytes(), first.tobytes())
        self.assertEqual(self.search.calls, [("Roma", "", "IT")])
        self.render(memory, "Milano")
        self.assertEqual(len(self.search.calls), 2)

    def test_missing_city_and_network_failure(self):
        with self.assertRaisesRegex(PluginError, "nome della città"):
            self.render({}, "")
        self.search.error = NetworkError("x")
        with self.assertRaisesRegex(PluginError, "non raggiungibili"):
            self.render({})

    def test_view_of_a_winter_day(self):
        view = sky_view(ROME, at(10, day=21), rome_time)
        self.assertEqual((view.city, view.phase_name, view.southern), ("Roma", "Gibbosa crescente", False))
        self.assertRegex(view.sunrise, r"^07:3[2-6]$")
        self.assertRegex(view.sunset, r"^16:4[0-4]$")
        self.assertRegex(view.day_length, r"^9 h 0[6-9] min$")

    def test_picture_uses_only_panel_colours_and_lights_the_right_side(self):
        view = sky_view(ROME, at(10, day=17), rome_time)
        for changes in ({}, {"southern": True}, {"illumination": 0.0}, {"illumination": 1.0},
                        {"sunrise": None, "sunset": None, "sun_note": "Il sole non sorge"}):
            with self.subTest(str(changes)):
                image = draw_sky(PANEL_SIZE, replace(view, **changes))
                self.assertLessEqual({c for _, c in image.getcolors(1 << 20)}, set(PURE_PALETTE))
        crescent = replace(view, illumination=0.2, waxing=True)
        for southern, lit, dark in ((False, 700, 500), (True, 500, 700)):
            image = draw_sky(PANEL_SIZE, replace(crescent, southern=southern))
            self.assertEqual(image.getpixel((lit, MOON_CENTRE_Y)), YELLOW)
            self.assertNotEqual(image.getpixel((dark, MOON_CENTRE_Y)), YELLOW)
