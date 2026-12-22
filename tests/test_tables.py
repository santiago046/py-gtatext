import io
from typing import Any
import unittest

import support

import gtatext
from gtatext import _chunks
from gtatext import tables


def make_table() -> gtatext.GTATextTable:
    return gtatext.GTATextTable({"ab": "one", "cd": "two"})


class KeyNormalizationTest(unittest.TestCase):
    def test_keys_are_normalized_by_every_access_path(self):
        table = make_table()

        self.assertEqual(list(table), ["AB", "CD"])
        self.assertEqual(table["ab"], "one")
        self.assertEqual(table["Ab"], "one")
        self.assertIn("aB", table)
        self.assertEqual(table.get("cD"), "two")

        table["Ab"] = "changed"
        self.assertEqual(dict(table), {"AB": "changed", "CD": "two"})

        del table["cd"]
        self.assertEqual(list(table), ["AB"])

    def test_rejects_invalid_keys_when_storing(self):
        table = gtatext.GTATextTable()

        cases: list[tuple[Any, type[Exception]]] = [
            ("bad key", ValueError),
            ("ABCDEFGH", ValueError),
            ("", ValueError),
            ("\u00e9", ValueError),
            (5, TypeError),
            (None, TypeError),
            (b"A", TypeError),
        ]
        for key, error_type in cases:
            with self.subTest(key=key), self.assertRaises(error_type):
                table[key] = "x"
        self.assertEqual(len(table), 0)

    def test_invalid_keys_are_rejected_when_reading_or_deleting(self):
        table = make_table()

        with self.assertRaises(ValueError):
            table["bad key"]
        with self.assertRaises(TypeError):
            table[5]  # ty: ignore[invalid-argument-type]
        with self.assertRaises(ValueError):
            del table["bad key"]
        with self.assertRaises(KeyError):
            table["ZZ"]
        with self.assertRaises(KeyError):
            del table["ZZ"]

    def test_invalid_keys_are_never_contained_and_never_found(self):
        table = make_table()

        keys: list[Any] = ["bad key", "", "ABCDEFGH", 5, None, b"AB"]
        for key in keys:
            with self.subTest(key=key):
                self.assertNotIn(key, table)
                self.assertIsNone(table.get(key))
                self.assertEqual(table.get(key, "fallback"), "fallback")


class PopTest(unittest.TestCase):
    def test_removes_and_returns_the_entry(self):
        table = make_table()

        self.assertEqual(table.pop("ab"), "one")
        self.assertEqual(list(table), ["CD"])

    def test_missing_key_without_default_raises_key_error(self):
        table = make_table()

        keys: list[Any] = ["ZZ", "bad key", 123, None]
        for key in keys:
            with self.subTest(key=key), self.assertRaises(KeyError):
                table.pop(key)

    def test_default_is_returned_for_missing_and_invalid_keys(self):
        table = make_table()

        keys: list[Any] = ["ZZ", "bad key", 123, None]
        for key in keys:
            with self.subTest(key=key):
                self.assertEqual(table.pop(key, "d"), "d")
                self.assertIsNone(table.pop(key, None))
        self.assertEqual(len(table), 2)

    def test_rejects_more_than_one_default(self):
        table = make_table()

        keys: list[Any] = ["AB", "ZZ", 123]
        for key in keys:
            with (
                self.subTest(key=key),
                self.assertRaisesRegex(TypeError, "at most 2 arguments, got 3"),
            ):
                table.pop(key, "a", "b")
        self.assertEqual(len(table), 2)


