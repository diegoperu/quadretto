"""Interfaccia web: accesso, CSRF, header, Host, limiti, pagine e modifiche alle impostazioni."""

import io
import json
import random
import re
import unittest
from pathlib import Path
from datetime import datetime, timedelta

from argon2 import PasswordHasher
from PIL import Image

from quadretto.core.config import load_config
from quadretto.core.state import State, save_state
from quadretto.web.app import MAX_REQUEST_BYTES, create_app
from quadretto.web.auth import LoginThrottle, PasswordStore
from quadretto.web.config import WebConfig
from tests.support import ROME_WINTER, TempDirTestCase

FAST = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)
PASSWORD = "password di prova"
BASE = "http://quadretto.local"
NOW = datetime(2026, 12, 11, 14, 40, tzinfo=ROME_WINTER)


def jpeg_bytes(size=(1200, 800), colour=(200, 80, 40)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, colour).save(buffer, format="JPEG")
    return buffer.getvalue()


class WebTestCase(TempDirTestCase):
    secure = False

    def setUp(self):
        super().setUp()
        self.data = self.tmp / "data"
        self.web = self.tmp / "web"
        self.data.mkdir()
        (self.data / "settings.json").write_text(json.dumps({
            "version": 1,
            "playlist": [
                {"id": "foto", "plugin": "photos", "duration_minutes": 60, "settings": {"order": "random"}},
                {"id": "capodanno", "plugin": "countdown", "duration_minutes": 15},
            ],
        }), encoding="utf-8")
        self.now = NOW
        self.passwords = PasswordStore(self.web / "password", FAST)
        self.web.mkdir()
        self.passwords.set(PASSWORD)
        self.throttle = LoginThrottle()
        self.app = create_app(
            WebConfig(data_dir=self.data, web_dir=self.web, secure_cookies=self.secure,
                      host_names=("quadretto.local", "localhost")),
            passwords=self.passwords, throttle=self.throttle, clock=lambda: self.now,
        )
        self.client = self.app.test_client()

    def get(self, path, **kwargs):
        return self.client.get(path, base_url=BASE, **kwargs)

    def post(self, path, data=None, csrf=True, **kwargs):
        data = dict(data or {})
        if csrf:
            data["csrf_token"] = self.csrf_token()
        return self.client.post(path, base_url=BASE, data=data, **kwargs)

    def csrf_token(self) -> str:
        page = self.get("/accesso" if not self.logged_in() else "/sistema").get_data(as_text=True)
        return re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)

    def logged_in(self) -> bool:
        return self.client.get_cookie("quadretto", domain="quadretto.local") is not None

    def login(self, password=PASSWORD):
        return self.post("/accesso", {"password": password})


class AccessTest(WebTestCase):
    def test_pages_require_login(self):
        for path in ("/", "/foto", "/playlist", "/sistema", "/ora.png"):
            with self.subTest(path):
                response = self.get(path)
                self.assertEqual(response.status_code, 302)
                self.assertTrue(response.headers["Location"].endswith("/accesso"))

    def test_json_requires_login_with_401(self):
        self.assertEqual(self.get("/stato.json", headers={"Accept": "application/json"}).status_code, 401)

    def test_login_and_logout(self):
        response = self.login()
        self.assertEqual(response.status_code, 303)
        self.assertEqual(self.get("/").status_code, 200)
        self.assertEqual(self.post("/esci").status_code, 303)
        self.assertEqual(self.get("/").status_code, 302)

    def test_wrong_password(self):
        response = self.login("sbagliata")
        self.assertEqual(response.status_code, 401)
        self.assertIn("Password sbagliata", response.get_data(as_text=True))
        self.assertEqual(self.get("/").status_code, 302)

    def test_throttled_after_five_failures_even_with_right_password(self):
        for _ in range(5):
            self.login("sbagliata")
        response = self.login()
        self.assertEqual(response.status_code, 429)
        self.assertIn("Retry-After", response.headers)
        self.assertEqual(self.get("/").status_code, 302)

    def test_login_without_password_set(self):
        (self.web / "password").unlink()
        response = self.get("/accesso")
        self.assertEqual(response.status_code, 503)
        self.assertIn("non è ancora stata impostata", response.get_data(as_text=True))

    def test_login_rotates_the_session_token(self):
        self.login()
        first = self.client.get_cookie("quadretto", domain="quadretto.local").value
        self.post("/esci")
        self.login()
        second = self.client.get_cookie("quadretto", domain="quadretto.local").value
        self.assertNotEqual(first, second)
        self.client.set_cookie("quadretto", first, domain="quadretto.local")
        self.assertEqual(self.get("/").status_code, 302)

    def test_logout_everywhere(self):
        self.login()
        other = self.app.test_client()
        other.post("/accesso", base_url=BASE, data={"password": PASSWORD, "csrf_token": self._token_for(other)})
        self.assertEqual(other.get("/", base_url=BASE).status_code, 200)
        self.assertEqual(self.post("/sistema/esci-ovunque").status_code, 303)
        self.assertEqual(other.get("/", base_url=BASE).status_code, 302)
        self.assertEqual(self.get("/").status_code, 302)

    def _token_for(self, client):
        page = client.get("/accesso", base_url=BASE).get_data(as_text=True)
        return re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)

    def test_change_password(self):
        self.login()
        response = self.post("/sistema/password", {"attuale": PASSWORD, "nuova": "una nuova password",
                                                   "ripeti": "una nuova password"})
        self.assertEqual(response.status_code, 303)
        self.assertEqual(self.get("/").status_code, 200)
        self.assertTrue(self.passwords.verify("una nuova password"))
        self.assertFalse(self.passwords.verify(PASSWORD))

    def test_change_password_needs_current_one(self):
        self.login()
        self.post("/sistema/password", {"attuale": "sbagliata", "nuova": "una nuova password",
                                        "ripeti": "una nuova password"})
        self.assertTrue(self.passwords.verify(PASSWORD))
        page = self.get("/sistema").get_data(as_text=True)
        self.assertIn("La password attuale è sbagliata", page)

    def test_change_password_rules(self):
        self.login()
        self.post("/sistema/password", {"attuale": PASSWORD, "nuova": "corta", "ripeti": "corta"})
        self.assertTrue(self.passwords.verify(PASSWORD))


