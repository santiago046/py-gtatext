import io
from typing import Any, BinaryIO, cast
import unittest

import support
from support import as_dicts
from support import make_main_only
from support import make_text
from support import read_binary
from support import write_binary

import gtatext
from gtatext import _chunks


class MappingTest(unittest.TestCase):
    def test_names_are_normalized_by_every_access_path(self):
        text = make_text()

        self.assertIn("sub", text)
        self.assertIs(text["sub"], text["SUB"])
        self.assertIs(text.get("Sub"), text["SUB"])
        self.assertIsNone(text.get("nope"))

        text["new"] = gtatext.GTATextTable({"zz": "x"})
        self.assertEqual(list(text), ["MAIN", "SUB", "ZED", "NEW"])

        del text["new"]
        self.assertNotIn("NEW", text)

    def test_invalid_names_are_rejected_when_storing(self):
        text = gtatext.GTAText()

        cases: list[tuple[Any, type[Exception]]] = [
            ("bad name!", ValueError),
            ("", ValueError),
            ("ABCDEFGH", ValueError),
            (5, TypeError),
            (None, TypeError),
        ]
        for name, error_type in cases:
            with self.subTest(name=name), self.assertRaises(error_type):
                text[name] = gtatext.GTATextTable()
        self.assertEqual(len(text), 0)

    def test_values_must_be_tables(self):
        text = gtatext.GTAText()

        values: list[Any] = ["text", {"A": "x"}, None, 5]
        for value in values:
            with (
                self.subTest(value=value),
                self.assertRaisesRegex(TypeError, "GTATextTable"),
            ):
                text["SUB"] = value

    def test_invalid_names_are_never_contained_and_never_found(self):
        text = make_text()

        names: list[Any] = ["bad name", "", "ABCDEFGH", 5, None]
        for name in names:
            with self.subTest(name=name):
                self.assertNotIn(name, text)
                self.assertEqual(text.get(name, "fallback"), "fallback")

    def test_views_read_stored_items(self):
        text = make_text()

        self.assertEqual(list(text.keys()), ["MAIN", "SUB", "ZED"])
        self.assertEqual([entry[0] for entry in text.items()], list(text))
        self.assertEqual(len(list(text.values())), 3)
        self.assertIn("SUB", text.keys())

    def test_update_and_inplace_or_validate_every_entry(self):
        text = gtatext.GTAText()
        invalid_tables: Any = {"SUB": "not a table"}

        with self.assertRaises(ValueError):
            text |= {"bad name!": gtatext.GTATextTable()}
        with self.assertRaises(TypeError):
            text |= invalid_tables
        with self.assertRaises(TypeError):
            text.update(invalid_tables)
        text |= {"sub": gtatext.GTATextTable({"A": "x"})}
        text.update({"other": gtatext.GTATextTable({"B": "y"})})

        self.assertEqual(list(text), ["SUB", "OTHER"])

    def test_pop(self):
        text = make_text()

        self.assertEqual(list(text.pop("zed")), ["A"])
        self.assertNotIn("ZED", text)
        with self.assertRaises(KeyError):
            text.pop("zed")
        with self.assertRaises(KeyError):
            text.pop("bad name")

    def test_pop_defaults(self):
        text = make_text()

        names: list[Any] = ["NOPE", "bad name", 123]
        for name in names:
            with self.subTest(name=name):
                self.assertEqual(text.pop(name, "d"), "d")
                self.assertIsNone(text.pop(name, None))

    def test_pop_rejects_more_than_one_default(self):
        text = make_text()

        names: list[Any] = ["SUB", "NOPE", 123]
        for name in names:
            with (
                self.subTest(name=name),
                self.assertRaisesRegex(TypeError, "at most 2 arguments, got 3"),
            ):
                text.pop(name, "a", "b")
        self.assertIn("SUB", text)

    def test_setdefault(self):
        text = make_text()
        table = gtatext.GTATextTable({"NEW1": "x"})

        self.assertIs(text.setdefault("sub"), text["SUB"])
        self.assertIs(text.setdefault("new", table), table)
        self.assertIs(text.setdefault("new", gtatext.GTATextTable()), table)
        self.assertEqual(len(text.setdefault("empty")), 0)
        self.assertIn("EMPTY", text)

    def test_setdefault_rejects_invalid_arguments(self):
        text = make_text()

        cases: list[tuple[Any, Any, type[Exception]]] = [
            ("bad name", None, ValueError),
            (5, None, TypeError),
            ("NEW", "text", TypeError),
            ("SUB", {"A": "x"}, TypeError),
        ]
        for name, default, error_type in cases:
            with (
                self.subTest(name=name, default=default),
                self.assertRaises(error_type),
            ):
                text.setdefault(name, default)
        self.assertNotIn("NEW", text)