class SetDefaultTest(unittest.TestCase):
    def test_stores_the_normalized_default_when_absent(self):
        table = gtatext.GTATextTable()

        self.assertEqual(table.setdefault("a", "  x   y "), "x y")
        self.assertEqual(dict(table), {"A": "x y"})

    def test_empty_string_is_the_default_default(self):
        table = gtatext.GTATextTable()

        self.assertEqual(table.setdefault("a"), "")
        self.assertEqual(dict(table), {"A": ""})

    def test_existing_entries_are_kept(self):
        table = make_table()

        self.assertEqual(table.setdefault("AB", "other"), "one")
        self.assertEqual(table["AB"], "one")

    def test_invalid_arguments_are_rejected_even_if_the_key_exists(self):
        table = make_table()

        cases: list[tuple[Any, Any, type[Exception]]] = [
            ("bad key", "x", ValueError),
            (5, "x", TypeError),
            ("AB", None, TypeError),
            ("AB", 5, TypeError),
            ("AB", "a\0b", ValueError),
            ("AB", "~open", ValueError),
        ]
        for key, default, error_type in cases:
            with (
                self.subTest(key=key, default=default),
                self.assertRaises(error_type),
            ):
                table.setdefault(key, default)
        self.assertEqual(dict(table), {"AB": "one", "CD": "two"})


class UpdateTest(unittest.TestCase):
    def test_update_and_inplace_or_validate_every_entry(self):
        for apply in (
            lambda table, entries: table.update(entries),
            lambda table, entries: table.__ior__(entries),
        ):
            table = gtatext.GTATextTable({"A": "x"})
            with self.assertRaises(ValueError):
                apply(table, {"b": "y", "bad key": "z"})
            apply(table, {"c": "  y  z "})

            self.assertEqual(table["C"], "y z")

    def test_inplace_or_returns_the_same_table(self):
        table = gtatext.GTATextTable()
        original = table

        table |= {"a": "x"}

        self.assertIs(table, original)


class ViewTest(unittest.TestCase):
    def test_views_read_stored_items(self):
        table = make_table()

        self.assertEqual(list(table.keys()), ["AB", "CD"])
        self.assertEqual(list(table.values()), ["one", "two"])
        self.assertEqual(list(table.items()), [("AB", "one"), ("CD", "two")])
        self.assertIn(("AB", "one"), table.items())
        self.assertIn("AB", table.keys())
        self.assertIn("two", table.values())

    def test_views_follow_later_changes(self):
        table = make_table()
        keys = table.keys()

        table["ef"] = "three"

        self.assertIn("EF", keys)

    def test_insertion_order_is_preserved(self):
        table = gtatext.GTATextTable()
        for key in ("zz", "aa", "mm"):
            table[key] = "x"

        self.assertEqual(list(table), ["ZZ", "AA", "MM"])


class ValueNormalizationTest(unittest.TestCase):
    def test_whitespace_runs_collapse_and_ends_are_stripped(self):
        table = gtatext.GTATextTable()
        table["A"] = "  one   two \n three\t\r\v\f four "

        self.assertEqual(table["A"], "one two three four")

    def test_empty_and_blank_values_become_the_empty_string(self):
        table = gtatext.GTATextTable()
        for value in ("", " ", "\n\t "):
            with self.subTest(value=value):
                table["A"] = value
                self.assertEqual(table["A"], "")

    def test_non_ascii_whitespace_is_kept(self):
        table = gtatext.GTATextTable()
        table["A"] = "a\u00a0\u00a0b"

        self.assertEqual(table["A"], "a\u00a0\u00a0b")

    def test_rejects_values_that_are_not_strings(self):
        table = gtatext.GTATextTable()

        values: list[Any] = [5, None, b"x", ["x"]]
        for value in values:
            with (
                self.subTest(value=value),
                self.assertRaisesRegex(TypeError, "must be of type str"),
            ):
                table["A"] = value
        self.assertEqual(len(table), 0)

    def test_rejects_null_characters_everywhere(self):
        table = gtatext.GTATextTable()

        with self.assertRaisesRegex(ValueError, "null character"):
            table["A"] = "a\0b"
        with self.assertRaisesRegex(ValueError, "null character"):
            table.setdefault("A", "a\0b")
        with self.assertRaisesRegex(ValueError, "null character"):
            gtatext.GTATextTable({"A": "\0"})
        self.assertEqual(len(table), 0)

    def test_store_validated_key_still_validates_the_value(self):
        table = gtatext.GTATextTable()

        tables.store_validated_key(table, "AB", " x  y ")
        self.assertEqual(dict(table), {"AB": "x y"})
        with self.assertRaisesRegex(ValueError, "null character"):
            tables.store_validated_key(table, "CD", "a\0")
        with self.assertRaisesRegex(ValueError, "unclosed token"):
            tables.store_validated_key(table, "CD", "~a")
        self.assertEqual(list(table), ["AB"])