class ProtectionTest(WebTestCase):
    def test_post_without_csrf_token_is_refused(self):
        self.login()
        for path in ("/aggiorna", "/esci", "/sistema/esci-ovunque", "/playlist/generale"):
            with self.subTest(path):
                self.assertEqual(self.post(path, csrf=False).status_code, 400)
        self.assertEqual(self.get("/").status_code, 200)

    def test_body_of_anonymous_posts_is_not_read(self):
        response = self.client.post("/foto", base_url=BASE, data={"foto": (io.BytesIO(b"x" * 1000), "a.jpg")},
                                    content_type="multipart/form-data")
        self.assertEqual(response.status_code, 401)

    def test_login_also_needs_csrf(self):
        self.assertEqual(self.post("/accesso", {"password": PASSWORD}, csrf=False).status_code, 400)

    def test_security_headers(self):
        response = self.get("/accesso")
        self.assertIn("script-src 'self'", response.headers["Content-Security-Policy"])
        self.assertIn("frame-ancestors 'none'", response.headers["Content-Security-Policy"])
        self.assertNotIn("unsafe-inline", response.headers["Content-Security-Policy"])
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(response.headers["X-Frame-Options"], "DENY")
        self.assertEqual(response.headers["Referrer-Policy"], "same-origin")
        self.assertEqual(response.headers["Cache-Control"], "no-store")

    def test_session_cookie_flags(self):
        response = self.login()
        cookie = next(value for value in response.headers.getlist("Set-Cookie") if value.startswith("quadretto="))
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Strict", cookie)
        self.assertIn("Max-Age=2592000", cookie)

    def test_foreign_host_refused(self):
        self.assertEqual(self.client.get("/accesso", base_url="http://attaccante.example").status_code, 400)

    def test_ip_hosts_accepted(self):
        for base in ("http://192.168.1.154", "http://[fe80::1]:8443", "http://localhost:8081"):
            with self.subTest(base):
                self.assertEqual(self.client.get("/accesso", base_url=base).status_code, 200)

    def test_templates_escape_user_text(self):
        self.login()
        self.post("/playlist/capodanno", {"enabled": "1", "duration_minutes": "15",
                                          "s_title": "<script>alert(1)</script>", "s_date": "2027-01-01",
                                          "s_colour": "red"})
        page = self.get("/playlist/capodanno").get_data(as_text=True)
        self.assertNotIn("<script>alert(1)</script>", page)
        self.assertIn("&lt;script&gt;", page)

    def test_errors_do_not_leak_details(self):
        self.login()
        response = self.get("/non-esiste")
        self.assertEqual(response.status_code, 404)
        self.assertNotIn("Traceback", response.get_data(as_text=True))


class SecureCookieTest(WebTestCase):
    secure = True

    def test_cookies_are_secure_and_host_prefixed(self):
        token = re.search(r'name="csrf_token" value="([^"]+)"',
                          self.client.get("/accesso", base_url="https://quadretto.local",
                                          headers={"Referer": "https://quadretto.local/accesso"})
                          .get_data(as_text=True)).group(1)
        response = self.client.post("/accesso", base_url="https://quadretto.local",
                                    headers={"Referer": "https://quadretto.local/accesso"},
                                    data={"password": PASSWORD, "csrf_token": token})
        self.assertEqual(response.status_code, 303)
        cookies = response.headers.getlist("Set-Cookie")
        session_cookie = next(value for value in cookies if value.startswith("__Host-quadretto="))
        self.assertIn("Secure", session_cookie)
        self.assertIn("Path=/", session_cookie)
        self.assertNotIn("Domain", session_cookie)


