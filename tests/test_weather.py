"""Plugin meteo: rete sicura, validazione delle risposte, memoria, disegno."""

from __future__ import annotations

import copy
import io
import json
import random
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

from quadretto.core import net
from quadretto.core.errors import PluginError
from quadretto.core.imaging import PURE_PALETTE
from quadretto.core.plugin import RenderContext
from quadretto.core.registry import PluginRegistry
from quadretto.core.schema import validate_settings
from quadretto.plugins.weather.icons import Sky, describe, draw_icon
from quadretto.plugins.weather.layout import WeatherView, degrees, freshness
from quadretto.plugins.weather.openmeteo import (
    FORECAST_HOST,
    GEOCODING_HOST,
    InvalidData,
    OpenMeteo,
    choose_place,
    parse_forecast,
    parse_place,
)
from quadretto.plugins.weather.plugin import WeatherPlugin, parse_query

from .support import at

ROME = {"name": "Roma", "admin1": "Lazio", "admin2": "Provincia di Roma", "country": "Italia",
        "latitude": 41.89193, "longitude": 12.51133}
SAN_MARTINO_BG = {"name": "San Martino", "admin1": "Lombardia", "admin2": "Provincia di Bergamo",
                  "country": "Italia", "latitude": 45.6, "longitude": 9.7}
SAN_MARTINO_TO = {"name": "San Martino", "admin1": "Piemonte", "admin2": "Provincia di Torino",
                  "country": "Italia", "latitude": 45.1, "longitude": 7.6}
FORECAST = {
    "latitude": 41.9,
    "current": {"time": "2026-12-11T14:45", "temperature_2m": 15.4, "apparent_temperature": 14.2,
                "weather_code": 61, "is_day": 1, "wind_speed_10m": 7.6},
    "daily": {"time": ["2026-12-11", "2026-12-12", "2026-12-13", "2026-12-14"],
              "weather_code": [61, 45, 3, 95], "temperature_2m_max": [15.5, 14.5, 13.6, 14.2],
              "temperature_2m_min": [5.8, -2.3, 0.6, 5.1], "precipitation_probability_max": [100, 0, None, 60]},
}


class FakeService:
    """Al posto di `fetch_json`: registra le chiamate e risponde con i dati preparati (o fallisce)."""

    def __init__(self, places=(ROME,), forecast=FORECAST) -> None:
        self.places = {"results": list(places)} if places else {"generationtime_ms": 0.1}
        self.forecast = forecast
        self.calls: list[tuple[str, str, dict]] = []
        self.offline = False

    def __call__(self, host, path, params):
        self.calls.append((host, path, dict(params)))
        if self.offline:
            raise net.NetworkError("servizio non raggiungibile")
        return copy.deepcopy(self.places if host == GEOCODING_HOST else self.forecast)

    def hosts(self) -> list[str]:
        return [host for host, _, _ in self.calls]


def context(state: dict, now=None) -> RenderContext:
    return RenderContext(size=(800, 480), now=now or at(14, 40), data_dir=Path("."), state=state,
                         rng=random.Random(1))


def render(service: FakeService, state: dict | None = None, city="Roma", country="IT", now=None):
    state = {} if state is None else state
    image = WeatherPlugin(OpenMeteo(service)).render(context(state, now), {"city": city, "country": country})
    return image, state


class NetworkRulesTest(unittest.TestCase):
    def test_url_is_https_to_the_given_host_with_encoded_parameters(self):
        url = net.build_url("api.open-meteo.com", "/v1/search", {"name": "Reggio nell'Emilia&x=1"})
        self.assertEqual(url, "https://api.open-meteo.com/v1/search?name=Reggio+nell%27Emilia%26x%3D1")

    def test_hosts_with_credentials_ports_or_paths_are_refused(self):
        for host in ("", "evil.com@api.open-meteo.com", "api.open-meteo.com:8080", "a.com/b"):
            with self.subTest(host), self.assertRaises(ValueError):
                net.build_url(host, "/v1/search", {})

    def test_redirects_are_refused(self):
        handler = net._NoRedirect()
        request = mock.Mock(full_url="https://api.open-meteo.com/x")
        with self.assertRaises(net.urllib.error.HTTPError):
            handler.redirect_request(request, None, 302, "Found", {}, "https://elsewhere.example/")

    def test_responses_over_the_limit_are_refused(self):
        with self.assertRaises(net.NetworkError):
            net.read_limited(io.BytesIO(b"x" * 1000), 999, deadline=float("inf"))
        self.assertEqual(net.read_limited(io.BytesIO(b"x" * 1000), 1000, deadline=float("inf")), b"x" * 1000)

    def test_slow_responses_are_cut_at_the_deadline(self):
        with self.assertRaises(net.NetworkError):
            net.read_limited(io.BytesIO(b"x"), 100, deadline=0.0)

    def test_json_without_nan_or_infinity(self):
        for body in (b'{"a": NaN}', b'{"a": Infinity}', b"\xff", b"{"):
            with self.subTest(body), self.assertRaises(net.NetworkError):
                net.parse_json(body)
        self.assertEqual(net.parse_json(b'{"a": 1}'), {"a": 1})

    def test_certificates_are_verified_and_environment_proxies_ignored(self):
        opener = net._opener()
        https = next(h for h in opener.handlers if isinstance(h, net.urllib.request.HTTPSHandler))
        self.assertEqual(https._context.verify_mode, net.ssl.CERT_REQUIRED)
        self.assertTrue(https._context.check_hostname)
        proxies = [h for h in opener.handlers if isinstance(h, net.urllib.request.ProxyHandler)]
        self.assertTrue(all(not h.proxies for h in proxies))


