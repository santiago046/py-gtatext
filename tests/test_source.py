import io
from typing import Any, cast
import unittest

import gtatext
from gtatext import _source as source

PARSE_ERROR = gtatext.GTATextSourceParseError
TAIL = "[DUMMY]\nx\n"


def parse(text: str) -> dict[str, dict[str, str]]:
    return source.parse_file(io.StringIO(text), file_name="test.txt")


def main_entries(text: str) -> dict[str, str]:
    return parse(text + TAIL)["MAIN"]


def parse_error(text: str, chunks=None) -> PARSE_ERROR:
    with unittest.TestCase().assertRaises(PARSE_ERROR) as raised:
        if chunks is None:
            parse(text)
        else:
            source._parse_source(chunks, "test.txt")
    return raised.exception


def location(error: PARSE_ERROR) -> tuple[int, int, int, str]:
    """Return (line, column, length, line text) of an error."""
    assert error.lineno is not None and error.text is not None
    assert error.offset is not None and error.end_offset is not None
    return (
        error.lineno,
        error.offset,
        error.end_offset - error.offset,
        error.text,
    )


class LineEndingTest(unittest.TestCase):
    def test_every_line_ending_is_normalized_to_line_feed(self):
        for text in (
            "[A]\nx\ny\n",
            "[A]\r\nx\r\ny\r\n",
            "[A]\rx\ry\r",
            "[A]\nx\r\ny\r",
        ):
            with self.subTest(text=text):
                self.assertEqual(
                    list(source._iter_lines([text])), ["[A]\n", "x\n", "y\n"]
                )

    def test_a_carriage_return_followed_by_a_line_feed_is_one_ending(self):
        self.assertEqual(list(source._iter_lines(["a\r\nb"])), ["a\n", "b"])
        self.assertEqual(
            list(source._iter_lines(["a\r\rb"])), ["a\n", "\n", "b"]
        )
        self.assertEqual(
            list(source._iter_lines(["a\r\n\r\nb"])), ["a\n", "\n", "b"]
        )

    def test_a_crlf_split_across_chunks_is_still_one_ending(self):
        for chunks in (
            ["a\r", "\nb\n"],
            ["a", "\r", "\n", "b\n"],
            ["a\r\n", "b\n"],
        ):
            with self.subTest(chunks=chunks):
                self.assertEqual(
                    list(source._iter_lines(chunks)), ["a\n", "b\n"]
                )

    def test_a_carriage_return_at_the_end_of_the_input_is_a_line_ending(self):
        self.assertEqual(list(source._iter_lines(["a\r"])), ["a\n"])
        self.assertEqual(list(source._iter_lines(["a\r", ""])), ["a\n"])

    def test_lines_are_joined_across_chunk_boundaries(self):
        self.assertEqual(
            list(source._iter_lines(["", "ab", "cd\nef", "", "gh"])),
            ["abcd\n", "efgh"],
        )

    def test_the_last_line_may_lack_a_line_ending(self):
        self.assertEqual(list(source._iter_lines(["a\nb"])), ["a\n", "b"])

    def test_empty_input_has_no_lines(self):
        self.assertEqual(list(source._iter_lines([])), [])
        self.assertEqual(list(source._iter_lines(["", ""])), [])

    def test_parsing_does_not_depend_on_chunking_or_line_endings(self):
        text = "start\nT\nend\n[A]\nhello\nworld\n[B:T]\nx {c}\ny\n" + TAIL
        expected = parse(text)

        for ending in ("\n", "\r\n", "\r"):
            converted = text.replace("\n", ending)
            for step in (1, 2, 3, 5, 64):
                with self.subTest(ending=repr(ending), step=step):
                    chunks = [
                        converted[index : index + step]
                        for index in range(0, len(converted), step)
                    ]
                    self.assertEqual(
                        source._parse_source(chunks, "test.txt"), expected
                    )

    def test_error_positions_do_not_depend_on_line_endings_or_chunking(self):
        text = "[A]\nok\n[B]\nbad ~x-y~ text\n"
        expected = location(parse_error(text + TAIL))

        for ending in ("\n", "\r\n", "\r"):
            converted = (text + TAIL).replace("\n", ending)
            for step in (1, 2, 7):
                with self.subTest(ending=repr(ending), step=step):
                    chunks = [
                        converted[index : index + step]
                        for index in range(0, len(converted), step)
                    ]
                    self.assertEqual(
                        location(parse_error("", chunks)), expected
                    )
        self.assertEqual(expected, (4, 7, 1, "bad ~x-y~ text"))

    def test_stream_lines_work_for_files_too(self):
        text = "[A]\r\nx\r\n" + TAIL

        self.assertEqual(
            source.parse_file(io.StringIO(text, newline=""), file_name="t"),
            {"MAIN": {"A": "x"}},
        )