class NowPageTest(WebTestCase):
    def setUp(self):
        super().setUp()
        self.login()

    def test_status_and_next_change(self):
        save_state(self.data / "state.json", State(current_item="foto", shown_at=NOW - timedelta(minutes=8),
                                                   refreshed_at=NOW - timedelta(minutes=8)))
        page = self.get("/").get_data(as_text=True)
        self.assertIn("Foto", page)
        self.assertIn("15:32", page)
        data = self.get("/stato.json").get_json()
        self.assertEqual(data["current"], "foto")
        self.assertFalse(data["request_pending"])

    def test_refresh_request_writes_the_file(self):
        response = self.post("/aggiorna")
        self.assertEqual(response.status_code, 303)
        self.assertTrue((self.data / "refresh-request").is_file())
        response = self.post("/aggiorna", headers={"Accept": "application/json"})
        self.assertIn("già richiesto", response.get_json()["message"])

    def test_refresh_refused_within_180_seconds(self):
        save_state(self.data / "state.json", State(current_item="foto", shown_at=NOW - timedelta(seconds=60),
                                                   refreshed_at=NOW - timedelta(seconds=60)))
        response = self.post("/aggiorna", headers={"Accept": "application/json"})
        self.assertEqual(response.status_code, 409)
        self.assertFalse((self.data / "refresh-request").exists())

    def test_preview_missing_is_404(self):
        self.assertEqual(self.get("/ora.png").status_code, 404)


class PhotoPagesTest(WebTestCase):
    def setUp(self):
        super().setUp()
        self.login()

    def upload(self, *contents, json_answer=False):
        files = [(io.BytesIO(content), f"foto{n}.jpg") for n, content in enumerate(contents)]
        headers = {"Accept": "application/json"} if json_answer else {}
        return self.post("/foto", {"foto": files}, content_type="multipart/form-data", headers=headers)

    def test_upload_list_thumbnail_and_remove(self):
        answer = self.upload(jpeg_bytes(), json_answer=True).get_json()
        self.assertTrue(answer["ok"])
        photo_id = answer["added"][0]
        self.assertIn(photo_id, self.get("/foto").get_data(as_text=True))
        with self.get(f"/foto/{photo_id}/miniatura.jpg") as thumb:
            self.assertEqual(thumb.status_code, 200)
            self.assertEqual(Image.open(io.BytesIO(thumb.data)).size, (320, 192))
        with self.get(f"/foto/{photo_id}.jpg") as full:
            self.assertEqual(full.status_code, 200)
            self.assertEqual(full.headers["Cache-Control"], "private, max-age=31536000, immutable")
        self.assertEqual(self.post(f"/foto/{photo_id}/elimina").status_code, 303)
        self.assertEqual(self.get(f"/foto/{photo_id}.jpg").status_code, 404)
        self.assertFalse((self.web / "thumbnails" / f"{photo_id}.jpg").exists())

    def test_invalid_file_is_reported_without_details(self):
        answer = self.upload(b"non sono una foto", json_answer=True)
        self.assertEqual(answer.status_code, 422)
        self.assertIn("Foto 1:", answer.get_json()["message"])
        self.assertNotIn("Traceback", answer.get_json()["message"])

    def test_real_sized_photo_is_accepted(self):
        # I byte di un JPEG vero contengono falsi inizi di riga: il parser dei moduli ne trattiene una coda, che con
        # un limite in memoria pari al suo blocco di lettura (64 KB) faceva rifiutare ogni foto con 413.
        noise = Image.frombytes("RGB", (1200, 800), random.Random(7).randbytes(1200 * 800 * 3))
        buffer = io.BytesIO()
        noise.save(buffer, "JPEG", quality=90)
        self.assertGreater(len(buffer.getvalue()), 500_000)
        response = self.upload(buffer.getvalue(), json_answer=True)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_json()["ok"])

    def test_request_too_large_is_refused(self):
        response = self.upload(b"x" * (MAX_REQUEST_BYTES + 1), json_answer=True)
        self.assertEqual(response.status_code, 413)
        # Lo script del telefono mostra "message": senza, il motivo del rifiuto non si vede.
        self.assertIn("25 MB", response.get_json()["message"])

    def test_bad_ids_never_reach_the_disk(self):
        for path in ("/foto/..%2Fsettings.jpg", "/foto/20261211000000000000-zzzzzzzz.jpg",
                     "/foto/20261211000000000000-0000000a/miniatura.jpg"):
            with self.subTest(path):
                self.assertEqual(self.get(path).status_code, 404)
        self.assertEqual(self.post("/foto/qualcosa/elimina").status_code, 404)