class ValidationTest(unittest.TestCase):
    def test_valid_forecast_keeps_only_the_fields_in_use(self):
        forecast = parse_forecast(FORECAST)
        self.assertEqual(forecast.current.temperature, 15.4)
        self.assertEqual([day.rain for day in forecast.days], [100, 0, None, 60])
        self.assertNotIn("latitude", forecast.raw)
        self.assertNotIn("time", forecast.raw["current"])
        self.assertEqual(parse_forecast(json.loads(json.dumps(forecast.raw))), forecast)

    def test_out_of_range_or_wrong_types_are_refused(self):
        cases = {
            "temperatura assurda": ("current", "temperature_2m", 300),
            "booleano come numero": ("current", "temperature_2m", True),
            "testo come numero": ("current", "wind_speed_10m", "7"),
            "codice negativo": ("current", "weather_code", -1),
            "codice decimale": ("current", "weather_code", 3.0),
            "pioggia oltre 100": ("daily", "precipitation_probability_max", [101, 0, 0, 0]),
            "serie corta": ("daily", "temperature_2m_max", [1, 2]),
            "data falsa": ("daily", "time", ["2026-02-30", "2026-12-12", "2026-12-13", "2026-12-14"]),
            "data con ora": ("daily", "time", ["2026-12-11T00:00", "2026-12-12", "2026-12-13", "2026-12-14"]),
        }
        for name, (block, key, value) in cases.items():
            data = copy.deepcopy(FORECAST)
            data[block][key] = value
            with self.subTest(name), self.assertRaises(InvalidData):
                parse_forecast(data)

    def test_missing_blocks_are_refused(self):
        for data in ({}, {"current": FORECAST["current"]}, [], {"current": [], "daily": {}}):
            with self.subTest(data), self.assertRaises(InvalidData):
                parse_forecast(data)

    def test_place_names_with_control_characters_are_refused(self):
        with self.assertRaises(InvalidData):
            parse_place({**ROME, "name": "Roma‮"})
        with self.assertRaises(InvalidData):
            parse_place({**ROME, "latitude": 91})
        self.assertEqual(parse_place({**ROME, "admin1": None}).region, "")

    def test_place_choice_follows_the_zone_hint(self):
        data = {"results": [SAN_MARTINO_TO, SAN_MARTINO_BG]}
        self.assertEqual(choose_place(data, "").region, "Piemonte")
        self.assertEqual(choose_place(data, "bergamo").region, "Lombardia")
        with self.assertRaises(PluginError):
            choose_place(data, "Sicilia")
        with self.assertRaises(PluginError):
            choose_place({"generationtime_ms": 0.1}, "")
        with self.assertRaises(InvalidData):
            choose_place({"results": [ROME] * 11}, "")

    def test_query_needs_a_name(self):
        self.assertEqual(parse_query("  San Martino ,  Bergamo "), ("San Martino", "Bergamo"))
        for text in ("", " ", "R", ", Bergamo", "x" * 61):
            with self.subTest(text), self.assertRaises(PluginError):
                parse_query(text)


