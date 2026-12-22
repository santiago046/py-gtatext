import io
from typing import Any, cast
import unittest

import gtatext

BREAK_FLAG = 0x8000


class ConstructionTest(unittest.TestCase):
    def test_accepts_the_whole_code_range(self):
        charmap = gtatext.GlyphCharmap({0x0001: "A", 0xFFFF: "B"})

        self.assertEqual(charmap[0x0001], "A")
        self.assertEqual(charmap[0xFFFF], "B")

    def test_rejects_codes_outside_the_range(self):
        for code in (0, 0x10000, -1):
            with (
                self.subTest(code=code),
                self.assertRaisesRegex(
                    gtatext.GTATextError, "outside the range"
                ),
            ):
                gtatext.GlyphCharmap({code: "A"})

    def test_rejects_codes_that_are_not_integers(self):
        codes: list[Any] = ["1", 1.0, True, None]
        for code in codes:
            with (
                self.subTest(code=code),
                self.assertRaisesRegex(TypeError, "must be an int"),
            ):
                gtatext.GlyphCharmap({code: "A"})

    def test_rejects_values_that_are_not_single_characters(self):
        cases: list[tuple[Any, type[Exception]]] = [
            ("", gtatext.GTATextError),
            ("AB", gtatext.GTATextError),
            (5, TypeError),
            (None, TypeError),
            (b"A", TypeError),
        ]
        for char, error_type in cases:
            with self.subTest(char=char), self.assertRaises(error_type):
                gtatext.GlyphCharmap({1: char})

    def test_rejects_one_character_mapped_to_two_codes(self):
        with self.assertRaisesRegex(gtatext.GTATextError, "mapped by both"):
            gtatext.GlyphCharmap({1: "A", 2: "A"})

    def test_may_be_built_from_another_charmap(self):
        original = gtatext.GlyphCharmap({1: "A"})

        self.assertEqual(gtatext.GlyphCharmap(original), original)


class LookupTest(unittest.TestCase):
    def setUp(self):
        self.charmap = gtatext.GlyphCharmap({0x41: "A", 0x42: "B"})

    def test_looks_up_by_code_and_by_character(self):
        self.assertEqual(self.charmap[0x41], "A")
        self.assertEqual(self.charmap["A"], 0x41)
        self.assertEqual(self.charmap.code_to_char[0x42], "B")
        self.assertEqual(self.charmap.char_to_code["B"], 0x42)

    def test_unmapped_keys_raise_key_error(self):
        for key in (0x43, "C", "AB"):
            with self.subTest(key=key), self.assertRaises(KeyError):
                self.charmap[key]

    def test_keys_of_other_types_raise_type_error(self):
        keys: list[Any] = [True, 1.5, None, b"A"]
        for key in keys:
            with (
                self.subTest(key=key),
                self.assertRaisesRegex(TypeError, "must be int or str"),
            ):
                self.charmap[key]

    def test_membership_accepts_codes_and_characters_only(self):
        self.assertIn(0x41, self.charmap)
        self.assertIn("A", self.charmap)
        for key in (0x43, "C", True, 1.5, None, b"A"):
            with self.subTest(key=key):
                self.assertNotIn(key, self.charmap)

    def test_iteration_and_length_cover_the_codes(self):
        self.assertEqual(list(self.charmap), [0x41, 0x42])
        self.assertEqual(len(self.charmap), 2)
        self.assertEqual(list(self.charmap.items()), [(0x41, "A"), (0x42, "B")])

    def test_equality_with_charmaps_and_code_dictionaries(self):
        self.assertEqual(
            self.charmap, gtatext.GlyphCharmap({0x41: "A", 0x42: "B"})
        )
        self.assertEqual(self.charmap, {0x41: "A", 0x42: "B"})
        self.assertNotEqual(self.charmap, {0x41: "A"})
        self.assertNotEqual(self.charmap, {"A": 0x41, "B": 0x42})
        self.assertNotEqual(self.charmap, 5)

    def test_views_are_read_only(self):
        with self.assertRaises(TypeError):
            self.charmap.char_to_code["C"] = 3  # ty: ignore[invalid-assignment]
        with self.assertRaises(TypeError):
            self.charmap.code_to_char[3] = "C"  # ty: ignore[invalid-assignment]

    def test_changing_the_source_mapping_does_not_change_the_charmap(self):
        source = {1: "A"}
        charmap = gtatext.GlyphCharmap(source)

        source[2] = "B"

        self.assertEqual(len(charmap), 1)

    def test_charmap_cannot_be_modified(self):
        with self.assertRaises(TypeError):
            self.charmap[0x43] = "C"  # ty: ignore[invalid-assignment]

    def test_repr_lists_the_pairs(self):
        self.assertEqual(
            repr(self.charmap), "GlyphCharmap({0x41: 'A', 0x42: 'B'})"
        )


class AsciiCharmapTest(unittest.TestCase):
    def test_covers_the_printable_range(self):
        charmap = gtatext.ASCII_GLYPH_CHARMAP

        self.assertEqual(set(charmap), set(range(0x20, 0x80)))
        for code in charmap:
            self.assertEqual(charmap[code], chr(code))


def parse(text: str) -> gtatext.GlyphCharmap:
    return gtatext.GlyphCharmap.from_file(io.StringIO(text), file_name="test")


