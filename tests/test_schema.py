import unittest

from quadretto.core.errors import SettingsError
from quadretto.core.schema import Field, parse_field, validate_settings

TITLE = Field("title", "string", "Titolo", "x", max_length=5)
COUNT = Field("count", "int", "Numero", 1, minimum=0, maximum=10)
RATIO = Field("ratio", "float", "Rapporto", 1.0, minimum=0, maximum=2)
FLAG = Field("flag", "bool", "Attivo", False)
KIND = Field("kind", "choice", "Tipo", "a", choices=("a", "b"))
DAY = Field("day", "date", "Data", "2027-01-01")
HOUR = Field("hour", "time", "Ora", "07:00")


class FieldValidationTest(unittest.TestCase):
    def assert_rejected(self, field, *values):
        for value in values:
            with self.subTest(field=field.key, value=value), self.assertRaises(SettingsError):
                field.validate(value)

    def test_valid_values_pass(self):
        self.assertEqual(TITLE.validate("perché"[:5]), "perch")
        self.assertEqual(COUNT.validate(10), 10)
        self.assertEqual(RATIO.validate(2), 2.0)
        self.assertEqual(DAY.validate("2028-02-29"), "2028-02-29")
        self.assertEqual(HOUR.validate("23:59"), "23:59")

    def test_strings_reject_wrong_type_length_and_control_characters(self):
        self.assert_rejected(TITLE, 5, None, "troppo lungo", "a\nb", "a\x00", "a‮")

    def test_numbers_reject_booleans_strings_ranges_and_non_finite(self):
        self.assert_rejected(COUNT, True, "3", 3.0, -1, 11, 10**400)
        self.assert_rejected(RATIO, False, "1", float("nan"), float("inf"), 2.1, 10**400)

    def test_other_types_are_strict(self):
        self.assert_rejected(FLAG, 0, 1, "true")
        self.assert_rejected(KIND, "c", ["a"], None)
        self.assert_rejected(DAY, "2027-02-30", "1/1/2027", "2027-1-1", "20270101", "2027-01-01T00:00")
        self.assert_rejected(HOUR, "24:00", "7:00", "07:60", "07:00:00")


class SettingsTest(unittest.TestCase):
    def test_missing_values_take_the_default(self):
        self.assertEqual(validate_settings((COUNT, FLAG), {"count": 3}), {"count": 3, "flag": False})

    def test_unknown_keys_and_non_objects_are_rejected(self):
        with self.assertRaises(SettingsError):
            validate_settings((COUNT,), {"other": 1})
        with self.assertRaises(SettingsError):
            validate_settings((COUNT,), [("count", 1)])


class ManifestFieldTest(unittest.TestCase):
    def test_well_formed_field(self):
        field = parse_field({"key": "n", "type": "int", "label": "N", "default": 2, "minimum": 1, "maximum": 3})
        self.assertEqual(field.validate(3), 3)

    def test_malformed_fields_are_rejected(self):
        base = {"key": "n", "type": "int", "label": "N", "default": 2, "minimum": 1, "maximum": 3}
        broken = [
            "testo",
            {**base, "type": "eval"},
            {**base, "type": ["int"]},
            {**base, "extra": 1},
            {**base, "key": "Non Valida"},
            {**base, "label": ""},
            {**base, "minimum": 5},
            {**base, "default": 9},
            {k: v for k, v in base.items() if k != "maximum"},
            {"key": "s", "type": "string", "label": "S", "default": "", "max_length": 10_000},
            {"key": "c", "type": "choice", "label": "C", "default": "a", "choices": ["a", "a"]},
        ]
        for raw in broken:
            with self.subTest(raw=raw), self.assertRaises(SettingsError):
                parse_field(raw)


class ChoiceLabelsTest(unittest.TestCase):
    BASE = {"key": "c", "type": "choice", "label": "C", "default": "a", "choices": ["a", "b"]}

    def test_labels_are_optional_and_looked_up_by_value(self):
        plain = parse_field(self.BASE)
        self.assertEqual(plain.label_for("a"), "a")
        labelled = parse_field({**self.BASE, "choice_labels": ["Uno", "Due"]})
        self.assertEqual((labelled.label_for("a"), labelled.label_for("b")), ("Uno", "Due"))
        self.assertEqual(labelled.label_for("zzz"), "zzz")
        self.assertEqual(labelled.validate("b"), "b")

    def test_malformed_labels_are_rejected(self):
        for labels in (["Uno"], ["Uno", "Due", "Tre"], ["Uno", 2], ["Uno", ""], "Uno,Due", ["Uno", "D\nue"],
                       ["Uno", "x" * 101]):
            with self.subTest(labels=labels), self.assertRaises(SettingsError):
                parse_field({**self.BASE, "choice_labels": labels})

    def test_labels_only_for_choices(self):
        with self.assertRaises(SettingsError):
            parse_field({"key": "n", "type": "bool", "label": "N", "default": True, "choice_labels": ["x"]})

    def test_installed_manifests_label_every_choice(self):
        from quadretto.core.registry import PluginRegistry

        for info in PluginRegistry().available().values():
            for field in info.fields:
                if field.type == "choice":
                    with self.subTest(plugin=info.id, field=field.key):
                        self.assertEqual(len(field.choice_labels), len(field.choices))


if __name__ == "__main__":
    unittest.main()