class PlaylistPagesTest(WebTestCase):
    def setUp(self):
        super().setUp()
        self.login()

    def config(self):
        return load_config(self.data / "settings.json")

    def test_pages_render(self):
        for path in ("/playlist", "/playlist/foto", "/playlist/capodanno", "/sistema"):
            with self.subTest(path):
                self.assertEqual(self.get(path).status_code, 200)

    def test_edit_item_from_the_schema(self):
        response = self.post("/playlist/capodanno", {"duration_minutes": "30", "s_title": "Compleanno",
                                                     "s_date": "2027-03-14", "s_colour": "blue"})
        self.assertEqual(response.status_code, 303)
        item = self.config().items[1]
        self.assertFalse(item.enabled)
        self.assertEqual(item.duration_minutes, 30)
        self.assertEqual(dict(item.settings), {"title": "Compleanno", "date": "2027-03-14", "colour": "blue"})

    def test_invalid_values_are_not_saved(self):
        before = self.config()
        for form in (
            {"enabled": "1", "duration_minutes": "5", "s_title": "x", "s_date": "2027-01-01", "s_colour": "red"},
            {"enabled": "1", "duration_minutes": "60", "s_title": "x", "s_date": "2027-02-30", "s_colour": "red"},
            {"enabled": "1", "duration_minutes": "60", "s_title": "x", "s_date": "2027-01-01", "s_colour": "pink"},
            {"enabled": "1", "duration_minutes": "1e3", "s_title": "x", "s_date": "2027-01-01", "s_colour": "red"},
        ):
            with self.subTest(form):
                self.post("/playlist/capodanno", form)
                self.assertEqual(self.config(), before)

    def test_general_and_panel_settings(self):
        self.post("/playlist/generale", {"order": "random", "pausa_enabled": "1",
                                         "pausa_start": "22:30", "pausa_end": "06:45"})
        self.post("/sistema/pannello", {"saturation": "0,6", "color": "1.5", "contrast": "1.4",
                                         "brightness": "1.1", "sharpness": "1.2"})
        config = self.config()
        self.assertEqual(config.order, "random")
        self.assertEqual((config.night_pause.start, config.night_pause.end), ("22:30", "06:45"))
        self.assertEqual(config.display.saturation, 0.6)
        self.assertFalse(config.display.upside_down)

    def test_add_move_remove(self):
        response = self.post("/playlist/aggiungi", {"plugin": "countdown"})
        self.assertEqual(response.status_code, 303)
        new_id = self.config().items[-1].id
        self.assertTrue(new_id.startswith("countdown-"))
        self.post(f"/playlist/{new_id}/sposta", {"direzione": "su"})
        self.assertEqual(self.config().items[1].id, new_id)
        self.post(f"/playlist/{new_id}/elimina")
        self.assertEqual([item.id for item in self.config().items], ["foto", "capodanno"])

    def test_past_date_is_refused_instead_of_vanishing_later(self):
        self.post("/playlist/capodanno", {"enabled": "1", "duration_minutes": "15", "s_title": "x",
                                          "s_date": "2020-01-01", "s_colour": "red"})
        self.assertNotIn("date", self.config().items[1].settings)
        self.assertIn("La data è già passata", self.get("/playlist/capodanno").get_data(as_text=True))

    def test_new_countdown_starts_in_the_future(self):
        self.now = self.now.replace(year=2030)
        self.post("/playlist/aggiungi", {"plugin": "countdown"})
        self.assertEqual(self.config().items[-1].settings["date"], "2031-01-01")

    def test_unknown_plugin_and_item(self):
        before = self.config()
        self.post("/playlist/aggiungi", {"plugin": "../../etc"})
        self.assertEqual(self.config(), before)
        self.assertEqual(self.get("/playlist/non-esiste").status_code, 404)
        self.assertEqual(self.post("/playlist/non-esiste/elimina").status_code, 404)


if __name__ == "__main__":
    unittest.main()


class InterfaceTest(WebTestCase):
    """Vincoli della grafica: niente stile o script inline (CSP), risorse solo locali, nomi italiani."""

    PAGES = ("/", "/foto", "/playlist", "/playlist/foto", "/playlist/capodanno", "/sistema", "/accesso")

    def setUp(self):
        super().setUp()
        self.login()

    def test_no_inline_style_or_script_and_no_external_resources(self):
        for path in self.PAGES:
            html = self.get(path).get_data(as_text=True)
            with self.subTest(path):
                self.assertNotRegex(html, r'\sstyle\s*=')
                self.assertNotRegex(html, r'\son[a-z]+\s*=')
                self.assertNotRegex(html, r'<style')
                self.assertNotRegex(html, r'<script(?![^>]*\ssrc=)')
                self.assertNotRegex(html, r'(?:src|href|action)="https?://')

    def test_static_files_and_font_are_public(self):
        anonymous = self.app.test_client()
        for path, kind in (("/static/quadretto.css", "text/css"), ("/static/quadretto.js", "javascript"),
                           ("/nunito.ttf", "font")):
            with self.subTest(path), anonymous.get(path, base_url=BASE) as response:
                self.assertEqual(response.status_code, 200)
                self.assertIn(kind, response.headers["Content-Type"])
        self.assertIn("font-src 'self'", anonymous.get("/accesso", base_url=BASE).headers["Content-Security-Policy"])

    def test_choices_show_italian_names(self):
        page = self.get("/playlist/capodanno").get_data(as_text=True)
        self.assertIn(">Rosso<", page)
        self.assertNotIn(">red<", page)
        page = self.get("/playlist/foto").get_data(as_text=True)
        self.assertIn(">A caso<", page)
        self.assertIn(">In ordine di caricamento<", page)
        self.assertIn(">In ordine<", self.get("/playlist").get_data(as_text=True))

    def test_deleting_a_photo_asks_first(self):
        photo_id = PhotoPagesTest.upload(self, jpeg_bytes(), json_answer=True).get_json()["added"][0]
        confirm = self.get(f"/foto/{photo_id}/elimina")
        self.assertEqual(confirm.status_code, 200)
        self.assertIn("Eliminare questa foto?", confirm.get_data(as_text=True))
        self.assertEqual(self.get(f"/foto/{photo_id}/miniatura.jpg").status_code, 200)
        self.assertEqual(self.get("/foto/20261211000000000000-0000000a/elimina").status_code, 404)

    def test_now_page_draws_the_day(self):
        save_state(self.data / "state.json", State(current_item="foto", shown_at=NOW - timedelta(minutes=8),
                                                   refreshed_at=NOW - timedelta(minutes=8)))
        page = self.get("/").get_data(as_text=True)
        self.assertIn('class="voce m-blue"', page)
        self.assertIn('class="voce m-red"', page)
        self.assertIn("notte-fondo", page)
        self.assertIn("Pausa notturna", self.get("/playlist").get_data(as_text=True))


