"""I file di installazione devono essere coerenti con il programma."""

import json
import re
import unittest
from pathlib import Path

from quadretto.core.config import parse_config
from quadretto.core.registry import PluginRegistry
from quadretto.core.schema import validate_settings

DEPLOY = Path(__file__).resolve().parent.parent / "deploy"


class DeployFilesTest(unittest.TestCase):
    def test_initial_settings_are_valid_for_the_installed_plugins(self):
        config = parse_config(json.loads((DEPLOY / "files" / "settings.json").read_text(encoding="utf-8")))
        registry = PluginRegistry()
        self.assertTrue(config.items)
        for item in config.items:
            validate_settings(registry.info(item.plugin).fields, item.settings)

    def test_every_file_used_by_the_installer_exists(self):
        script = (DEPLOY / "install.sh").read_text(encoding="utf-8")
        names = re.findall(r"\$files/([a-z0-9._-]+)", script)
        self.assertTrue(names)
        for name in names:
            with self.subTest(name):
                self.assertTrue((DEPLOY / "files" / name).is_file())

    def test_files_copied_to_linux_have_unix_line_endings(self):
        for path in [DEPLOY / "install.sh", DEPLOY / "create_user.sh", *(DEPLOY / "files").iterdir()]:
            with self.subTest(path.name):
                self.assertNotIn(b"\r", path.read_bytes())


class WebDeployTest(unittest.TestCase):
    def read(self, name: str) -> str:
        return (DEPLOY / "files" / name).read_text(encoding="utf-8")

    def test_nginx_proxies_to_the_address_the_service_listens_on(self):
        from quadretto.web.__main__ import DEFAULT_LISTEN

        self.assertIn(f"proxy_pass http://{DEFAULT_LISTEN};", self.read("nginx-quadretto.conf"))

    def test_nginx_body_limit_is_not_below_the_application_limit(self):
        from quadretto.web.app import MAX_REQUEST_BYTES

        megabytes = int(re.search(r"client_max_body_size (\d+)m;", self.read("nginx-quadretto.conf")).group(1))
        self.assertGreaterEqual(megabytes * 1024 * 1024, MAX_REQUEST_BYTES)

    def test_nginx_overwrites_the_forwarded_address(self):
        conf = self.read("nginx-quadretto.conf")
        self.assertIn("proxy_set_header X-Forwarded-For $remote_addr;", conf)
        self.assertNotIn("$proxy_add_x_forwarded_for", conf)

    def test_no_hsts_with_a_self_signed_certificate(self):
        self.assertNotIn("add_header Strict-Transport-Security", self.read("nginx-quadretto.conf"))

    def test_path_unit_watches_the_request_file_of_the_renderer(self):
        from quadretto.core.paths import DEFAULT_DATA_DIR, REFRESH_REQUEST_FILE

        unit = self.read("quadretto-render.path")
        self.assertIn(f"PathExists={DEFAULT_DATA_DIR}/{REFRESH_REQUEST_FILE}", unit)
        self.assertIn("Unit=quadretto-render.service", unit)

    def test_web_service_is_unprivileged_and_without_devices(self):
        unit = self.read("quadretto-web.service")
        for line in ("User=quadretto-web", "SupplementaryGroups=quadretto", "PrivateDevices=yes",
                     "NoNewPrivileges=yes", "CapabilityBoundingSet=", "IPAddressAllow=localhost"):
            with self.subTest(line):
                self.assertIn(f"\n{line}\n", unit)
        self.assertNotIn("spi", unit)

    def test_firewall_opens_the_web_only_to_the_home_network(self):
        rules = [line.strip() for line in self.read("nftables.conf").splitlines() if "{ 80, 443 }" in line]
        self.assertEqual(rules, ["ip saddr 192.168.1.0/24 tcp dport { 80, 443 } accept",
                                 "ip6 saddr fe80::/10 tcp dport { 80, 443 } accept"])


if __name__ == "__main__":
    unittest.main()