class UniqueKeysTest(unittest.TestCase):
    def test_assigned_tables_cannot_repeat_keys_of_other_tables(self):
        text = make_text()

        with self.assertRaisesRegex(
            ValueError, "table 'NEW'.*'AB' \\(also in 'MAIN'\\)"
        ):
            text["new"] = gtatext.GTATextTable({"ab": "x"})
        with self.assertRaisesRegex(ValueError, "table 'NEW'"):
            text.setdefault("NEW", gtatext.GTATextTable({"Q1": "x"}))
        with self.assertRaisesRegex(ValueError, "table 'NEW'"):
            text.update({"NEW": gtatext.GTATextTable({"Q2": "x"})})
        self.assertNotIn("NEW", text)

    def test_constructor_checks_keys_too(self):
        with self.assertRaisesRegex(ValueError, "already in another table"):
            gtatext.GTAText(
                {
                    "MAIN": gtatext.GTATextTable({"A": "x"}),
                    "SUB": gtatext.GTATextTable({"a": "y"}),
                }
            )

    def test_replacing_a_table_may_reuse_its_own_keys(self):
        text = make_text()

        text["SUB"] = gtatext.GTATextTable({"Q1": "new"})

        self.assertEqual(dict(text["SUB"]), {"Q1": "new"})

    def test_keys_of_empty_entries_count(self):
        text = make_text()

        with self.assertRaises(ValueError):
            text["NEW"] = gtatext.GTATextTable({"AB": ""})

    def test_keys_added_later_to_a_stored_table_are_caught_on_write(self):
        text = make_text()
        text["SUB"]["AB"] = "x"

        with self.assertRaisesRegex(
            gtatext.GTATextWriteError,
            "table 'SUB' contains globally duplicated keys: 'AB' \\(also in "
            "'MAIN'\\)",
        ):
            write_binary(text)
        with self.assertRaisesRegex(
            gtatext.GTATextWriteError, "globally duplicated key 'AB'"
        ):
            support.write_source(text)

    def test_duplicates_count_even_in_tables_skipped_for_being_empty(self):
        text = gtatext.GTAText({"MAIN": gtatext.GTATextTable({"A": "x"})})
        text["SUB"] = gtatext.GTATextTable()
        text["SUB"]["A"] = ""

        with self.assertRaisesRegex(
            gtatext.GTATextWriteError, "globally duplicated keys: 'A'"
        ):
            write_binary(text)
        with self.assertRaisesRegex(
            gtatext.GTATextWriteError, "globally duplicated key 'A'"
        ):
            support.write_source(text)