class RibbonTest(unittest.TestCase):
    def ribbon(self, now=NOW, **general):
        from quadretto.core.config import parse_config
        from quadretto.web.status import day_ribbon

        config = parse_config({"version": 1, **general, "playlist": [
            {"id": "foto", "plugin": "photos", "duration_minutes": 60},
            {"id": "cd", "plugin": "countdown", "duration_minutes": 30},
        ]})
        state = State(current_item="foto", shown_at=now.replace(hour=14, minute=0))
        return day_ribbon(config, state, now)

    def test_night_pause_across_midnight_is_two_spans(self):
        nights = [s for s in self.ribbon().segments if s.kind == "night"]
        self.assertEqual([(round(s.start, 1), round(s.start + s.width, 1)) for s in nights], [(0.0, 29.2), (95.8, 100.0)])

    def test_sequential_order_projects_the_next_items_and_skips_the_pause(self):
        items = [s for s in self.ribbon().segments if s.kind == "item"]
        self.assertEqual([s.plugin for s in items[:3]], ["photos", "countdown", "photos"])
        self.assertTrue(all(s.start + s.width <= 95.9 for s in items))

    def covered(self, ribbon):
        """Percentuale del giorno disegnata, senza contare due volte le sovrapposizioni."""
        total, edge = 0.0, 0.0
        for segment in sorted(ribbon.segments, key=lambda s: s.start):
            end = segment.start + segment.width
            total += max(0.0, end - max(segment.start, edge))
            edge = max(edge, end)
        return total

    def test_random_order_fills_the_rest_of_the_day_too(self):
        ribbon = self.ribbon(order="random", shuffle_seed=5)
        items = [s for s in ribbon.segments if s.kind == "item"]
        self.assertGreater(len(items), 5)
        self.assertEqual({s.kind for s in ribbon.segments}, {"item", "night"})

    def test_history_fills_the_past(self):
        from quadretto.core.config import parse_config
        from quadretto.core.state import Aired
        from quadretto.web.status import day_ribbon

        config = parse_config({"version": 1, "playlist": [
            {"id": "foto", "plugin": "photos", "duration_minutes": 60},
            {"id": "cd", "plugin": "countdown", "duration_minutes": 30},
        ]})
        yesterday = NOW.replace(day=10, hour=22, minute=40)
        history = [Aired(yesterday, "weather"), Aired(NOW.replace(hour=7, minute=0), "countdown"),
                   Aired(NOW.replace(hour=14, minute=0), "photos")]
        state = State(current_item="foto", shown_at=NOW.replace(hour=14, minute=0), history=history)
        ribbon = day_ribbon(config, state, NOW)
        self.assertAlmostEqual(self.covered(ribbon), 100, places=1)
        items = [s for s in ribbon.segments if s.kind == "item"]
        self.assertEqual([s.plugin for s in items[:3]], ["weather", "countdown", "photos"])
        # La foto in onda è disegnata una volta sola, non anche dalla storia.
        self.assertEqual(sum(1 for s in items if s.start == items[2].start), 1)

    def test_removed_current_item_keeps_the_bar_full(self):
        from quadretto.core.config import parse_config
        from quadretto.core.state import Aired
        from quadretto.web.status import day_ribbon

        config = parse_config({"version": 1, "playlist": [{"id": "cd", "plugin": "countdown"}]})
        shown = NOW.replace(hour=14, minute=0)
        state = State(current_item="tolto", shown_at=shown,
                      history=[Aired(NOW.replace(day=10, hour=22), "board"), Aired(shown, "board")])
        self.assertAlmostEqual(self.covered(day_ribbon(config, state, NOW)), 100, places=1)

    def test_nothing_shown_yet_draws_only_the_pause(self):
        from quadretto.core.config import default_config
        from quadretto.web.status import day_ribbon

        ribbon = day_ribbon(default_config(), State(), NOW)
        self.assertEqual({s.kind for s in ribbon.segments}, {"night"})
        self.assertEqual(ribbon.plugins, ())


