import io
import pickle
import unittest

import support

import gtatext
from gtatext import _chunks
from gtatext import errors

TABLE = _chunks.GTATextChunkType.TABLE
KEY = _chunks.GTATextChunkType.KEY
DATA = _chunks.GTATextChunkType.DATA


def read_chunk(data: bytes, **keywords) -> _chunks.GTATextChunk:
    return _chunks.GTATextChunk.from_file(io.BytesIO(data), **keywords)


class ChunkTypeTest(unittest.TestCase):
    def test_layouts(self):
        self.assertEqual(
            [(kind.magic, kind.entry_size) for kind in (TABLE, KEY, DATA)],
            [(b"TABL", 12), (b"TKEY", 12), (b"TDAT", 2)],
        )

    def test_payload_alignment_is_the_entry_size(self):
        for kind in (TABLE, KEY, DATA):
            self.assertEqual(kind.alignment, kind.entry_size)


class HeaderTest(unittest.TestCase):
    def test_reads_the_header_and_leaves_the_stream_after_the_payload(self):
        stream = io.BytesIO(support.data_chunk("AB") + b"next")

        chunk = _chunks.GTATextChunk.from_file(stream)

        self.assertIs(chunk.type, DATA)
        self.assertEqual(chunk.payload, support.string_words("AB"))
        self.assertEqual(stream.read(), b"next")

    def test_truncated_header(self):
        for size in range(8):
            with (
                self.subTest(size=size),
                self.assertRaisesRegex(
                    gtatext.GTATextParseError,
                    f"^chunk header: expected 8 bytes, got {size}",
                ),
            ):
                read_chunk(support.data_chunk("A")[:size])

    def test_header_errors_name_the_expected_type(self):
        with self.assertRaisesRegex(
            gtatext.GTATextParseError, "^KEY chunk header: expected 8 bytes"
        ):
            read_chunk(b"TKE", expected_type=KEY)

    def test_unknown_magic(self):
        with self.assertRaisesRegex(
            gtatext.GTATextParseError, "unknown magic b'ABCD'"
        ):
            read_chunk(b"ABCD\0\0\0\0")

    def test_unexpected_chunk_type(self):
        with self.assertRaisesRegex(
            gtatext.GTATextParseError, "^expected KEY chunk, got DATA"
        ):
            read_chunk(support.data_chunk("A"), expected_type=KEY)

    def test_truncated_payload(self):
        data = support.chunk(b"TDAT", support.string_words("AB"))

        for cut in (1, 2, 5, 6):
            with (
                self.subTest(cut=cut),
                self.assertRaisesRegex(
                    gtatext.GTATextParseError,
                    f"^DATA chunk payload: expected 6 bytes, got {6 - cut}",
                ),
            ):
                read_chunk(data[:-cut])

    def test_reads_streams_that_return_short_reads(self):
        data = support.data_chunk("AB", "C")

        chunk = _chunks.GTATextChunk.from_file(support.Trickle(data))

        self.assertEqual(list(chunk.entries), [(0, (65, 66)), (6, (67,))])

    def test_truncated_payload_on_a_short_reading_stream(self):
        with self.assertRaisesRegex(
            gtatext.GTATextParseError, "payload: expected 6 bytes, got 4"
        ):
            _chunks.GTATextChunk.from_file(
                support.Trickle(support.data_chunk("AB")[:-2])
            )


class PayloadTest(unittest.TestCase):
    def test_empty_payloads_are_rejected(self):
        for magic in (b"TABL", b"TKEY", b"TDAT"):
            with (
                self.subTest(magic=magic),
                self.assertRaisesRegex(
                    gtatext.GTATextParseError, "payload is empty"
                ),
            ):
                read_chunk(support.chunk(magic, b""))

    def test_payload_sizes_must_be_multiples_of_the_entry_size(self):
        for magic, size, alignment in (
            (b"TABL", 13, 12),
            (b"TKEY", 11, 12),
            (b"TDAT", 3, 2),
        ):
            with self.subTest(magic=magic):
                with self.assertRaises(errors.GTATextAlignmentError) as raised:
                    read_chunk(support.chunk(magic, bytes(size)))
                self.assertEqual(raised.exception.value, size)
                self.assertEqual(raised.exception.alignment, alignment)