class FormatTokenTest(unittest.TestCase):
    def store(self, value: str) -> str:
        table = gtatext.GTATextTable()
        table["A"] = value
        return table["A"]

    def test_accepts_single_and_adjacent_tokens(self):
        for value in ("~k~", "~r~~w~", "~r~ ~w~text", "x~btn_1~y", "~A1_~"):
            with self.subTest(value=value):
                self.assertEqual(self.store(value), value)

    def test_accepts_spaces_inside_tokens(self):
        self.assertEqual(self.store("~ w~Stai"), "~ w~Stai")
        self.assertEqual(self.store("~a b~"), "~a b~")

    def test_rejects_empty_tokens(self):
        with self.assertRaisesRegex(ValueError, "empty format token"):
            self.store("a~~b")

    def test_rejects_unclosed_tokens(self):
        for value in ("~r", "a ~ b", "~a~ ~b", "~a~~"):
            with (
                self.subTest(value=value),
                self.assertRaisesRegex(ValueError, "unclosed token"),
            ):
                self.store(value)

    def test_rejects_disallowed_characters_in_tokens(self):
        for char in ("-", "{", "[", ".", "!", "\u00e9", "\0"):
            with self.subTest(char=char), self.assertRaises(ValueError):
                self.store(f"~a{char}b~")

    def test_a_newline_inside_a_token_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "invalid characters"):
            self.store("~a\nb~")

    def test_failed_assignment_leaves_the_table_unchanged(self):
        table = gtatext.GTATextTable({"A": "keep"})

        with self.assertRaises(ValueError):
            table["A"] = "~bad"

        self.assertEqual(table["A"], "keep")


ASCII = gtatext.ASCII_GLYPH_CHARMAP


def read_table(data: bytes, charmap=ASCII) -> gtatext.GTATextTable:
    return tables.read_table(io.BytesIO(data), charmap)


def write_table(entries: dict[str, str], charmap=ASCII) -> bytes:
    stream = io.BytesIO()
    tables.write_table(gtatext.GTATextTable(entries), stream, charmap)
    return stream.getvalue()


class ReadTableTest(unittest.TestCase):
    def test_entries_keep_their_tdat_order(self):
        table = read_table(support.table_bytes({"B": "two", "A": "one"}))

        self.assertEqual(list(table.items()), [("B", "two"), ("A", "one")])

    def test_text_is_normalized_like_any_assigned_value(self):
        table = read_table(support.table_bytes({"A": " a  b "}))

        self.assertEqual(table["A"], "a b")

    def test_key_chunk_may_be_supplied_by_the_caller(self):
        stream = io.BytesIO(support.table_bytes({"A": "x"}))
        key_chunk = _chunks.GTATextChunk.from_file(stream)

        table = tables.read_table(stream, ASCII, key_chunk)

        self.assertEqual(dict(table), {"A": "x"})

    def test_the_first_chunk_must_be_tkey(self):
        with self.assertRaisesRegex(
            gtatext.GTATextParseError, "expected KEY chunk, got DATA"
        ):
            read_table(support.data_chunk("A"))

    def test_a_missing_tdat_chunk_is_reported(self):
        with self.assertRaisesRegex(
            gtatext.GTATextParseError, "DATA chunk header: expected 8 bytes"
        ):
            read_table(support.key_chunk([("A", 0)]))

    def test_a_key_without_a_string(self):
        data = support.key_chunk([("A", 0), ("B", 6)])
        data += support.data_chunk("AB")

        with self.assertRaisesRegex(
            gtatext.GTATextParseError,
            "offset mismatch: keys without strings: 'B' \\(offset 6\\)$",
        ):
            read_table(data)

    def test_a_string_without_a_key(self):
        data = support.key_chunk([("A", 0)]) + support.data_chunk("AB", "C")

        with self.assertRaisesRegex(
            gtatext.GTATextParseError,
            "offset mismatch: strings without keys at offsets: 6$",
        ):
            read_table(data)

    def test_both_kinds_of_mismatch_are_reported_together(self):
        data = support.key_chunk([("A", 0), ("B", 2)]) + support.data_chunk(
            "AB", "C"
        )

        with self.assertRaisesRegex(
            gtatext.GTATextParseError,
            "keys without strings: 'B' \\(offset 2\\) \\| "
            "strings without keys at offsets: 6",
        ):
            read_table(data)

    def test_key_offsets_must_be_string_starts(self):
        data = support.key_chunk([("A", 2)]) + support.data_chunk("AB")

        with self.assertRaisesRegex(
            gtatext.GTATextParseError, "offset mismatch"
        ):
            read_table(data)

    def test_unmapped_codes_name_the_entry_and_the_offset(self):
        data = support.key_chunk([("A", 0), ("B", 6)]) + support.chunk(
            b"TDAT", support.words(65, 66, 0, 65, 0x1234, 0)
        )

        with self.assertRaisesRegex(
            gtatext.GTATextParseError,
            "^entry 'B' \\(TDAT offset 6\\): unmapped character code 0x1234 at "
            "index 1",
        ):
            read_table(data)

    def test_malformed_tokens_name_the_entry(self):
        data = support.key_chunk([("A", 0)]) + support.data_chunk("~ab")

        with self.assertRaisesRegex(
            gtatext.GTATextParseError,
            "^entry 'A' \\(TDAT offset 0\\): .*unclosed token",
        ):
            read_table(data)

    def test_uses_the_supplied_charmap(self):
        charmap = gtatext.GlyphCharmap({0x41: "\u3042"})
        data = support.key_chunk([("A", 0)]) + support.data_chunk("A")

        self.assertEqual(read_table(data, charmap)["A"], "\u3042")


