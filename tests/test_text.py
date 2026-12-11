import unittest
from unittest import mock

from quadretto.core import text
from quadretto.core.errors import PluginError


class LoadFontTest(unittest.TestCase):
    def test_uses_the_bundled_font(self):
        self.assertEqual(text.load_font(40).getname()[0], "Nunito")

    def test_italian_letters_and_symbols_are_present(self):
        font = text.load_font(40)
        missing = bytes(font.getmask("\U000F0000"))
        for character in "àèéìòùÀÈÉÌÒÙ€°…":
            with self.subTest(character):
                self.assertNotEqual(bytes(font.getmask(character)), missing)

    def test_bold_is_wider_than_regular(self):
        sample = "Venerdì 11 dicembre"
        self.assertGreater(text.load_font(40, bold=True).getlength(sample), text.load_font(40).getlength(sample))

    def test_missing_file_becomes_a_plugin_error(self):
        with mock.patch.object(text, "FONT_FILE", text.FONT_FILE.with_name("assente.ttf")):
            with self.assertRaises(PluginError):
                text.load_font(40)


if __name__ == "__main__":
    unittest.main()