class PluginTest(unittest.TestCase):
    def test_place_is_looked_up_once_and_the_forecast_reused_while_fresh(self):
        service = FakeService()
        _, state = render(service)
        self.assertEqual(service.hosts(), [GEOCODING_HOST, FORECAST_HOST])
        self.assertEqual(service.calls[0][2]["countryCode"], "IT")
        self.assertEqual(service.calls[1][2]["latitude"], "41.8919")

        render(service, state, now=at(14, 45))
        self.assertEqual(len(service.calls), 2)
        render(service, state, now=at(14, 55))
        self.assertEqual(service.hosts()[2:], [FORECAST_HOST])

    def test_state_survives_a_json_round_trip(self):
        service = FakeService()
        _, state = render(service)
        restored = json.loads(json.dumps(state, allow_nan=False))
        render(service, restored, now=at(14, 45))
        self.assertEqual(len(service.calls), 2)

    def test_changing_city_or_country_searches_again_and_drops_the_old_forecast(self):
        service = FakeService()
        _, state = render(service)
        render(service, state, city="Roma", country="ALL", now=at(14, 45))
        self.assertEqual(service.hosts()[2:], [GEOCODING_HOST, FORECAST_HOST])
        self.assertNotIn("countryCode", service.calls[2][2])

    def test_without_network_the_saved_forecast_is_shown_as_old(self):
        service = FakeService()
        _, state = render(service)
        service.offline = True
        with self.assertLogs("quadretto.plugins.weather.plugin", "WARNING"):
            render(service, state, now=at(18, 0))
        self.assertEqual(state["fetched_at"], at(14, 40).isoformat())

    def test_too_old_or_missing_forecast_is_an_error(self):
        service = FakeService()
        _, state = render(service)
        service.offline = True
        with self.assertRaises(PluginError):
            render(service, state, now=at(14, 40) + timedelta(hours=12))
        with self.assertRaises(PluginError):
            render(FakeService(), {}, city="")
        offline = FakeService()
        offline.offline = True
        with self.assertRaises(PluginError) as raised:
            render(offline)
        self.assertNotIn("open-meteo", str(raised.exception))

    def test_forecast_that_does_not_cover_today_is_an_error(self):
        with self.assertRaises(PluginError):
            render(FakeService(), now=at(10, 0, day=20))

    def test_corrupt_saved_state_is_ignored(self):
        service = FakeService()
        _, state = render(service)
        state["place"]["latitude"] = "x"
        state["forecast"]["current"]["temperature_2m"] = 999
        with self.assertLogs("quadretto.plugins.weather.plugin", "WARNING"):
            render(service, state, now=at(14, 45))
        self.assertEqual(service.hosts()[2:], [GEOCODING_HOST, FORECAST_HOST])

    def test_image_uses_only_pure_panel_colours(self):
        for code, is_day in ((0, 1), (2, 0), (45, 1), (63, 1), (75, 0), (82, 1), (99, 1), (42, 1)):
            data = copy.deepcopy(FORECAST)
            data["current"].update(weather_code=code, is_day=is_day)
            with self.subTest(code=code):
                image, _ = render(FakeService(forecast=data))
                self.assertEqual(image.size, (800, 480))
                self.assertLessEqual({colour for _, colour in image.getcolors(1 << 20)}, set(PURE_PALETTE))


class PresentationTest(unittest.TestCase):
    def test_every_icon_is_drawn_in_pure_colours(self):
        for sky in Sky:
            for night in (False, True):
                with self.subTest(sky=sky, night=night):
                    colours = {colour for _, colour in draw_icon(sky, 96, night).getcolors(1 << 16)}
                    self.assertLessEqual(colours, set(PURE_PALETTE))

    def test_unknown_codes_have_a_generic_description(self):
        self.assertEqual(describe(0), ("Sereno", Sky.CLEAR))
        self.assertEqual(describe(42)[0], "Variabile")

    def test_rounding_and_freshness_label(self):
        self.assertEqual([degrees(v) for v in (14.5, -2.3, -2.5, 0.4)], ["15°", "-2°", "-2°", "0°"])
        view = WeatherView(place=parse_place(ROME), current=parse_forecast(FORECAST).current,
                           days=parse_forecast(FORECAST).days, fetched_at=at(9, 5), stale=False)
        self.assertEqual(freshness(view, at(9, 10)), "aggiornato alle 09:05")
        old = WeatherView(**{**view.__dict__, "stale": True})
        self.assertEqual(freshness(old, at(18, 0)), "dati delle 09:05")
        self.assertEqual(freshness(old, at(1, 0, day=12)), "dati del 11/12 09:05")

    def test_manifest_defaults_are_valid(self):
        info = PluginRegistry().info("weather")
        self.assertEqual(validate_settings(info.fields, {}), {"city": "", "country": "IT"})
        self.assertFalse(info.photographic)


if __name__ == "__main__":
    unittest.main()