class TableListTest(unittest.TestCase):
    def test_declares_tables_that_entries_may_use(self):
        entries = parse("start\nT1\nT2\nend\n[A:T1]\nx\n[B:T2]\ny\n" + TAIL)

        self.assertEqual(
            entries, {"MAIN": {}, "T1": {"A": "x"}, "T2": {"B": "y"}}
        )

    def test_names_are_normalized(self):
        entries = parse("start\nt\nend\n[a:T]\nx\n[b:t]\ny\n" + TAIL)

        self.assertEqual(entries["T"], {"A": "x", "B": "y"})

    def test_names_may_share_a_line_and_be_separated_by_comments(self):
        entries = parse(
            "{c}start{c}T1{c}\nT2 {multi\nline} end\n[A:T1]\nx\n[B:T2]\ny\n"
            + TAIL
        )

        self.assertEqual(sorted(entries), ["MAIN", "T1", "T2"])

    def test_keywords_are_case_sensitive(self):
        error = parse_error("START\nT\nEND\n[A:T]\nx\n" + TAIL)

        self.assertIn("expected '[' or 'start'", error.msg)

    def test_a_list_after_the_first_entry_is_ordinary_text(self):
        self.assertEqual(
            main_entries("[A]\nstart\nT\nend\n"), {"A": "start T end"}
        )

    def test_the_list_must_come_first(self):
        error = parse_error("hello\n[A]\nx\n" + TAIL)

        self.assertEqual(location(error), (1, 1, 1, "hello"))
        self.assertIn("got 'hello'", error.msg)

    def test_end_without_start(self):
        self.assertIn("got 'end'", parse_error("end\n[A]\nx\n" + TAIL).msg)

    def test_an_unclosed_list_points_at_its_start(self):
        error = parse_error("start\nA\n")

        self.assertEqual(location(error), (1, 1, 1, "start"))
        self.assertIn("is not closed with 'end'", error.msg)

    def test_duplicate_names(self):
        error = parse_error("start\nA\na\nend\n[K:A]\nx\n" + TAIL)

        self.assertEqual(location(error)[:2], (3, 1))
        self.assertIn(
            "duplicate table name 'A' (already declared at line 2, column 1)",
            error.msg,
        )

    def test_main_cannot_be_declared(self):
        error = parse_error("start\nmain\nend\n[A]\nx\n" + TAIL)

        self.assertIn("'MAIN' is reserved", error.msg)

    def test_invalid_names(self):
        for name in ("ABCDEFGH", "A.B", "A\u00e9"):
            with self.subTest(name=name):
                error = parse_error(f"start\n{name}\nend\n[K:A]\nx\n" + TAIL)
                self.assertEqual(error.lineno, 2)
                self.assertRegex(error.msg, "^Table name")

    def test_a_declared_table_needs_an_entry(self):
        error = parse_error("start\nT\nend\n[A]\nx\n" + TAIL)

        self.assertEqual(location(error)[:2], (2, 1))
        self.assertIn("table 'T' declared between", error.msg)
        self.assertIn("has no text entries", error.msg)

    def test_entries_need_a_declared_table(self):
        error = parse_error("[K:T]\nx\n" + TAIL)

        self.assertIn("unknown table 'T'", error.msg)
        self.assertIn("(declared tables: MAIN)", error.msg)

    def test_the_declared_tables_are_listed_in_the_error(self):
        error = parse_error("start\nB\nA\nend\n[K:C]\nx\n" + TAIL)

        self.assertIn("(declared tables: A, B, MAIN)", error.msg)

    def test_a_table_may_be_named_start_or_end_only_outside_the_list(self):
        # Inside the list `end` closes it, so it cannot be a table name.
        entries = parse("start\nT\nend\n[A:T]\nstart\n" + TAIL)

        self.assertEqual(entries["T"], {"A": "start"})