class UpcomingTimesTest(unittest.TestCase):
    def test_sequential_order_gives_start_times_skipping_the_pause(self):
        from quadretto.core.config import parse_config
        from quadretto.core.registry import PluginRegistry
        from quadretto.web.status import build_status

        config = parse_config({"version": 1, "playlist": [
            {"id": "foto", "plugin": "photos", "duration_minutes": 60},
            {"id": "cd", "plugin": "countdown", "duration_minutes": 30},
            {"id": "altro", "plugin": "photos", "duration_minutes": 60},
        ]})
        late = NOW.replace(hour=22, minute=10)
        state = State(current_item="foto", shown_at=late - timedelta(minutes=10))
        status = build_status(config, state, Path("."), PluginRegistry(), late)
        starts = [entry.starts_at.strftime("%d %H:%M") for entry in status.upcoming]
        # foto finisce alle 23:00 = inizio pausa: il prossimo parte alle 07:00 del giorno dopo.
        self.assertEqual(starts, ["12 07:00", "12 07:30"])
        self.assertEqual(status.pause_label, "23:00–07:00")


class WakeProjectionTest(unittest.TestCase):
    PLAYLIST = [
        {"id": "foto", "plugin": "photos", "duration_minutes": 60},
        {"id": "cd", "plugin": "countdown", "duration_minutes": 30},
        {"id": "meteo", "plugin": "weather", "duration_minutes": 45},
    ]

    def status(self, shown, now, current="foto", **general):
        from quadretto.core.config import parse_config
        from quadretto.core.registry import PluginRegistry
        from quadretto.web.status import build_status

        config = parse_config({"version": 1, "playlist": self.PLAYLIST, "wake_item": "meteo", **general})
        state = State(current_item=current, shown_at=shown)
        return build_status(config, state, Path("."), PluginRegistry(), now)

    def starts(self, status):
        return [(e.item.id, e.starts_at.strftime("%d %H:%M") if e.starts_at else None) for e in status.upcoming]

    def test_wake_item_comes_first_after_the_pause_then_the_rotation_follows_it(self):
        late = NOW.replace(hour=22, minute=10)
        status = self.status(late - timedelta(minutes=10), late)
        self.assertEqual(self.starts(status), [("meteo", "12 07:00"), ("cd", "12 08:45")])

    def test_wake_item_cuts_a_long_item_short(self):
        morning = NOW.replace(hour=6, minute=30)
        status = self.status(morning, morning)
        self.assertEqual(status.next_change.strftime("%H:%M"), "07:00")
        self.assertEqual(self.starts(status)[0], ("meteo", "11 07:00"))
        items = [s for s in status.ribbon.segments if s.kind == "item"]
        self.assertEqual([s.plugin for s in items[:3]], ["photos", "weather", "photos"])
        self.assertAlmostEqual(items[0].start + items[0].width, items[1].start, places=2)

    def test_current_wake_item_is_listed_when_it_returns_in_the_morning(self):
        late = NOW.replace(hour=22, minute=30)
        status = self.status(late, late, current="meteo")
        self.assertEqual(self.starts(status)[0], ("meteo", "12 07:00"))

    def test_without_wake_item_the_rotation_resumes(self):
        late = NOW.replace(hour=22, minute=10)
        status = self.status(late - timedelta(minutes=10), late, wake_item="")
        self.assertEqual(self.starts(status), [("cd", "12 07:00"), ("meteo", "12 07:30")])


class ShuffleSaveTest(WebTestCase):
    def test_saving_the_options_shuffles_again(self):
        self.login()
        seeds = set()
        for _ in range(4):
            self.post("/playlist/generale", {"order": "random", "pausa_enabled": "1",
                                             "pausa_start": "23:00", "pausa_end": "07:00"})
            seeds.add(load_config(self.data / "settings.json").shuffle_seed)
        self.assertGreater(len(seeds), 1)


class WakeSettingPageTest(WebTestCase):
    def save(self, **extra):
        return self.post("/playlist/generale", {"order": "sequential", "pausa_enabled": "1",
                                                "pausa_start": "23:00", "pausa_end": "07:00", **extra})

    def stored(self):
        return load_config(self.data / "settings.json").wake_item

    def test_choose_keep_and_clear(self):
        self.login()
        self.assertEqual(self.save(risveglio="capodanno").status_code, 303)
        self.assertEqual(self.stored(), "capodanno")
        page = self.get("/playlist").get_data(as_text=True)
        self.assertRegex(page, r'<option value="capodanno" selected>2\. ')
        self.assertIn("al risveglio", page)
        self.save()
        self.assertEqual(self.stored(), "capodanno")
        self.save(risveglio="")
        self.assertEqual(self.stored(), "")

    def test_only_existing_items_are_accepted(self):
        self.login()
        for bad in ("inesistente", "../settings", "x" * 500):
            with self.subTest(bad=bad[:20]):
                self.assertEqual(self.save(risveglio=bad).status_code, 303)
                self.assertEqual(self.stored(), "")

    def test_labels_are_escaped(self):
        self.login()
        self.post("/playlist/aggiungi", {"plugin": "board"})
        item_id = next(i.id for i in load_config(self.data / "settings.json").items if i.plugin == "board")
        self.post(f"/playlist/{item_id}", {"duration_minutes": "30", "enabled": "1", "s_title": "<b>x</b>",
                                           "s_text": "y", "s_align": "left", "s_colour": "green", "s_until": ""})
        page = self.get("/playlist").get_data(as_text=True)
        self.assertIn("&lt;b&gt;x&lt;/b&gt;", page)
        self.assertNotIn("<b>x</b>", page)


