"""Test conversions between the binary and source forms end to end."""

import unittest

import support

import gtatext


def special_text() -> gtatext.GTAText:
    """Return a collection whose values stress the source syntax."""
    return gtatext.GTAText(
        {
            "MAIN": gtatext.GTATextTable(
                {
                    "BRACKET": "a [b] c",
                    "BRACE": "a {b} c",
                    "SLASH": "a\\b \\\\ c",
                    "TOKENS": "~k~ ~1~ ~HUD_B~ x",
                    "SPACES": "one two three",
                    "LAST_1": "end",
                }
            ),
            "ONE": gtatext.GTATextTable({"X": "~r~Red"}),
            "TWO_": gtatext.GTATextTable({"A-1": "a", "A_1": "b", "A@1": "c"}),
        }
    )


FIXTURES = (
    ("full", support.make_text),
    ("main only", support.make_main_only),
    ("special", special_text),
)


class BinaryRoundTripTest(unittest.TestCase):
    def test_collection_survives_binary_form(self):
        for name, factory in FIXTURES:
            with self.subTest(fixture=name):
                original = factory()

                restored = support.read_binary(support.write_binary(original))

                self.assertEqual(
                    support.as_dicts(restored), support.as_dicts(original)
                )

    def test_binary_is_stable_after_a_second_pass(self):
        for name, factory in FIXTURES:
            with self.subTest(fixture=name):
                first = support.write_binary(factory())

                second = support.write_binary(support.read_binary(first))

                self.assertEqual(second, first)

    def test_layout_follows_the_number_of_tables(self):
        self.assertTrue(
            support.write_binary(support.make_main_only()).startswith(b"TKEY")
        )
        self.assertTrue(
            support.write_binary(support.make_text()).startswith(b"TABL")
        )

    def test_unindexed_binary_stays_unindexed(self):
        data = support.write_binary(support.make_main_only())

        restored = support.read_binary(data)

        self.assertEqual(list(restored), ["MAIN"])
        self.assertTrue(support.write_binary(restored).startswith(b"TKEY"))


class SourceRoundTripTest(unittest.TestCase):
    def test_collection_survives_source_form(self):
        for name, factory in FIXTURES:
            with self.subTest(fixture=name):
                original = factory()

                restored = support.read_source(support.write_source(original))

                self.assertEqual(
                    support.as_dicts(restored), support.as_dicts(original)
                )

    def test_source_is_stable_after_a_second_pass(self):
        for name, factory in FIXTURES:
            with self.subTest(fixture=name):
                first = support.write_source(factory())

                second = support.write_source(support.read_source(first))

                self.assertEqual(second, first)

    def test_table_order_survives(self):
        restored = support.read_source(support.write_source(special_text()))

        self.assertEqual(list(restored), ["MAIN", "ONE", "TWO_"])

    def test_entry_order_survives(self):
        original = special_text()

        restored = support.read_source(support.write_source(original))

        for name, table in original.items():
            with self.subTest(table=name):
                self.assertEqual(list(restored[name]), list(table))


class CrossFormatTest(unittest.TestCase):
    def test_binary_to_source_to_binary_is_byte_identical(self):
        for name, factory in FIXTURES:
            with self.subTest(fixture=name):
                original = support.write_binary(factory())

                text = support.write_source(support.read_binary(original))
                rebuilt = support.write_binary(support.read_source(text))

                self.assertEqual(rebuilt, original)

    def test_source_to_binary_to_source_is_identical(self):
        for name, factory in FIXTURES:
            with self.subTest(fixture=name):
                original = support.write_source(factory())

                data = support.write_binary(support.read_source(original))
                rebuilt = support.write_source(support.read_binary(data))

                self.assertEqual(rebuilt, original)

    def test_hand_written_source_is_normalized_by_the_round_trip(self):
        text = (
            "{comment}\n[ab]   \nhello\n  world  {x}\n\n[cd]\nlast\n\n"
            "[DUMMY]\nx\n"
        )

        data = support.write_binary(support.read_source(text))

        self.assertEqual(
            support.as_dicts(support.read_binary(data)),
            {"MAIN": {"AB": "hello world", "CD": "last"}},
        )


class CharmapRoundTripTest(unittest.TestCase):
    def test_custom_charmap_survives_both_forms(self):
        charmap = gtatext.GlyphCharmap({1: "a", 2: "b", 3: " "})
        original = gtatext.GTAText(
            {"MAIN": gtatext.GTATextTable({"K": "ab ba", "L": "a"})}
        )

        data = support.write_binary(original, charmap)
        restored = support.read_binary(data, charmap)

        self.assertEqual(support.as_dicts(restored), support.as_dicts(original))
        self.assertEqual(support.write_binary(restored, charmap), data)

    def test_unmapped_text_fails_without_producing_output(self):
        charmap = gtatext.GlyphCharmap({1: "a"})
        original = gtatext.GTAText(
            {"MAIN": gtatext.GTATextTable({"K": "abc", "L": "a"})}
        )

        with self.assertRaises(gtatext.GTATextWriteError):
            support.write_binary(original, charmap)


if __name__ == "__main__":
    unittest.main()