class CommentTest(unittest.TestCase):
    def test_comments_may_span_lines(self):
        self.assertEqual(main_entries("[A]\na {x\ny\nz} b\n"), {"A": "a b"})

    def test_a_comment_in_a_word_does_not_split_it(self):
        self.assertEqual(main_entries("[A]\nab{c}cd\n"), {"A": "abcd"})

    def test_a_comment_between_spaces_leaves_one_space(self):
        self.assertEqual(main_entries("[A]\na {c} b\n"), {"A": "a b"})

    def test_comments_may_appear_between_entries_and_at_the_start(self):
        entries = main_entries("{head}\n[A]\nx\n{between}\n[B]\ny {tail}\n")

        self.assertEqual(entries, {"A": "x", "B": "y"})

    def test_a_comment_only_entry_is_empty(self):
        self.assertEqual(
            main_entries("[A]\n{ Empty Entry }\n[B]\nx\n"), {"A": "", "B": "x"}
        )

    def test_comments_cannot_nest(self):
        error = parse_error("[A]\na {x {y} z}\n" + TAIL)

        self.assertEqual(location(error), (2, 6, 1, "a {x {y} z}"))
        self.assertIn("nested comment", error.msg)
        self.assertIn("opened at line 2, column 3", error.msg)

    def test_an_unmatched_closing_brace_is_an_error(self):
        error = parse_error("[A]\na } b\n" + TAIL)

        self.assertEqual(location(error), (2, 3, 1, "a } b"))
        self.assertIn("unmatched comment closing '}'", error.msg)

    def test_an_unclosed_comment_points_at_its_opening(self):
        error = parse_error("[A]\nx\n[B]\na {x\ny\n")

        self.assertEqual(location(error), (4, 3, 1, "a {x"))
        self.assertIn("unclosed comment", error.msg)

    def test_a_brace_in_a_comment_can_be_escaped(self):
        self.assertEqual(main_entries("[A]\na{ \\{ x \\} y }b\n"), {"A": "ab"})

    def test_comments_are_not_allowed_inside_labels_or_tokens(self):
        error = parse_error("[A{c}]\nx\n" + TAIL)
        self.assertIn("comment character '{' is not allowed", error.msg)

        error = parse_error("[A]\n~a{c}b~\n" + TAIL)
        self.assertIn("invalid character '{' in format token", error.msg)

    def test_comments_are_removed_before_whitespace_collapses(self):
        self.assertEqual(
            main_entries("[A]\n  a  {c}  \n  {d}  b \n"), {"A": "a b"}
        )


class EscapeTest(unittest.TestCase):
    def test_a_backslash_escapes_brackets_and_braces(self):
        self.assertEqual(
            main_entries("[A]\n\\[ \\] \\{ \\}\n"), {"A": "[ ] { }"}
        )

    def test_a_backslash_before_anything_else_is_literal(self):
        self.assertEqual(
            main_entries("[A]\na\\b \\ c \\\\\n"),
            {"A": "a\\b \\ c \\\\"},
        )

    def test_a_backslash_before_a_line_break_is_literal(self):
        self.assertEqual(main_entries("[A]\na\\\nb\n"), {"A": "a\\ b"})
        self.assertEqual(
            main_entries("[A]\n\\\n[B]\nx\n"), {"A": "\\", "B": "x"}
        )

    def test_a_backslash_at_the_end_of_the_input_is_literal(self):
        entries = parse("[A]\nx\n[B]\nab\\")

        self.assertEqual(entries, {"MAIN": {"A": "x"}})
        self.assertEqual(
            parse("[A]\nx\n[B]\ny\n[C]\nab\\")["MAIN"], {"A": "x", "B": "y"}
        )

    def test_backslashes_are_read_from_left_to_right(self):
        # `\\[` is a literal backslash followed by an escaped bracket.
        self.assertEqual(main_entries("[A]\n\\\\[\n"), {"A": "\\["})
        self.assertEqual(main_entries("[A]\n\\\\\\[\n"), {"A": "\\\\["})

    def test_an_escaped_bracket_does_not_start_a_label(self):
        self.assertEqual(main_entries("[A]\nx \\[B\\] y\n"), {"A": "x [B] y"})

    def test_an_escaped_brace_does_not_start_a_comment(self):
        self.assertEqual(main_entries("[A]\nx \\{ y\n"), {"A": "x { y"})

    def test_an_unescaped_closing_bracket_or_brace_is_an_error(self):
        for text, message in (
            ("[A]\na ] b\n", "unmatched label closing"),
            ("[A]\na } b\n", "unmatched comment closing"),
        ):
            with self.subTest(text=text):
                self.assertIn(message, parse_error(text + TAIL).msg)

    def test_escapes_work_in_the_last_entry_too(self):
        self.assertEqual(parse("[A]\nx\n[B]\n\\[\n"), {"MAIN": {"A": "x"}})


