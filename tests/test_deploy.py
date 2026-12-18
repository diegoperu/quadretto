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
        self.assertEqual(rules, ["ip saddr @LAN@ tcp dport { 80, 443 } accept",
                                 "ip6 saddr fe80::/10 tcp dport { 80, 443 } accept"])
        # La rete di casa non è scritta nel file: la ricava install.sh, solo tra le reti private.
        self.assertNotRegex(self.read("nftables.conf"), r"\d+\.\d+\.\d+\.\d+/")
        script = (DEPLOY / "install.sh").read_text(encoding="utf-8")
        self.assertIn('sed "s|@LAN@|$networks|g"', script)
        self.assertIn(r"^(10\.|192\.168\.|172\.(1[6-9]|2[0-9]|3[01])\.)", script)

    def test_ssh_is_key_only_without_root_or_tunnels(self):
        config = self.read("sshd-quadretto.conf").splitlines()
        for line in ("PasswordAuthentication no", "PermitRootLogin no", "AllowTcpForwarding no", "MaxAuthTries 3"):
            with self.subTest(line):
                self.assertIn(line, config)

    def test_nginx_and_certificate_units_are_sandboxed(self):
        for name, caps in (("nginx-hardening.conf", "CapabilityBoundingSet=CAP_NET_BIND_SERVICE"),
                           ("quadretto-cert.service", "CapabilityBoundingSet=\n")):
            unit = self.read(name)
            for line in ("ProtectSystem=strict", "NoNewPrivileges=yes", "PrivateDevices=yes",
                         "SystemCallFilter=@system-service", "MemoryDenyWriteExecute=yes", caps):
                with self.subTest(name=name, line=line):
                    self.assertIn(line if line.endswith("\n") else f"\n{line}", unit)
        self.assertIn("IPAddressDeny=any", self.read("quadretto-cert.service"))
        script = (DEPLOY / "install.sh").read_text(encoding="utf-8")
        self.assertIn('install -m 0644 "$files/nginx-hardening.conf" "$hardening"', script)


if __name__ == "__main__":
    unittest.main()


class RendererNetworkTest(unittest.TestCase):
    def setUp(self):
        self.unit = (DEPLOY / "files" / "quadretto-render.service").read_text(encoding="utf-8")

    def test_renderer_reaches_internet_but_not_the_home_network(self):
        self.assertNotIn("PrivateNetwork=yes", self.unit)
        denied = " ".join(re.findall(r"^IPAddressDeny=(.*)$", self.unit, re.MULTILINE)).split()
        for block in ("localhost", "link-local", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7"):
            with self.subTest(block):
                self.assertIn(block, denied)
        self.assertNotRegex(self.unit, r"(?m)^IPAddressAllow=")
        self.assertIn("SocketBindDeny=any", self.unit)

    def test_installer_allows_only_the_dns_servers_in_use(self):
        script = (DEPLOY / "install.sh").read_text(encoding="utf-8")
        self.assertIn('for unit in quadretto-render quadretto-preview; do', script)
        self.assertIn('"/etc/systemd/system/$unit.service.d/dns.conf"', script)
        self.assertIn("IPAddressAllow=", script)
        self.assertLess(script.index("    renderer_dns\n"), script.index("systemctl daemon-reload"))


class PreviewDeployTest(unittest.TestCase):
    def read(self, name: str) -> str:
        return (DEPLOY / "files" / name).read_text(encoding="utf-8")

    def test_preview_service_has_no_devices_and_the_same_network_rules(self):
        unit = self.read("quadretto-preview.service")
        render = self.read("quadretto-render.service")
        self.assertIn(" previews\n", unit)
        self.assertNotIn("SupplementaryGroups", unit)
        self.assertNotIn("DeviceAllow", unit)
        self.assertIn("PrivateDevices=yes", unit)
        rules = lambda text: re.findall(r"(?m)^(IPAddressDeny=.*|RestrictAddressFamilies=.*|SocketBindDeny=.*)$", text)
        self.assertEqual(rules(unit), rules(render))

    def test_path_unit_watches_the_folder_the_web_writes(self):
        from quadretto.core.preview import REQUESTS_DIR

        unit = self.read("quadretto-preview.path")
        self.assertIn(f"DirectoryNotEmpty=/var/lib/quadretto/{REQUESTS_DIR}", unit)
        self.assertIn("Unit=quadretto-preview.service", unit)
        self.assertIn("quadretto-preview.path", (DEPLOY / "install.sh").read_text(encoding="utf-8"))