class BinaryLayoutTest(unittest.TestCase):
    def test_main_only_collections_are_written_without_an_index(self):
        data = write_binary(make_main_only())

        self.assertTrue(data.startswith(b"TKEY"))
        self.assertEqual(data, support.table_bytes({"A": "x", "B": "yz"}))

    def test_other_collections_are_written_with_an_index(self):
        data = write_binary(make_text())

        self.assertTrue(data.startswith(b"TABL"))

    def test_layout_matches_an_independently_built_file(self):
        tables = {
            "MAIN": {"B": "two words", "A": "one"},
            "SUB": {"Z": "ab", "Y": "abcd"},
            "ZED": {"K": "x"},
        }
        text = gtatext.GTAText(
            {
                name: gtatext.GTATextTable(entries)
                for name, entries in tables.items()
            }
        )

        self.assertEqual(write_binary(text), support.indexed_bytes(tables))

    def test_tables_are_aligned_to_four_bytes_with_zero_padding(self):
        # A single-character string makes the TDAT payload 4 bytes, and a
        # two-character one makes it 6, so only the second needs padding.
        for body, padding in (("x", 0), ("xy", 2)):
            with self.subTest(body=body):
                text = gtatext.GTAText(
                    {
                        "MAIN": gtatext.GTATextTable({"A": body}),
                        "SUB": gtatext.GTATextTable({"B": "z"}),
                    }
                )
                data = write_binary(text)

                sub_offset = support.TABLE_ENTRY.unpack_from(data, 20)[1]
                self.assertEqual(sub_offset % 4, 0)
                self.assertEqual(
                    data[sub_offset - padding : sub_offset], bytes(padding)
                )

    def test_nothing_follows_the_last_tdat(self):
        for body in ("x", "xy"):
            with self.subTest(body=body):
                text = gtatext.GTAText(
                    {
                        "MAIN": gtatext.GTATextTable({"A": "x"}),
                        "SUB": gtatext.GTATextTable({"B": body}),
                    }
                )

                data = write_binary(text)

                self.assertTrue(
                    data.endswith(support.string_words(body)), data[-8:]
                )

    def test_tdat_keeps_insertion_order_and_tkey_is_sorted(self):
        text = gtatext.GTAText(
            {"MAIN": gtatext.GTATextTable({"b": "two", "a": "one"})}
        )
        data = write_binary(text)

        chunk = _chunks.GTATextChunk.from_file(io.BytesIO(data))
        self.assertEqual([entry[1] for entry in chunk.entries], ["A", "B"])
        self.assertEqual(list(chunk.entries), [(8, "A"), (0, "B")])

    def test_subtables_without_text_are_skipped(self):
        text = make_text()
        text["EMPTY"] = gtatext.GTATextTable({"E1": "", "E2": ""})
        text["NONE"] = gtatext.GTATextTable()

        data = write_binary(text)

        self.assertEqual(data, write_binary(make_text()))
        self.assertNotIn("EMPTY", as_dicts(read_binary(data)))

    def test_only_empty_subtables_leave_the_collection_unindexed(self):
        text = make_main_only()
        text["EMPTY"] = gtatext.GTATextTable({"E1": ""})

        self.assertEqual(write_binary(text), write_binary(make_main_only()))

    def test_main_without_text_cannot_be_written(self):
        for entries in ({}, {"A": ""}):
            with self.subTest(entries=entries):
                text = gtatext.GTAText({"MAIN": gtatext.GTATextTable(entries)})

                with self.assertRaisesRegex(
                    gtatext.GTATextWriteError,
                    "failed to write table 'MAIN': text table has",
                ):
                    write_binary(text)

    def test_empty_main_with_subtables_cannot_be_written(self):
        text = gtatext.GTAText(
            {
                "MAIN": gtatext.GTATextTable(),
                "SUB": gtatext.GTATextTable({"A": "x"}),
            }
        )

        with self.assertRaisesRegex(
            gtatext.GTATextWriteError, "failed to write table 'MAIN'"
        ):
            write_binary(text)

    def test_main_must_be_the_first_table(self):
        text = gtatext.GTAText(
            {
                "SUB": gtatext.GTATextTable({"A": "x"}),
                "MAIN": gtatext.GTATextTable({"B": "y"}),
            }
        )

        with self.assertRaisesRegex(
            gtatext.GTATextWriteError,
            "expected 'MAIN' as first table, got 'SUB'",
        ):
            write_binary(text)

    def test_empty_collections_cannot_be_written(self):
        with self.assertRaisesRegex(gtatext.GTATextWriteError, "got no tables"):
            write_binary(gtatext.GTAText())


