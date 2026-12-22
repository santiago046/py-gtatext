import contextlib
import io
import pathlib
import struct
import tempfile
import unittest

import gtatext
from gtatext import cli

BREAK_FLAG = 0x8000
SOURCE_TEXT = "[HELLO]\nhello ~k~ world\n\n[DUMMY]\nx\n"
JAPANESE_SOURCE_TEXT = "[HELLO]\nようこそ Liberty 一ー\n\n[DUMMY]\nx\n"


def read_units(data: bytes) -> tuple[int, ...]:
    """Return the 16-bit units of the first TDAT chunk."""
    start = data.index(b"TDAT")
    (size,) = struct.unpack_from("<I", data, start + 4)
    return struct.unpack_from(f"<{size // 2}H", data, start + 8)


class CliTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = pathlib.Path(directory.name)

    def run_cli(self, *arguments: object) -> tuple[int, str]:
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = cli.main([str(argument) for argument in arguments])
        return code, stderr.getvalue()

    def write_text(self, name: str, text: str) -> pathlib.Path:
        path = self.directory / name
        path.write_text(text, encoding="utf-8")
        return path

    def test_round_trip_with_default_output_names(self):
        source = self.write_text("input.txt", SOURCE_TEXT)

        self.assertEqual(self.run_cli("txt2gxt", source), (0, ""))
        binary = self.directory / "input.gxt"
        self.assertTrue(binary.is_file())

        source.unlink()
        self.assertEqual(self.run_cli("gxt2txt", binary), (0, ""))
        self.assertIn("hello ~k~ world", source.read_text(encoding="utf-8"))

    def test_refuses_to_overwrite_without_force(self):
        source = self.write_text("input.txt", SOURCE_TEXT)
        existing = self.write_text("input.gxt", "keep")

        code, message = self.run_cli("txt2gxt", source)

        self.assertEqual(code, 1)
        self.assertIn("already exists", message)
        self.assertEqual(existing.read_text(encoding="utf-8"), "keep")
        self.assertEqual(self.run_cli("txt2gxt", "-f", source)[0], 0)
        self.assertTrue(existing.read_bytes().startswith(b"TKEY"))

    def test_rejects_identical_input_and_output(self):
        source = self.write_text("input.txt", SOURCE_TEXT)

        code, message = self.run_cli("txt2gxt", "-f", source, source)

        self.assertEqual(code, 1)
        self.assertIn("same file", message)

    def test_identical_paths_are_reported_before_the_overwrite_check(self):
        source = self.write_text("input.txt", SOURCE_TEXT)

        code, message = self.run_cli("txt2gxt", source, source)

        self.assertEqual(code, 1)
        self.assertIn("same file", message)
        self.assertNotIn("already exists", message)

    def test_missing_input(self):
        code, message = self.run_cli("txt2gxt", self.directory / "none.txt")

        self.assertEqual(code, 1)
        self.assertIn("does not exist", message)

    def test_parse_errors_are_reported_with_a_position(self):
        source = self.write_text("bad.txt", "[A]\n~a-b~\n[DUMMY]\nx\n")

        code, message = self.run_cli("txt2gxt", source)

        self.assertEqual(code, 1)
        self.assertIn("invalid character '-' in format token", message)
        self.assertIn("line 2", message)

    def test_unmapped_characters_are_reported(self):
        source = self.write_text("input.txt", "[A]\ncafé\n[DUMMY]\nx\n")

        code, message = self.run_cli("txt2gxt", source)

        self.assertEqual(code, 1)
        self.assertIn("unmapped character 'é'", message)
        self.assertFalse((self.directory / "input.gxt").exists())

    def test_builtin_charmap(self):
        source = self.write_text("input.txt", "[A]\ncafé\n[DUMMY]\nx\n")

        self.assertEqual(self.run_cli("txt2gxt", "-c", "lcs-psp", source)[0], 0)

    def test_empty_charmap_is_rejected(self):
        source = self.write_text("input.txt", SOURCE_TEXT)

        code, message = self.run_cli("txt2gxt", "-c", "", source)

        self.assertEqual(code, 1)
        self.assertIn("unknown charmap ''", message)
        self.assertFalse((self.directory / "input.gxt").exists())

    def test_unknown_charmap_suggests_the_file_prefix(self):
        source = self.write_text("input.txt", SOURCE_TEXT)

        code, message = self.run_cli("txt2gxt", "-c", "nope", source)

        self.assertEqual(code, 1)
        self.assertIn("unknown charmap 'nope'", message)
        self.assertIn("file:PATH", message)

    def test_file_prefix_matches_the_builtin_map(self):
        source = self.write_text("input.txt", JAPANESE_SOURCE_TEXT)
        builtin_path = (
            pathlib.Path(cli.__file__).parent
            / "builtin_maps"
            / "lcs-psp-jp.toml"
        )
        from_name = self.directory / "from_name.gxt"
        from_file = self.directory / "from_file.gxt"

        self.assertEqual(
            self.run_cli("txt2gxt", "-c", "lcs-psp-jp", source, from_name)[0],
            0,
        )
        self.assertEqual(
            self.run_cli(
                "txt2gxt", "-c", f"file:{builtin_path}", source, from_file
            )[0],
            0,
        )
        self.assertEqual(from_name.read_bytes(), from_file.read_bytes())

    def test_file_prefix_errors(self):
        source = self.write_text("input.txt", SOURCE_TEXT)

        code, message = self.run_cli("txt2gxt", "-c", "file:", source)
        self.assertEqual(code, 1)
        self.assertIn("must be followed by a path", message)

        code, message = self.run_cli(
            "txt2gxt", "-c", "file:missing.toml", source
        )
        self.assertEqual(code, 1)
        self.assertIn("does not exist", message)

    def test_japanese_break_flags_end_up_in_the_binary(self):
        source = self.write_text("input.txt", JAPANESE_SOURCE_TEXT)
        output = self.directory / "japanese.gxt"

        self.assertEqual(
            self.run_cli("txt2gxt", "-c", "lcs-psp-jp", source, output)[0], 0
        )
        units = read_units(output.read_bytes())

        self.assertEqual(units[:4], (0x80D9, 0x8097, 0x80A4, 0x80AE))
        self.assertEqual(units[-3:-1], (0x0135, 0x0134))
        self.assertEqual(units[-1], 0)

    def test_japanese_round_trip_through_the_binary(self):
        source = self.write_text("input.txt", JAPANESE_SOURCE_TEXT)
        binary = self.directory / "japanese.gxt"
        restored = self.directory / "restored.txt"

        self.run_cli("txt2gxt", "-c", "lcs-psp-jp", source, binary)
        self.assertEqual(
            self.run_cli("gxt2txt", "-c", "lcs-psp-jp", binary, restored)[0], 0
        )

        self.assertIn(
            "ようこそ Liberty 一ー",
            restored.read_text(encoding="utf-8"),
        )

    def test_charmap_file_with_a_byte_order_mark(self):
        source = self.write_text("input.txt", "[A]\nAB\n[DUMMY]\nx\n")
        charmap = self.directory / "map.toml"
        charmap.write_bytes(
            b'\xef\xbb\xbf[charmap]\n"0x41" = "A"\n"0x42" = "B"\n'
        )

        self.assertEqual(
            self.run_cli("txt2gxt", "-c", f"file:{charmap}", source)[0], 0
        )


class ConversionFailureTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = pathlib.Path(directory.name)

    def run_cli(self, *arguments: object) -> tuple[int, str]:
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = cli.main([str(argument) for argument in arguments])
        return code, stderr.getvalue()

    def test_a_directory_is_not_accepted_as_input(self):
        code, message = self.run_cli("txt2gxt", self.directory)

        self.assertEqual(code, 1)
        self.assertIn("is not a regular file", message)

    def test_a_directory_is_not_accepted_as_output(self):
        source = self.directory / "input.txt"
        source.write_text("[A]\nx\n[DUMMY]\nx\n", encoding="utf-8")
        target = self.directory / "folder"
        target.mkdir()

        code, message = self.run_cli("txt2gxt", "-f", source, target)

        self.assertEqual(code, 1)
        self.assertIn("exists and is not a regular file", message)

    def test_a_failed_text_conversion_keeps_the_existing_output(self):
        source = self.directory / "bad.txt"
        source.write_text("[A]\n~a-b~\n[DUMMY]\nx\n", encoding="utf-8")
        target = self.directory / "bad.gxt"
        target.write_bytes(b"keep")

        code, message = self.run_cli("txt2gxt", "-f", source)

        self.assertEqual(code, 1)
        self.assertIn("error", message)
        self.assertEqual(target.read_bytes(), b"keep")

    def test_a_failed_write_conversion_keeps_the_existing_output(self):
        source = self.directory / "input.txt"
        source.write_text("[A]\ncafé\n[DUMMY]\nx\n", encoding="utf-8")
        target = self.directory / "input.gxt"
        target.write_bytes(b"keep")

        code, message = self.run_cli("txt2gxt", "-f", source)

        self.assertEqual(code, 1)
        self.assertIn("error", message)
        self.assertEqual(target.read_bytes(), b"keep")

    def test_a_failed_binary_conversion_keeps_the_existing_output(self):
        binary = self.directory / "broken.gxt"
        binary.write_bytes(b"TKEY\x05\x00\x00\x00abcde")
        target = self.directory / "broken.txt"
        target.write_text("keep", encoding="utf-8")

        code, message = self.run_cli("gxt2txt", "-f", binary)

        self.assertEqual(code, 1)
        self.assertIn("error", message)
        self.assertEqual(target.read_text(encoding="utf-8"), "keep")

    def test_a_failed_conversion_creates_no_output(self):
        binary = self.directory / "broken.gxt"
        binary.write_bytes(b"not a gxt")

        code, message = self.run_cli("gxt2txt", binary)

        self.assertEqual(code, 1)
        self.assertIn("error", message)
        self.assertFalse((self.directory / "broken.txt").exists())

    def test_errors_are_one_line_prefixed_with_the_program_name(self):
        code, message = self.run_cli("txt2gxt", self.directory / "none.txt")

        self.assertEqual(code, 1)
        self.assertEqual(message.count("\n"), 1)
        self.assertTrue(message.startswith(f"{cli.PROG_NAME}: error: "))

    def test_usage_errors_do_not_escape_as_exceptions(self):
        stderr = io.StringIO()
        with (
            contextlib.redirect_stderr(stderr),
            self.assertRaises(SystemExit) as raised,
        ):
            cli.main(["bogus"])

        self.assertEqual(raised.exception.code, 2)
        self.assertIn("usage", stderr.getvalue().lower())