class TableChunkTest(unittest.TestCase):
    def test_entries_are_offset_and_name_pairs(self):
        chunk = read_chunk(
            support.table_chunk([("MAIN", 16), ("SUB", 40), ("ZED", 44)])
        )

        self.assertEqual(
            list(chunk.entries), [(16, "MAIN"), (40, "SUB"), (44, "ZED")]
        )

    def test_the_first_table_must_be_main(self):
        with self.assertRaisesRegex(
            gtatext.GTATextParseError, "entry #0: first entry name \\('SUB'\\)"
        ):
            read_chunk(support.table_chunk([("SUB", 16)]))

    def test_names_must_be_unique(self):
        with self.assertRaisesRegex(
            gtatext.GTATextParseError, "entry #2: duplicate name 'SUB'"
        ):
            read_chunk(
                support.table_chunk([("MAIN", 16), ("SUB", 20), ("SUB", 24)])
            )

    def test_offsets_must_strictly_increase(self):
        for entries in (
            [("MAIN", 20), ("SUB", 20)],
            [("MAIN", 20), ("SUB", 16)],
        ):
            with (
                self.subTest(entries=entries),
                self.assertRaisesRegex(
                    gtatext.GTATextParseError, "entry #1: offsets are not"
                ),
            ):
                read_chunk(support.table_chunk(entries))

    def test_offsets_must_be_aligned_to_four_bytes(self):
        for offset in (17, 18, 19):
            with (
                self.subTest(offset=offset),
                self.assertRaisesRegex(
                    errors.GTATextAlignmentError,
                    "TABLE entry #0 offset: value .* aligned to 4",
                ),
            ):
                read_chunk(support.table_chunk([("MAIN", offset)]))

    def test_names_are_validated(self):
        payload = support.TABLE_ENTRY.pack(b"main\0\0\0\0", 16)

        with self.assertRaisesRegex(
            gtatext.GTATextParseError, "entry #0: name 'main' contains lower"
        ):
            read_chunk(support.chunk(b"TABL", payload))


class KeyChunkTest(unittest.TestCase):
    def test_entries_are_offset_and_name_pairs(self):
        chunk = read_chunk(support.key_chunk([("A", 0), ("B", 6)]))

        self.assertEqual(list(chunk.entries), [(0, "A"), (6, "B")])

    def test_keys_must_be_sorted_without_repeats(self):
        for entries in ([("B", 0), ("A", 4)], [("A", 0), ("A", 4)]):
            with (
                self.subTest(entries=entries),
                self.assertRaisesRegex(
                    gtatext.GTATextParseError,
                    "entry #1: entries are not sorted lexicographically",
                ),
            ):
                read_chunk(support.key_chunk(entries))

    def test_sorting_is_by_ascii_code(self):
        read_chunk(
            support.key_chunk([("1", 0), ("A", 4), ("AB", 8), ("A_", 12)])
        )
        with self.assertRaises(gtatext.GTATextParseError):
            read_chunk(support.key_chunk([("A_", 0), ("AB", 4)]))

    def test_data_offsets_must_be_unique(self):
        with self.assertRaisesRegex(
            gtatext.GTATextParseError, "entry #1: duplicate offset 0"
        ):
            read_chunk(support.key_chunk([("A", 0), ("B", 0)]))

    def test_data_offsets_must_be_aligned_to_two_bytes(self):
        with self.assertRaisesRegex(
            errors.GTATextAlignmentError, "KEY entry #0 offset"
        ):
            read_chunk(support.key_chunk([("A", 1)]))

    def test_names_are_validated(self):
        for raw, message in (
            (b"ABCDEFGH", "not null-terminated"),
            (b"AB\0C\0\0\0\0", "non-null data after null terminator"),
            (b"ab\0\0\0\0\0\0", "lowercase"),
            (b"\0" * 8, "is empty"),
        ):
            with (
                self.subTest(raw=raw),
                self.assertRaisesRegex(
                    gtatext.GTATextParseError, f"entry #0: name .*{message}"
                ),
            ):
                read_chunk(
                    support.chunk(b"TKEY", support.KEY_ENTRY.pack(0, raw))
                )