class TextFieldPageTest(WebTestCase):
    def test_board_item_page_and_multiline_save(self):
        self.login()
        self.post("/playlist/aggiungi", {"plugin": "board"})
        item_id = next(i.id for i in load_config(self.data / "settings.json").items if i.plugin == "board")
        page = self.get(f"/playlist/{item_id}").get_data(as_text=True)
        self.assertIn("<textarea", page)
        self.assertRegex(page, r'name="s_until" type="date" value="">')
        response = self.post(f"/playlist/{item_id}", {"duration_minutes": "30", "enabled": "1", "s_title": "Spesa",
                                                      "s_text": "Latte\r\nUova", "s_align": "left",
                                                      "s_colour": "green", "s_until": "2030-05-01"})
        self.assertEqual(response.status_code, 303)
        item = next(i for i in load_config(self.data / "settings.json").items if i.id == item_id)
        self.assertEqual(item.settings["text"], "Latte\nUova")
        self.assertEqual(item.settings["until"], "2030-05-01")
        self.assertIn("Latte\nUova", self.get(f"/playlist/{item_id}").get_data(as_text=True))


class ShowNowTest(WebTestCase):
    """D53: «Mostrala adesso» dopo il caricamento e pulsante di «Ora» con il nome di ciò che fa."""

    def setUp(self):
        super().setUp()
        self.login()

    def request_file(self):
        return self.data / "refresh-request"

    def upload_one(self):
        return PhotoPagesTest.upload(self, jpeg_bytes(), json_answer=True).get_json()["added"][0]

    def test_upload_without_script_comes_back_with_the_new_photo(self):
        response = PhotoPagesTest.upload(self, jpeg_bytes())
        self.assertEqual(response.status_code, 303)
        self.assertRegex(response.headers["Location"], r"/foto\?nuova=[0-9]{20}-[0-9a-f]{8}$")

    def test_new_photo_notice_and_show_now(self):
        photo_id = self.upload_one()
        page = self.get(f"/foto?nuova={photo_id}").get_data(as_text=True)
        self.assertIn("Mostrala adesso", page)
        self.assertNotIn("Mostrala adesso", self.get("/foto?nuova=../../x").get_data(as_text=True))
        response = self.post(f"/foto/{photo_id}/mostra")
        self.assertEqual(response.status_code, 303)
        self.assertTrue(response.headers["Location"].endswith("/"))
        written = json.loads(self.request_file().read_text(encoding="ascii"))
        self.assertEqual((written["item"], written["show"]), ("foto", photo_id))
        # Con una richiesta in corso il pulsante è spento e non si scrive nulla di nuovo.
        self.assertIn("già richiesto", self.get(f"/foto?nuova={photo_id}").get_data(as_text=True))
        self.post(f"/foto/{photo_id}/mostra")
        self.assertEqual(json.loads(self.request_file().read_text(encoding="ascii"))["at"], written["at"])

    def test_show_now_waits_for_the_panel(self):
        photo_id = self.upload_one()
        save_state(self.data / "state.json", State(current_item="capodanno", shown_at=NOW - timedelta(seconds=60),
                                                   refreshed_at=NOW - timedelta(seconds=60)))
        page = self.get(f"/foto?nuova={photo_id}").get_data(as_text=True)
        self.assertRegex(page, r'<button class="primario" type="submit" disabled data-riattiva="2026-12-11T14:42:00')
        self.post(f"/foto/{photo_id}/mostra")
        self.assertFalse(self.request_file().exists())

    def test_without_an_active_photos_item(self):
        photo_id = self.upload_one()
        self.post("/playlist/foto", {"duration_minutes": "60", "s_order": "random"})  # «Attivo» tolto
        page = self.get(f"/foto?nuova={photo_id}").get_data(as_text=True)
        self.assertNotIn("Mostrala adesso", page)
        self.assertIn("Vai alla playlist", page)
        self.post(f"/foto/{photo_id}/mostra")
        self.assertFalse(self.request_file().exists())

    def test_unknown_photo_and_csrf(self):
        self.assertEqual(self.post("/foto/20261211000000000000-0000000a/mostra").status_code, 404)
        self.assertEqual(self.post("/foto/..%2F..%2Fx/mostra").status_code, 404)
        photo_id = self.upload_one()
        self.assertEqual(self.post(f"/foto/{photo_id}/mostra", csrf=False).status_code, 400)
        self.assertFalse(self.request_file().exists())

    def test_refresh_button_says_what_it_does(self):
        save_state(self.data / "state.json", State(current_item="foto", shown_at=NOW - timedelta(minutes=8),
                                                   refreshed_at=NOW - timedelta(minutes=8)))
        self.assertIn("Passa a: Conto alla rovescia", self.get("/").get_data(as_text=True))
        save_state(self.data / "state.json", State(current_item="foto", shown_at=NOW - timedelta(seconds=30),
                                                   refreshed_at=NOW - timedelta(seconds=30)))
        page = self.get("/").get_data(as_text=True)
        self.assertRegex(page, r'disabled data-riattiva="2026-12-11T14:42:30')
        self.assertIn("si può cambiare di nuovo dalle 14:42", page)