class LabelTest(unittest.TestCase):
    def test_keys_are_normalized(self):
        self.assertEqual(main_entries("[ab_1]\nx\n"), {"AB_1": "x"})

    def test_whitespace_around_the_key_and_table_is_ignored(self):
        entries = parse("start\nT\nend\n[  a  ]\nx\n[ b : T ]\ny\n" + TAIL)

        self.assertEqual(entries["MAIN"], {"A": "x"})
        self.assertEqual(entries["T"], {"B": "y"})

    def test_text_may_follow_the_label_on_its_line(self):
        self.assertEqual(main_entries("[A] text\n"), {"A": "text"})
        self.assertEqual(main_entries("[A]text\n"), {"A": "text"})

    def test_keys_may_be_one_to_seven_characters(self):
        entries = main_entries("[A]\nx\n[ABCDEFG]\ny\n")

        self.assertEqual(entries, {"A": "x", "ABCDEFG": "y"})

    def test_all_allowed_characters(self):
        self.assertEqual(main_entries("[a_@-9Z]\nx\n"), {"A_@-9Z": "x"})

    def test_invalid_keys(self):
        for label in ("ABCDEFGH", "A.B", "A\u00e9", "A~B"):
            with self.subTest(label=label):
                error = parse_error(f"[{label}]\nx\n" + TAIL)
                self.assertRegex(error.msg, "^Key name")
                self.assertEqual(error.lineno, 1)

    def test_empty_labels(self):
        for label in ("[]", "[   ]", "[:T]"):
            with self.subTest(label=label):
                self.assertIn(
                    "key name is required" if label != "[:T]" else "Key name",
                    parse_error(f"start\nT\nend\n{label}\nx\n" + TAIL).msg,
                )

    def test_more_than_one_colon(self):
        error = parse_error("start\nT\nend\n[A:T:U]\nx\n" + TAIL)

        self.assertIn("too many colons in key definition 'A:T:U'", error.msg)
        self.assertEqual(error.lineno, 4)

    def test_unclosed_label_at_the_end_of_the_input(self):
        error = parse_error("[A")

        self.assertEqual(location(error), (1, 1, 1, "[A"))
        self.assertIn("unclosed '['", error.msg)

    def test_a_label_cannot_span_lines(self):
        for text in ("[A\n]\nx\n", "[A\nx\n"):
            with self.subTest(text=text):
                error = parse_error(text + TAIL)
                self.assertEqual(location(error)[:2], (1, 1))
                self.assertIn("newline inside key definition", error.msg)

    def test_a_label_cannot_contain_an_opening_bracket(self):
        error = parse_error("[A[B]\nx\n" + TAIL)

        self.assertEqual(location(error), (1, 3, 1, "[A[B]"))
        self.assertIn("nested '['", error.msg)

    def test_a_label_cannot_contain_braces(self):
        for char in "{}":
            with self.subTest(char=char):
                error = parse_error(f"[A{char}]\nx\n" + TAIL)
                self.assertIn(
                    f"comment character {char!r} is not allowed", error.msg
                )

    def test_a_label_may_follow_text_on_the_same_line(self):
        self.assertEqual(main_entries("[A]\nx [B]\ny\n"), {"A": "x", "B": "y"})

    def test_text_before_the_first_label_is_an_error(self):
        self.assertIn(
            "expected '[' or 'start'", parse_error("text\n[A]\nx\n").msg
        )