class BinaryReadTest(unittest.TestCase):
    MAIN = support.table_bytes({"A": "x"})
    SUB = support.table_bytes({"B": "y"}, "SUB")
    BASE = 8 + 12 * 2

    def build(self, main_offset=None, sub_offset=None, gap=b"") -> bytes:
        main_offset = self.BASE if main_offset is None else main_offset
        if sub_offset is None:
            sub_offset = self.BASE + len(self.MAIN) + len(gap)
        return (
            support.table_chunk([("MAIN", main_offset), ("SUB", sub_offset)])
            + self.MAIN
            + gap
            + self.SUB
        )

    def assert_parse_error(self, data: bytes, message: str):
        with self.assertRaisesRegex(gtatext.GTATextParseError, message):
            read_binary(data)

    def test_reads_a_hand_built_file(self):
        self.assertEqual(
            as_dicts(read_binary(self.build())),
            {"MAIN": {"A": "x"}, "SUB": {"B": "y"}},
        )

    def test_unindexed_files_hold_only_main(self):
        text = read_binary(self.MAIN)

        self.assertEqual(as_dicts(text), {"MAIN": {"A": "x"}})

    def test_padding_between_tables_is_skipped(self):
        data = self.build(gap=bytes(4))

        self.assertEqual(as_dicts(read_binary(data))["SUB"], {"B": "y"})

    def test_bytes_after_the_last_table_are_ignored(self):
        for data in (self.build() + b"trailing", self.MAIN + b"trailing"):
            with self.subTest(size=len(data)):
                self.assertEqual(
                    as_dicts(read_binary(data))["MAIN"], {"A": "x"}
                )

    def test_odd_sized_tdat_chunks_between_aligned_tables(self):
        tables = {"MAIN": {"A": "abc"}, "SUB": {"B": "y"}, "ZED": {"C": "ab"}}

        text = read_binary(support.indexed_bytes(tables))

        self.assertEqual(as_dicts(text), tables)

    def test_the_first_chunk_must_be_tabl_or_tkey(self):
        self.assert_parse_error(
            support.data_chunk("A"), "expected TABLE or KEY chunk, got DATA"
        )

    def test_empty_input(self):
        self.assert_parse_error(b"", "^chunk header: expected 8 bytes, got 0")

    def test_main_must_follow_the_index_directly(self):
        for offset in (self.BASE - 4, self.BASE + 4):
            with self.subTest(offset=offset):
                self.assert_parse_error(
                    self.build(main_offset=offset),
                    f"'MAIN' table offset {offset} does not directly follow "
                    f"the index \\(expected {self.BASE}\\)",
                )

    def test_table_offsets_must_be_inside_the_file(self):
        size = len(self.build())
        for offset in (size, size + 4, size + 4000):
            with self.subTest(offset=offset):
                self.assert_parse_error(
                    self.build(sub_offset=offset),
                    f"table 'SUB' offset {offset} is outside file size {size}",
                )

    def test_table_offsets_must_be_aligned(self):
        with self.assertRaisesRegex(
            gtatext.errors.GTATextAlignmentError, "TABLE entry #1 offset"
        ):
            read_binary(self.build(sub_offset=self.BASE + len(self.MAIN) + 2))

    def test_a_table_cannot_cross_into_the_next_table_range(self):
        self.assert_parse_error(
            self.build(sub_offset=self.BASE + len(self.MAIN) - 4),
            "failed to read table 'MAIN' at offset 32: DATA chunk payload",
        )

    def test_subtable_headers_must_match_the_index(self):
        data = self.build().replace(b"SUB\0\0\0\0\0TKEY", b"OTH\0\0\0\0\0TKEY")

        self.assert_parse_error(
            data,
            "failed to read table 'SUB' at offset 64: "
            "expected table name 'SUB', got 'OTH'",
        )

    def test_subtable_headers_are_validated(self):
        for header, message in (
            (b"sub\0\0\0\0\0", "contains lowercase"),
            (b"SUB\0\0\0\0X", "non-null data after null terminator"),
            (b"SUBSUBSU", "not null-terminated"),
        ):
            with self.subTest(header=header):
                data = self.build().replace(
                    b"SUB\0\0\0\0\0TKEY", header + b"TKEY"
                )
                self.assert_parse_error(
                    data, f"subtable 'SUB' header: name .*{message}"
                )

    def test_truncated_subtable_headers(self):
        data = self.build()
        cut = data.index(b"SUB\0\0\0\0\0TKEY")

        self.assert_parse_error(
            data[: cut + 3],
            "subtable 'SUB' header truncated: expected 8 bytes, got 3",
        )
        self.assert_parse_error(
            data[: cut + 8], "KEY chunk header: expected 8 bytes, got 0"
        )

    def test_truncated_files(self):
        for data in (self.build(), self.MAIN):
            for size in range(len(data)):
                with (
                    self.subTest(size=size, total=len(data)),
                    self.assertRaises(gtatext.GTATextParseError),
                ):
                    read_binary(data[:size])

    def test_keys_must_be_unique_across_tables(self):
        data = support.indexed_bytes({"MAIN": {"A": "x"}, "SUB": {"A": "y"}})

        self.assert_parse_error(
            data,
            "text table 'SUB' contains globally duplicated keys: "
            "'A' \\(also in 'MAIN'\\)",
        )

    def test_errors_in_a_table_name_the_table_and_its_offset(self):
        wide = gtatext.GlyphCharmap(
            {**gtatext.ASCII_GLYPH_CHARMAP, 0xA9: "\u00e9"}
        )
        text = gtatext.GTAText(
            {
                "MAIN": gtatext.GTATextTable({"A": "ok"}),
                "SUB": gtatext.GTATextTable({"B": "\u00e9"}),
            }
        )
        data = write_binary(text, wide)

        with self.assertRaisesRegex(
            gtatext.GTATextParseError,
            "^failed to read table 'SUB' at offset \\d+: entry 'B' "
            "\\(TDAT offset 0\\): unmapped character code 0x00A9",
        ):
            read_binary(data)


