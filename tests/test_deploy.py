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


if __name__ == "__main__":
    unittest.main()