class EntryTextTest(unittest.TestCase):
    def test_whitespace_is_collapsed(self):
        self.assertEqual(
            main_entries("[A]\n  hello   world \n\t again\r\n"),
            {"A": "hello world again"},
        )

    def test_text_spans_lines(self):
        self.assertEqual(main_entries("[A]\na\nb\n\nc\n"), {"A": "a b c"})

    def test_non_ascii_whitespace_is_kept(self):
        self.assertEqual(
            main_entries("[A]\na\u00a0\u00a0b\n"), {"A": "a\u00a0\u00a0b"}
        )

    def test_empty_entries(self):
        self.assertEqual(
            main_entries("[A]\n[B]\nx\n[C]\n   \n"),
            {"A": "", "B": "x", "C": ""},
        )

    def test_format_tokens(self):
        for text in ("~k~", "~r~~w~", "~ w~Stai", "x ~btn_1~ y", "~A1_~"):
            with self.subTest(text=text):
                self.assertEqual(main_entries(f"[A]\n{text}\n"), {"A": text})

    def test_malformed_tokens(self):
        for text, message, column in (
            ("~a", "unclosed format token", 1),
            ("~a\nb~", "unclosed format token", 1),
            ("x ~~ y", "empty format token", 3),
            ("~a-b~", "invalid character '-' in format token", 3),
            ("~a{c}b~", "invalid character '{' in format token", 3),
            ("~a\u00e9~", "invalid character '\u00e9' in format token", 3),
        ):
            with self.subTest(text=text):
                error = parse_error(f"[A]\n{text}\n" + TAIL)
                self.assertEqual(error.msg, message)
                self.assertEqual(error.lineno, 2)
                self.assertEqual(error.offset, column)

    def test_null_characters_are_rejected_with_their_position(self):
        error = parse_error("[A]\nab\0c\n" + TAIL)

        self.assertEqual(location(error), (2, 3, 1, "ab\0c"))
        self.assertEqual(
            error.msg, "null character is not allowed in entry text"
        )

    def test_text_goes_to_the_table_of_its_label(self):
        entries = parse("start\nT\nend\n[A]\nx\n[B:T]\ny\n[C]\nz\n" + TAIL)

        self.assertEqual(entries["MAIN"], {"A": "x", "C": "z"})
        self.assertEqual(entries["T"], {"B": "y"})


class DuplicateKeyTest(unittest.TestCase):
    def test_the_last_definition_in_a_table_wins(self):
        self.assertEqual(
            main_entries("[A]\nold\n[B]\nx\n[A]\nnew\n"),
            {"A": "new", "B": "x"},
        )

    def test_the_replaced_entry_keeps_its_position(self):
        entries = main_entries("[A]\nold\n[B]\nx\n[A]\nnew\n")

        self.assertEqual(list(entries), ["A", "B"])

    def test_keys_are_compared_after_normalization(self):
        self.assertEqual(main_entries("[a]\nold\n[A]\nnew\n"), {"A": "new"})

    def test_an_empty_redefinition_replaces_the_earlier_entry(self):
        self.assertEqual(
            main_entries("[A]\ntext\n[A]\n[B]\nx\n"), {"A": "", "B": "x"}
        )

    def test_the_last_definition_wins_inside_a_named_table(self):
        entries = parse("start\nT\nend\n[A:T]\nold\n[A:T]\nnew\n" + TAIL)

        self.assertEqual(entries["T"], {"A": "new"})

    def test_a_key_in_two_tables_is_an_error(self):
        for text in (
            "start\nT\nend\n[A]\nx\n[A:T]\ny\n",
            "start\nT\nend\n[A:T]\nx\n[A]\ny\n",
            "start\nT\nU\nend\n[A:T]\nx\n[a:U]\ny\n",
        ):
            with self.subTest(text=text):
                error = parse_error(text + TAIL)
                self.assertRegex(
                    error.msg,
                    "duplicate key 'A': already defined in table '.*' at line "
                    "\\d+",
                )

    def test_the_error_points_at_the_second_definition(self):
        error = parse_error("start\nT\nend\n[A]\nx\n[A:T]\ny\n" + TAIL)

        self.assertEqual(location(error)[:2], (6, 1))
        self.assertIn("table 'MAIN' at line 4", error.msg)

    def test_a_redefinition_after_a_conflict_is_still_an_error(
        self,
    ):
        error = parse_error("start\nT\nend\n[A]\nx\n[A:T]\ny\n[A]\nz\n" + TAIL)

        self.assertIn("table 'MAIN'", error.msg)