class BuiltinCharmapTest(unittest.TestCase):
    def test_builtin_names(self):
        self.assertEqual(cli.builtin_names(), ["lcs-psp", "lcs-psp-jp"])

    def test_unknown_name_points_to_the_file_prefix(self):
        with self.assertRaisesRegex(ValueError, "built-in: lcs-psp.*file:PATH"):
            cli.load_builtin("lcspsp")

    def test_names_cannot_escape_the_builtin_directory(self):
        with self.assertRaises(ValueError):
            cli.load_builtin("../cli")

    def test_western_map_has_no_flags(self):
        charmap = cli.load_builtin("lcs-psp")

        self.assertLess(max(charmap.code_to_char), 0x100)
        self.assertEqual(charmap.char_to_code["é"], 0xA9)

    def test_japanese_map_flags_kana_but_not_latin_or_marks(self):
        charmap = cli.load_builtin("lcs-psp-jp")
        codes = charmap.char_to_code

        self.assertEqual(codes["あ"], 0x93 | BREAK_FLAG)
        for plain, expected in (
            ("A", 0x41),
            (" ", 0x20),
            ("ー", 0x134),
            ("一", 0x135),
            ("…", 0x85),
            ("©", 0x80),
            ("✖", 0x81),
        ):
            with self.subTest(char=plain):
                self.assertEqual(codes[plain], expected)
        for flagged in ("、", "。", "」", "ん", "ン"):
            with self.subTest(char=flagged):
                self.assertTrue(codes[flagged] & BREAK_FLAG)

    def test_japanese_text_round_trips_through_the_map(self):
        charmap = cli.load_builtin("lcs-psp-jp")
        text = gtatext.GTAText(
            {"MAIN": gtatext.GTATextTable({"A": "ようこそ Liberty City へ!"})}
        )
        stream = io.BytesIO()
        text.to_file(stream, charmap)
        stream.seek(0)

        back = gtatext.GTAText.from_file(stream, charmap)

        self.assertEqual(dict(back["MAIN"]), dict(text["MAIN"]))


if __name__ == "__main__":
    unittest.main()