class DataChunkTest(unittest.TestCase):
    def test_entries_are_offsets_and_code_units_without_terminators(self):
        chunk = read_chunk(support.data_chunk("AB", "C", "DEF"))

        self.assertEqual(
            list(chunk.entries),
            [(0, (65, 66)), (6, (67,)), (10, (68, 69, 70))],
        )

    def test_entries_can_be_iterated_more_than_once(self):
        chunk = read_chunk(support.data_chunk("AB"))

        self.assertEqual(list(chunk.entries), list(chunk.entries))

    def test_strings_must_be_null_terminated(self):
        chunk = read_chunk(support.chunk(b"TDAT", support.words(65, 66)))

        with self.assertRaisesRegex(
            gtatext.GTATextParseError,
            "string at offset 0 is not null-terminated",
        ):
            list(chunk.entries)

    def test_an_unterminated_last_string_is_reported_with_its_offset(self):
        chunk = read_chunk(support.chunk(b"TDAT", support.words(65, 0, 66, 67)))

        with self.assertRaisesRegex(
            gtatext.GTATextParseError, "string at offset 4 is not"
        ):
            list(chunk.entries)

    def test_empty_strings_are_rejected(self):
        for words, offset in (
            ((65, 0, 0, 66, 0), 4),
            ((65, 0, 0), 4),
            ((0, 65, 0), 0),
        ):
            with self.subTest(words=words):
                chunk = read_chunk(
                    support.chunk(b"TDAT", support.words(*words))
                )
                with self.assertRaisesRegex(
                    gtatext.GTATextParseError,
                    f"empty string at offset {offset}",
                ):
                    list(chunk.entries)


class WritingTest(unittest.TestCase):
    def test_to_file_reproduces_the_chunk_bytes(self):
        for data in (
            support.table_chunk([("MAIN", 16), ("SUB", 40)]),
            support.key_chunk([("A", 0), ("B", 6)]),
            support.data_chunk("AB", "C"),
        ):
            with self.subTest(magic=data[:4]):
                stream = io.BytesIO()

                read_chunk(data).to_file(stream)

                self.assertEqual(stream.getvalue(), data)

    def test_write_raw_does_not_validate(self):
        stream = io.BytesIO()

        _chunks.GTATextChunk.write_raw(stream, DATA, b"\1\2\3")

        self.assertEqual(stream.getvalue(), b"TDAT\3\0\0\0\1\2\3")

    def test_chunks_are_immutable(self):
        chunk = read_chunk(support.data_chunk("A"))

        with self.assertRaises(AttributeError):
            chunk.payload = b""  # ty: ignore[invalid-assignment]

    def test_chunks_compare_by_type_and_payload(self):
        data = support.data_chunk("A")

        self.assertEqual(read_chunk(data), read_chunk(data))
        self.assertNotEqual(
            read_chunk(data), read_chunk(support.data_chunk("B"))
        )


class AlignmentErrorTest(unittest.TestCase):
    def test_alignment_errors_are_parse_errors(self):
        self.assertTrue(
            issubclass(errors.GTATextAlignmentError, gtatext.GTATextParseError)
        )

    def test_alignment_errors_survive_pickling(self):
        error = errors.GTATextAlignmentError(13, 12, "ctx")

        clone = pickle.loads(pickle.dumps(error))

        self.assertEqual(str(clone), str(error))
        self.assertEqual((clone.value, clone.alignment), (13, 12))


if __name__ == "__main__":
    unittest.main()