class LastEntryTest(unittest.TestCase):
    def test_a_source_storing_no_entry_is_an_error(self):
        for text in (
            "",
            "\n  \n",
            "{nothing}\n",
            "start\nend\n",
            "[DUMMY]\nx\n",
            "{nothing}\n[DUMMY]\nx\n",
            "[A]\nhello\n",
        ):
            with self.subTest(text=text):
                self.assertIn("no entries to store", parse_error(text).msg)

    def test_the_last_entry_is_discarded_whatever_its_name(self):
        self.assertEqual(parse("[A]\nx\n[B]\ny\n"), {"MAIN": {"A": "x"}})
        self.assertEqual(parse("[A]\nx\n[DUMMY]\ny\n"), {"MAIN": {"A": "x"}})

    def test_a_dummy_entry_elsewhere_is_an_ordinary_entry(self):
        self.assertEqual(
            parse("[DUMMY]\nx\n[A]\ny\n[B]\nz\n"),
            {"MAIN": {"DUMMY": "x", "A": "y"}},
        )

    def test_the_last_entry_does_not_define_its_key(self):
        entries = parse("start\nT\nend\n[A:T]\nx\n[A]\ny\n")

        self.assertEqual(entries, {"MAIN": {}, "T": {"A": "x"}})

    def test_the_last_entry_may_use_any_declared_table(self):
        entries = parse("start\nT\nend\n[A]\nx\n[B:T]\ny\n[DUMMY:T]\nz\n")

        self.assertEqual(entries, {"MAIN": {"A": "x"}, "T": {"B": "y"}})

    def test_the_last_entry_must_still_use_a_declared_table(self):
        self.assertIn(
            "unknown table 'T'", parse_error("[A]\nx\n[DUMMY:T]\ny\n").msg
        )

    def test_the_last_entry_does_not_fill_its_table(self):
        error = parse_error("start\nT\nend\n[A]\nx\n[B:T]\ny\n")

        self.assertIn("table 'T' declared between", error.msg)
        self.assertIn("has no text entries", error.msg)

    def test_the_last_entry_may_be_empty(self):
        self.assertEqual(parse("[A]\nx\n[B]\n"), {"MAIN": {"A": "x"}})

    def test_the_last_entry_is_still_checked_for_syntax(self):
        for text, message in (
            ("[A]\nx\n[B]\n~y\n", "unclosed format token"),
            ("[A]\nx\n[B]\na ] b\n", "unmatched label closing"),
            ("[A]\nx\n[B]\na {b\n", "unclosed comment"),
            ("[A]\nx\n[B]\na\0b\n", "null character"),
            ("[A]\nx\n[B", "unclosed '['"),
        ):
            with self.subTest(text=text):
                self.assertIn(message, parse_error(text).msg)


class ErrorTest(unittest.TestCase):
    def test_errors_are_syntax_errors_with_a_position(self):
        error = parse_error("[A]\n~a-b~\n" + TAIL)

        self.assertIsInstance(error, SyntaxError)
        self.assertIsInstance(error, gtatext.GTATextParseError)
        self.assertEqual((error.filename, error.lineno), ("test.txt", 2))
        self.assertEqual(
            str(error),
            "invalid character '-' in format token (test.txt, line 2)",
        )

    def test_the_line_text_has_no_line_ending(self):
        self.assertEqual(parse_error("[A]\n~a\n" + TAIL).text, "~a")

    def test_file_names_default_to_the_stream_name(self):
        stream = io.StringIO("[A]\n~a\n" + TAIL)
        stream.name = "named.txt"

        with self.assertRaises(PARSE_ERROR) as raised:
            source.parse_file(stream)

        self.assertEqual(raised.exception.filename, "named.txt")

    def test_file_names_fall_back_to_a_placeholder(self):
        with self.assertRaises(PARSE_ERROR) as raised:
            source.parse_file(io.StringIO("[A]\n~a\n" + TAIL))

        self.assertEqual(raised.exception.filename, "<file>")

    def test_binary_streams_are_rejected(self):
        with self.assertRaises(TypeError):
            source.parse_file(cast(Any, io.BytesIO(b"[A]\n")))