class WriteTableTest(unittest.TestCase):
    def test_keys_are_sorted_and_strings_keep_insertion_order(self):
        self.assertEqual(
            write_table({"b": "two", "a": "one"}),
            support.table_bytes({"B": "two", "A": "one"}),
        )

    def test_key_offsets_point_at_their_strings(self):
        table = read_table(write_table({"b": "two", "a": "one", "c": "x"}))

        self.assertEqual(dict(table), {"B": "two", "A": "one", "C": "x"})

    def test_empty_entries_are_not_written(self):
        self.assertEqual(
            write_table({"a": "x", "b": ""}), support.table_bytes({"A": "x"})
        )

    def test_a_table_without_entries_cannot_be_written(self):
        with self.assertRaisesRegex(
            gtatext.GTATextWriteError, "text table has no entries"
        ):
            write_table({})

    def test_a_table_with_only_empty_entries_cannot_be_written(self):
        with self.assertRaisesRegex(
            gtatext.GTATextWriteError,
            "text table has only empty entries \\(2\\)",
        ):
            write_table({"a": "", "b": ""})

    def test_unmapped_characters_name_the_entry_and_index(self):
        with self.assertRaisesRegex(
            gtatext.GTATextWriteError,
            "^entry 'B': unmapped character '\u00e9' \\(U\\+00E9\\) at index 3",
        ):
            write_table({"a": "x", "b": "caf\u00e9"})

    def test_a_failed_write_leaves_the_stream_untouched(self):
        stream = io.BytesIO(b"keep")
        stream.seek(4)

        with self.assertRaises(gtatext.GTATextWriteError):
            tables.write_table(
                gtatext.GTATextTable({"a": "x", "b": "\u00e9"}), stream, ASCII
            )

        self.assertEqual(stream.getvalue(), b"keep")

    def test_uses_the_supplied_charmap(self):
        charmap = gtatext.GlyphCharmap({0x41: "\u3042"})

        data = write_table({"a": "\u3042"}, charmap)

        self.assertEqual(
            data,
            support.key_chunk([("A", 0)])
            + support.chunk(b"TDAT", support.words(0x41, 0)),
        )

    def test_writing_then_reading_restores_the_table(self):
        entries = {"k1": "hello ~k~", "k2": "x", "k3": "a b c"}

        table = read_table(write_table(entries))

        self.assertEqual(dict(table), dict(gtatext.GTATextTable(entries)))


if __name__ == "__main__":
    unittest.main()