class StreamTest(unittest.TestCase):
    def test_non_seekable_streams_are_read(self):
        for text in (make_main_only(), make_text()):
            with self.subTest(tables=len(text)):
                stream = io.BufferedReader(
                    support.NonSeekable(write_binary(text))
                )

                self.assertEqual(
                    as_dicts(gtatext.GTAText.from_file(stream)), as_dicts(text)
                )

    def test_streams_with_short_reads_are_read(self):
        for text in (make_main_only(), make_text()):
            with self.subTest(tables=len(text)):
                stream = cast(BinaryIO, support.Trickle(write_binary(text)))

                self.assertEqual(
                    as_dicts(gtatext.GTAText.from_file(stream)), as_dicts(text)
                )

    def test_data_embedded_in_a_larger_stream(self):
        for text in (make_main_only(), make_text()):
            with self.subTest(tables=len(text)):
                stream = io.BytesIO(b"P" * 16 + write_binary(text) + b"S" * 40)
                stream.seek(16)

                self.assertEqual(
                    as_dicts(gtatext.GTAText.from_file(stream)), as_dicts(text)
                )

    def test_table_offsets_are_relative_to_the_start_position(self):
        data = write_binary(make_text())

        for prefix in (b"", b"\0" * 4, b"\xff" * 20):
            with self.subTest(prefix=len(prefix)):
                stream = io.BytesIO(prefix + data)
                stream.seek(len(prefix))

                self.assertEqual(
                    as_dicts(gtatext.GTAText.from_file(stream)),
                    as_dicts(make_text()),
                )

    def test_writing_starts_at_the_current_position(self):
        text = make_text()
        stream = io.BytesIO(b"P" * 16)
        stream.seek(16)

        text.to_file(stream)
        stream.write(b"S" * 40)

        self.assertTrue(stream.getvalue().startswith(b"P" * 16 + b"TABL"))
        stream.seek(16)
        self.assertEqual(
            as_dicts(gtatext.GTAText.from_file(stream)), as_dicts(text)
        )

    def test_writing_does_not_need_a_seekable_stream(self):
        class Sink(io.RawIOBase):
            def __init__(self):
                super().__init__()
                self.data = bytearray()

            def writable(self):
                return True

            def write(self, data):
                self.data.extend(data)
                return len(data)

        sink = Sink()

        make_text().to_file(cast(BinaryIO, sink))

        self.assertEqual(bytes(sink.data), write_binary(make_text()))

    def test_text_streams_are_rejected(self):
        with self.assertRaisesRegex(TypeError, "binary stream"):
            make_text().to_file(cast(Any, io.StringIO()))
        with self.assertRaisesRegex(TypeError, "binary stream"):
            gtatext.GTAText.from_file(cast(Any, io.StringIO()))
        with self.assertRaisesRegex(TypeError, "text stream"):
            gtatext.GTAText.from_source_file(cast(Any, io.BytesIO(b"[A]\n")))
        with self.assertRaisesRegex(TypeError, "text stream"):
            make_text().to_source_file(cast(Any, io.BytesIO()))