class WriterTest(unittest.TestCase):
    def write(self, tables: dict[str, dict[str, str]]) -> str:
        buffer = io.StringIO()
        source.to_file(tables, buffer)
        return buffer.getvalue()

    def test_layout(self):
        text = self.write({"MAIN": {"A": "x", "B": ""}, "SUB": {"C": "y"}})

        self.assertEqual(
            text,
            "start\nSUB\nend\n\n"
            "[A]\nx\n\n"
            "[B]\n\n{ Empty Entry }\n"
            "[C:SUB]\ny\n\n"
            "[DUMMY]\nTHIS LABEL NEEDS TO BE HERE!!!\n"
            "AS THE LAST LABEL DOES NOT GET COMPILED\n",
        )

    def test_no_table_list_without_subtables(self):
        self.assertTrue(self.write({"MAIN": {"A": "x"}}).startswith("[A]"))

    def test_the_dummy_entry_is_written_last(self):
        text = self.write({"MAIN": {"A": "x"}})

        self.assertEqual(text.splitlines()[-3], "[DUMMY]")
        self.assertEqual(parse(text), {"MAIN": {"A": "x"}})

    def test_names_are_normalized(self):
        text = self.write({"main": {"a": "x"}, "sub": {"b": "y"}})

        self.assertIn("[A]", text)
        self.assertIn("[B:SUB]", text)

    def test_brackets_and_braces_are_escaped_but_backslashes_are_not(self):
        text = self.write({"MAIN": {"A": "a\\b [x] {y} \\[z"}})

        self.assertIn("a\\b \\[x\\] \\{y\\} \\\\[z", text)
        self.assertEqual(parse(text)["MAIN"], {"A": "a\\b [x] {y} \\[z"})

    def test_tokens_round_trip(self):
        text = self.write({"MAIN": {"A": "~k~ ~ w~x"}})

        self.assertEqual(parse(text)["MAIN"], {"A": "~k~ ~ w~x"})

    def test_empty_entries_round_trip_as_empty(self):
        text = self.write({"MAIN": {"A": "x", "B": "", "C": "y"}})

        self.assertEqual(parse(text)["MAIN"], {"A": "x", "B": "", "C": "y"})

    def test_subtables_with_only_empty_entries_round_trip(self):
        text = self.write({"MAIN": {"A": "x"}, "SUB": {"B": ""}})

        self.assertEqual(parse(text), {"MAIN": {"A": "x"}, "SUB": {"B": ""}})

    def test_tables_without_entries_are_not_declared(self):
        text = self.write({"MAIN": {"A": "x"}, "SUB": {}})

        self.assertNotIn("start", text)
        self.assertEqual(parse(text), {"MAIN": {"A": "x"}})

    def test_text_is_written_as_given(self):
        # Whitespace is collapsed when the text is parsed, not when written.
        text = self.write({"MAIN": {"A": "a   b"}})

        self.assertIn("a   b", text)
        self.assertEqual(parse(text)["MAIN"], {"A": "a b"})

    def test_rejects_invalid_input(self):
        cases: list[tuple[Any, str]] = [
            ({"MAIN": {"BAD KEY": "x"}}, "invalid characters"),
            ({"MAIN": {"ABCDEFGH": "x"}}, "exceeds maximum length"),
            ({"MAIN": {"": "x"}}, "cannot be empty"),
            ({"MAIN": {5: "x"}}, "must be str"),
            ({"BAD T": {"A": "x"}}, "invalid characters"),
            ({"MAIN": {"A": 5}}, "text for key 'A' must be str"),
            ({"MAIN": {"A": None}}, "text for key 'A' must be str"),
            ({"MAIN": {"A": "x"}, "main": {"B": "y"}}, "duplicate table name"),
            (
                {"MAIN": {"A": "x"}, "SUB": {"a": "y"}},
                "globally duplicated key 'A' \\(also in 'MAIN'\\)",
            ),
        ]
        for tables, message in cases:
            with (
                self.subTest(tables=tables),
                self.assertRaisesRegex(gtatext.GTATextWriteError, message),
            ):
                self.write(tables)

    def test_text_streams_only(self):
        with self.assertRaises(TypeError):
            source.to_file({"MAIN": {"A": "x"}}, cast(Any, io.BytesIO()))


if __name__ == "__main__":
    unittest.main()