class FromFileTest(unittest.TestCase):
    def test_hex_codes_may_have_a_prefix_in_either_case(self):
        charmap = parse(
            '[charmap]\n"0x41" = "A"\n"0X42" = "B"\n"43" = "C"\n"0044" = "D"\n'
        )

        self.assertEqual(
            dict(charmap.code_to_char),
            {0x41: "A", 0x42: "B", 0x43: "C", 0x44: "D"},
        )

    def test_charmap_without_nobreak_adds_no_flags(self):
        charmap = parse('[charmap]\n"0x41" = "A"\n"0042" = "B"\n')

        self.assertEqual(dict(charmap.code_to_char), {0x41: "A", 0x42: "B"})

    def test_nobreak_characters_stay_plain_and_others_get_the_flag(self):
        charmap = parse(
            '[charmap]\n"0x41" = "A"\n"0x93" = "\u3042"\n[nobreak]\n'
            'chars = ["A"]\n'
        )

        self.assertEqual(charmap.char_to_code["A"], 0x41)
        self.assertEqual(charmap.char_to_code["\u3042"], 0x93 | BREAK_FLAG)

    def test_empty_nobreak_flags_every_character(self):
        charmap = parse('[charmap]\n"0x41" = "A"\n[nobreak]\nchars = []\n')

        self.assertEqual(charmap.char_to_code["A"], 0x41 | BREAK_FLAG)

    def test_the_highest_unflagged_code_is_accepted(self):
        charmap = parse('[charmap]\n"0x7FFF" = "A"\n[nobreak]\nchars = []\n')

        self.assertEqual(charmap.char_to_code["A"], 0xFFFF)

    def test_rejects_invalid_documents(self):
        for text, message in (
            ("[nobreak]\nchars = []\n", "missing or empty \\[charmap\\]"),
            ("[charmap]\n", "missing or empty \\[charmap\\]"),
            ("charmap = 1\n", "missing or empty \\[charmap\\]"),
            ('[charmap]\n"0x41" = "A"\n[nobrake]\nchars = []\n', "unknown"),
            ('top = 1\n[charmap]\n"0x41" = "A"\n', "unknown top-level"),
            ('[charmap]\n"zz" = "A"\n', "hexadecimal glyph code"),
            ('[charmap]\n"0x" = "A"\n', "hexadecimal glyph code"),
            ('[charmap]\n"-1" = "A"\n', "hexadecimal glyph code"),
            ('[charmap]\n"0x41" = "AB"\n', "single character"),
            ('[charmap]\n"0x41" = ""\n', "single character"),
            ('[charmap]\n"0x41" = 5\n', "single character"),
            ('[charmap]\n"0x0" = "A"\n', "outside the range"),
            ('[charmap]\n"0x10000" = "A"\n', "outside the range"),
            ('[charmap]\n"0x41" = "A"\n"0x0041" = "B"\n', "more than once"),
            ('[charmap]\n"0x41" = "A"\n"0x42" = "A"\n', "mapped by both"),
            (
                '[charmap]\n"0x41" = "A"\n[nobreak]\nchars = ["Z"]\n',
                "missing from",
            ),
            (
                '[charmap]\n"0x41" = "A"\n[nobreak]\nchars = ["A", "A"]\n',
                "repeats characters",
            ),
            (
                '[charmap]\n"0x41" = "A"\n[nobreak]\nchars = "A"\n',
                "list of single characters",
            ),
            (
                '[charmap]\n"0x41" = "A"\n[nobreak]\nchars = ["AB"]\n',
                "list of single characters",
            ),
            (
                '[charmap]\n"0x41" = "A"\n[nobreak]\nchars = []\nother = 1\n',
                "must contain only",
            ),
            ('[charmap]\n"0x41" = "A"\n[nobreak]\n', "must contain only"),
            (
                '[charmap]\n"0x8041" = "A"\n[nobreak]\nchars = []\n',
                "collides with the break flag",
            ),
            (
                '[charmap]\n"0x8000" = "A"\n[nobreak]\nchars = ["A"]\n',
                "collides with the break flag",
            ),
            ("[charmap\n", "line 1"),
        ):
            with (
                self.subTest(text=text),
                self.assertRaisesRegex(
                    gtatext.GTATextError, f"^test: .*{message}"
                ),
            ):
                parse(text)

    def test_codes_with_the_top_bit_are_allowed_without_nobreak(self):
        charmap = parse('[charmap]\n"0x8041" = "A"\n')

        self.assertEqual(charmap.char_to_code["A"], 0x8041)

    def test_rejects_a_binary_stream(self):
        with self.assertRaises(TypeError):
            gtatext.GlyphCharmap.from_file(cast(Any, io.BytesIO(b"[charmap]")))

    def test_error_prefix_defaults_to_the_stream_name(self):
        stream = io.StringIO("[charmap\n")
        stream.name = "map.toml"

        with self.assertRaisesRegex(gtatext.GTATextError, "^map.toml: "):
            gtatext.GlyphCharmap.from_file(stream)

    def test_error_prefix_falls_back_to_a_placeholder(self):
        with self.assertRaisesRegex(gtatext.GTATextError, "^<file>: "):
            gtatext.GlyphCharmap.from_file(io.StringIO("[charmap\n"))


if __name__ == "__main__":
    unittest.main()
