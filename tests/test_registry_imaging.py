import unittest

from PIL import Image

from quadretto.core.config import default_config
from quadretto.core.errors import PluginError
from quadretto.core.imaging import PANEL_SIZE, PURE_PALETTE, panel_palette, prepare
from quadretto.core.registry import PluginRegistry

from .support import SOLID, TempDirTestCase, manifest


class RegistryTest(TempDirTestCase):
    def test_discovers_good_plugins_and_ignores_broken_ones(self):
        package = self.plugin_package({
            "solid": (manifest("solid"), SOLID),
            "wrong_id": (manifest("solid"), SOLID),
            "not_json": ("{", SOLID),
            "bad_field": (manifest("bad_field", settings=[{"type": "eval"}]), SOLID),
            "extra_key": (manifest("extra_key", command="rm"), SOLID),
        })
        with self.assertLogs("quadretto.core.registry", "ERROR") as logs:
            registry = PluginRegistry(package)
            self.assertEqual(list(registry.available()), ["solid"])
        self.assertEqual(len(logs.records), 4)

    def test_only_installed_names_can_be_loaded(self):
        registry = PluginRegistry(self.plugin_package({"solid": (manifest("solid"), SOLID)}))
        for name in ("os", "../solid", "solid.plugin", ""):
            with self.subTest(name=name), self.assertRaises(PluginError):
                registry.create(name)

    def test_factory_must_return_a_plugin(self):
        code = "def create_plugin():\n    return object()\n"
        registry = PluginRegistry(self.plugin_package({"fake": (manifest("fake"), code)}))
        with self.assertRaises(PluginError):
            registry.create("fake")

    def test_shipped_plugins_all_load(self):
        registry = PluginRegistry()
        self.assertIn("countdown", registry.available())
        for plugin_id in registry.available():
            registry.create(plugin_id)


class ImagingTest(unittest.TestCase):
    display = default_config().display

    def indices(self, image):
        return {index for _, index in image.getcolors(256)}

    def test_pure_colours_map_to_their_panel_code(self):
        for code, colour in enumerate(PURE_PALETTE):
            with self.subTest(colour=colour):
                result = prepare(Image.new("RGB", PANEL_SIZE, colour), self.display, photographic=False)
                self.assertEqual((result.mode, self.indices(result)), ("P", {code}))

    def test_photos_use_only_panel_codes(self):
        noise = Image.merge("RGB", [Image.effect_noise(PANEL_SIZE, 90) for _ in range(3)])
        self.assertLessEqual(self.indices(prepare(noise, self.display, photographic=True)), set(range(7)))

    def test_wrong_size_is_refused(self):
        with self.assertRaises(ValueError):
            prepare(Image.new("RGB", (10, 10)), self.display, photographic=False)

    def test_palette_blend_extremes(self):
        self.assertEqual(panel_palette(0.0), PURE_PALETTE)
        self.assertEqual(panel_palette(1.0)[1], (217, 242, 255))


if __name__ == "__main__":
    unittest.main()
