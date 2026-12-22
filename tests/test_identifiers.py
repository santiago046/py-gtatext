import string
import unittest

import gtatext
from gtatext import _constants
from gtatext import _identifiers

KINDS = ("key", "table")
ALLOWED = string.ascii_letters + string.digits + "_@-"


class NormalizeIdentifierTest(unittest.TestCase):
    def test_accepts_one_to_seven_characters(self):
        for kind in KINDS:
            for length in range(1, 8):
                name = "a" * length
                with self.subTest(kind=kind, length=length):
                    self.assertEqual(
                        _identifiers.normalize_identifier(name, kind),
                        "A" * length,
                    )

    def test_rejects_the_empty_name_and_eight_characters(self):
        for kind in KINDS:
            for name, message in (
                ("", "cannot be empty"),
                ("A" * 8, "exceeds maximum length of 7"),
            ):
                with (
                    self.subTest(kind=kind, name=name),
                    self.assertRaisesRegex(ValueError, message),
                ):
                    _identifiers.normalize_identifier(name, kind)

    def test_accepts_every_allowed_character(self):
        for char in ALLOWED:
            with self.subTest(char=char):
                self.assertEqual(
                    _identifiers.normalize_identifier(char, "key"),
                    char.upper(),
                )

    def test_rejects_disallowed_characters(self):
        for char in " .:[]{}~\\/+\0\t\n\u00e9\u00a0\uff21":
            with (
                self.subTest(char=char),
                self.assertRaisesRegex(ValueError, "invalid characters"),
            ):
                _identifiers.normalize_identifier(f"A{char}", "key")

    def test_rejects_names_that_are_not_strings(self):
        for name in (None, 5, 1.5, b"AB", ("A",), True):
            with (
                self.subTest(name=name),
                self.assertRaisesRegex(TypeError, "must be str"),
            ):
                _identifiers.normalize_identifier(name, "key")

    def test_error_messages_name_the_kind(self):
        with self.assertRaisesRegex(ValueError, "^Table name"):
            _identifiers.normalize_identifier("", "table")
        with self.assertRaisesRegex(ValueError, "^Key name"):
            _identifiers.normalize_identifier("", "key")

    def test_rejects_unknown_kind(self):
        with self.assertRaisesRegex(ValueError, "unsupported identifier kind"):
            _identifiers.normalize_identifier("A", "other")


class ValidateRawIdentifierTest(unittest.TestCase):
    def validate(self, raw_name: bytes) -> str:
        return _identifiers.validate_raw_identifier(raw_name, "ctx")

    def test_accepts_null_padded_names(self):
        self.assertEqual(self.validate(b"A\0\0\0\0\0\0\0"), "A")
        self.assertEqual(self.validate(b"AB\0\0\0\0\0\0"), "AB")
        self.assertEqual(self.validate(b"ABCDEFG\0"), "ABCDEFG")

    def test_accepts_every_allowed_uppercase_character(self):
        for char in string.ascii_uppercase + string.digits + "_@-":
            with self.subTest(char=char):
                self.assertEqual(self.validate(char.encode() + b"\0" * 7), char)

    def test_rejects_malformed_names(self):
        for raw_name, message in (
            (b"ab\0\0\0\0\0\0", "lowercase"),
            (b"AB\0C\0\0\0\0", "non-null data"),
            (b"AB\0\0\0\0\0C", "non-null data"),
            (b"ABCDEFGH", "not null-terminated"),
            (b"A B\0\0\0\0\0", "forbidden character"),
            (b"A.B\0\0\0\0\0", "forbidden character"),
            (b"A\xc3\xa9\0\0\0\0\0", "not valid ascii"),
            (b"\0\0\0\0\0\0\0\0", "is empty"),
            (b"\0AB\0\0\0\0\0", "is empty"),
        ):
            with (
                self.subTest(raw_name=raw_name),
                self.assertRaisesRegex(
                    gtatext.GTATextParseError, f"^ctx: name .*{message}"
                ),
            ):
                self.validate(raw_name)


class EncodeIdentifierTest(unittest.TestCase):
    def test_pads_with_nulls_to_the_buffer_size(self):
        for kind in KINDS:
            with self.subTest(kind=kind):
                self.assertEqual(
                    _identifiers.encode_identifier("AB", kind),
                    b"AB\0\0\0\0\0\0",
                )

    def test_seven_characters_leave_room_for_the_terminator(self):
        self.assertEqual(
            _identifiers.encode_identifier("ABCDEFG", "key"), b"ABCDEFG\0"
        )

    def test_rejects_names_without_room_for_the_terminator(self):
        with self.assertRaisesRegex(gtatext.GTATextWriteError, "does not fit"):
            _identifiers.encode_identifier("ABCDEFGH", "key")

    def test_rejects_non_ascii_names(self):
        with self.assertRaisesRegex(gtatext.GTATextWriteError, "not valid"):
            _identifiers.encode_identifier("\u00e9", "key")

    def test_rejects_unknown_kinds(self):
        with self.assertRaisesRegex(ValueError, "unsupported identifier kind"):
            _identifiers.encode_identifier("AB", "other")

    def test_buffer_sizes_match_the_maximum_lengths(self):
        self.assertEqual(
            _constants.KEY_NAME_BUFFER_SIZE, _constants.MAX_KEY_NAME_LENGTH + 1
        )
        self.assertEqual(
            _constants.TABLE_NAME_BUFFER_SIZE,
            _constants.MAX_TABLE_NAME_LENGTH + 1,
        )

    def test_round_trips_through_validation(self):
        for name in ("A", "AB_1", "A@-", "ABCDEFG"):
            with self.subTest(name=name):
                encoded = _identifiers.encode_identifier(name, "key")
                self.assertEqual(
                    _identifiers.validate_raw_identifier(encoded, "ctx"), name
                )


if __name__ == "__main__":
    unittest.main()