class RemoveItemTest(WebTestCase):
    """F3: togliere un elemento chiede conferma e dice cosa si perde."""

    def setUp(self):
        super().setUp()
        self.login()

    def test_item_page_links_to_a_confirmation(self):
        page = self.get("/playlist/capodanno").get_data(as_text=True)
        self.assertNotIn('action="/playlist/capodanno/elimina"', page)
        self.assertIn('href="/playlist/capodanno/elimina"', page)
        confirm = self.get("/playlist/capodanno/elimina").get_data(as_text=True)
        self.assertIn("Togliere «Conto alla rovescia", confirm)
        self.assertIn('action="/playlist/capodanno/elimina"', confirm)
        self.assertEqual(self.get("/playlist/non-esiste/elimina").status_code, 404)
        self.assertEqual(len(load_config(self.data / "settings.json").items), 2)

    def test_confirmation_lists_what_is_lost(self):
        self.post("/playlist/aggiungi", {"plugin": "recurrences"})
        item_id = next(i.id for i in load_config(self.data / "settings.json").items if i.plugin == "recurrences")
        from quadretto.core.config import update_config
        from dataclasses import replace

        def birthdays(config):
            items = tuple(replace(i, settings={**i.settings, "entries": [
                {"kind": "birthday", "name": "<b>Ada</b>", "day": 14, "month": "3", "year": ""}]})
                          if i.id == item_id else i for i in config.items)
            return replace(config, items=items)

        update_config(self.data / "settings.json", birthdays)
        page = self.get(f"/playlist/{item_id}/elimina").get_data(as_text=True)
        self.assertRegex(page, r": 1 voce</li>")
        self.assertNotIn("<b>Ada</b>", page)

    def test_photos_item_explains_that_photos_stay(self):
        self.assertIn("Le foto caricate restano", self.get("/playlist/foto/elimina").get_data(as_text=True))


class PanelSettingsPlaceTest(WebTestCase):
    """F7: le regolazioni del pannello stanno in Sistema."""

    def setUp(self):
        super().setUp()
        self.login()

    def test_panel_settings_moved_to_system(self):
        self.assertNotIn("Regolazioni del pannello", self.get("/playlist").get_data(as_text=True))
        self.assertIn("Regolazioni del pannello", self.get("/sistema").get_data(as_text=True))
        self.assertEqual(self.post("/playlist/pannello", {"saturation": "0,7"}).status_code, 404)
        response = self.post("/sistema/pannello", {"saturation": "9", "color": "1.5", "contrast": "1.4",
                                                   "brightness": "1.1", "sharpness": "1.2"})
        self.assertTrue(response.headers["Location"].endswith("/sistema"))
        self.assertEqual(load_config(self.data / "settings.json").display.saturation, 0.5)


class MagnetPageTest(WebTestCase):
    """F1: calamite con pittogramma, legenda per famiglie, miniatura sempre presente."""

    def setUp(self):
        super().setUp()
        self.login()

    def test_pictograms_and_empty_thumbnail_slot(self):
        page = self.get("/playlist").get_data(as_text=True)
        self.assertEqual(page.count('class="miniatura-elemento"'), 2)
        self.assertIn('<span class="senza-anteprima"><svg class="pitto"', page)
        self.assertRegex(page, r'<span class="mag m-blue"><svg class="pitto"')

    def test_legend_groups_by_family(self):
        from quadretto.web.templating import legend

        with self.app.test_request_context():
            self.assertEqual(legend(("weather", "sun_moon", "photos", "countdown", "recurrences")),
                             [("m-yellow", "Cielo"), ("m-blue", "Foto"), ("m-red", "Ricorrenze e conti")])


class HeadRequestTest(WebTestCase):
    """HEAD non è protetta dal CSRF: non deve mai modificare nulla né contare come tentativo di accesso."""

    def head(self, path, data=None):
        return self.client.open(path, method="HEAD", base_url=BASE, data=data or {})

    def test_head_never_saves(self):
        self.login()
        before = load_config(self.data / "settings.json")
        form = {"duration_minutes": "33", "s_title": "x", "s_date": "2027-01-01", "s_colour": "red"}
        self.assertEqual(self.head("/playlist/capodanno", form).status_code, 200)
        self.assertEqual(load_config(self.data / "settings.json"), before)
        self.post("/playlist/aggiungi", {"plugin": "recurrences"})
        item_id = load_config(self.data / "settings.json").items[-1].id
        before = load_config(self.data / "settings.json")
        self.assertEqual(self.head(f"/playlist/{item_id}/elenco/entries/zz", {"r_name": "x"}).status_code, 303)
        self.assertEqual(load_config(self.data / "settings.json"), before)

    def test_head_on_login_is_not_a_failed_attempt(self):
        for _ in range(10):
            self.assertEqual(self.head("/accesso", {"password": "sbagliata"}).status_code, 200)
        self.assertEqual(self.throttle.retry_after("127.0.0.1"), 0)
        self.assertEqual(self.head("/playlist").status_code, 302)