class AtomicityTest(unittest.TestCase):
    def assert_write_fails_cleanly(self, text, message):
        stream = io.BytesIO(b"KEEP")
        stream.seek(4)

        with self.assertRaisesRegex(gtatext.GTATextWriteError, message):
            text.to_file(stream)

        self.assertEqual(stream.getvalue(), b"KEEP")
        self.assertEqual(stream.tell(), 4)

    def test_unmapped_character_in_a_later_table(self):
        text = gtatext.GTAText(
            {
                "MAIN": gtatext.GTATextTable({"A": "ok"}),
                "SUB": gtatext.GTATextTable({"B": "caf\u00e9"}),
            }
        )

        self.assert_write_fails_cleanly(
            text, "table 'SUB'.*entry 'B'.*unmapped character"
        )

    def test_main_not_first(self):
        text = gtatext.GTAText(
            {
                "SUB": gtatext.GTATextTable({"A": "x"}),
                "MAIN": gtatext.GTATextTable({"B": "y"}),
            }
        )

        self.assert_write_fails_cleanly(text, "as first table")

    def test_duplicate_keys(self):
        text = make_text()
        text["SUB"]["AB"] = "x"

        self.assert_write_fails_cleanly(text, "duplicated keys")

    def test_main_without_text(self):
        text = make_text()
        text["MAIN"].clear()

        self.assert_write_fails_cleanly(text, "failed to write table 'MAIN'")

    def test_source_writing_fails_before_writing_anything(self):
        text = make_text()
        text["SUB"]["AB"] = "x"
        stream = io.StringIO()

        with self.assertRaises(gtatext.GTATextWriteError):
            text.to_source_file(stream)

        self.assertEqual(stream.getvalue(), "")


class CharmapTest(unittest.TestCase):
    WIDE = gtatext.GlyphCharmap({**gtatext.ASCII_GLYPH_CHARMAP, 0xA9: "\u00e9"})

    def test_round_trip_with_a_custom_charmap(self):
        text = gtatext.GTAText(
            {"MAIN": gtatext.GTATextTable({"A": "caf\u00e9"})}
        )

        data = write_binary(text, self.WIDE)

        self.assertEqual(as_dicts(read_binary(data, self.WIDE)), as_dicts(text))

    def test_glyph_codes_are_written_little_endian(self):
        text = gtatext.GTAText({"MAIN": gtatext.GTATextTable({"A": "\u00e9"})})

        data = write_binary(text, self.WIDE)

        self.assertTrue(data.endswith(b"\xa9\x00\x00\x00"))

    def test_the_default_charmap_is_ascii(self):
        text = gtatext.GTAText({"MAIN": gtatext.GTATextTable({"A": "\u00e9"})})

        with self.assertRaisesRegex(
            gtatext.GTATextWriteError, "unmapped character"
        ):
            write_binary(text)

    def test_unmapped_glyph_on_read(self):
        text = gtatext.GTAText({"MAIN": gtatext.GTATextTable({"A": "\u00e9"})})
        data = write_binary(text, self.WIDE)

        with self.assertRaisesRegex(
            gtatext.GTATextParseError,
            "table 'MAIN'.*entry 'A'.*unmapped character code 0x00A9",
        ):
            read_binary(data)

    def test_break_flagged_codes_round_trip(self):
        charmap = gtatext.GlyphCharmap({0x41: "A", 0x42 | 0x8000: "B"})
        text = gtatext.GTAText({"MAIN": gtatext.GTATextTable({"A": "AB"})})

        data = write_binary(text, charmap)

        self.assertTrue(data.endswith(b"\x41\x00\x42\x80\x00\x00"))
        self.assertEqual(as_dicts(read_binary(data, charmap)), as_dicts(text))


if __name__ == "__main__":
    unittest.main()
