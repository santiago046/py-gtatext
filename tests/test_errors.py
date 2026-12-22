"""Test the exception types and the error context helper."""

import copy
import pickle
import unittest

from gtatext import errors


def make_errors() -> list[errors.GTATextError]:
    """Return one instance of every exception type."""
    return [
        errors.GTATextError("base"),
        errors.GTATextParseError("parse"),
        errors.GTATextWriteError("write"),
        errors.GTATextAlignmentError(3, 4, "chunk"),
        errors.GTATextSourceParseError("bad", "file.txt", 3, 5, "line", 2),
    ]


def round_trips():
    """Yield each copy function under test."""
    yield "pickle", lambda error: pickle.loads(pickle.dumps(error))
    yield "copy", copy.copy
    yield "deepcopy", copy.deepcopy


class HierarchyTest(unittest.TestCase):
    def test_every_error_derives_from_the_base(self):
        for error in make_errors():
            with self.subTest(error=type(error).__name__):
                self.assertIsInstance(error, errors.GTATextError)

    def test_alignment_errors_are_parse_errors(self):
        self.assertIsInstance(
            errors.GTATextAlignmentError(1, 2), errors.GTATextParseError
        )

    def test_source_errors_are_parse_errors_and_syntax_errors(self):
        error = errors.GTATextSourceParseError("bad", "f", 1, 1, "x")

        self.assertIsInstance(error, errors.GTATextParseError)
        self.assertIsInstance(error, SyntaxError)

    def test_write_errors_are_not_parse_errors(self):
        self.assertNotIsInstance(
            errors.GTATextWriteError("x"), errors.GTATextParseError
        )


class AlignmentErrorTest(unittest.TestCase):
    def test_message_and_attributes(self):
        error = errors.GTATextAlignmentError(6, 4, "chunk size")

        self.assertEqual(str(error), "chunk size: value 6 is not aligned to 4")
        self.assertEqual((error.value, error.alignment), (6, 4))

    def test_context_is_optional(self):
        error = errors.GTATextAlignmentError(6, 4)

        self.assertEqual(str(error), "value 6 is not aligned to 4")


class SourceErrorTest(unittest.TestCase):
    def test_location_attributes(self):
        error = errors.GTATextSourceParseError(
            "bad", "file.txt", 3, 5, "some line", 2
        )

        self.assertEqual(error.msg, "bad")
        self.assertEqual(error.filename, "file.txt")
        self.assertEqual(error.lineno, 3)
        self.assertEqual(error.offset, 5)
        self.assertEqual(error.end_offset, 7)
        self.assertEqual(error.text, "some line")

    def test_length_defaults_to_one_and_is_at_least_one(self):
        for length in (1, 0, -4):
            with self.subTest(length=length):
                error = errors.GTATextSourceParseError(
                    "bad", "f", 1, 4, "x", length
                )

                self.assertEqual((error.offset, error.end_offset), (4, 5))


class CopyTest(unittest.TestCase):
    def test_copies_preserve_type_message_and_arguments(self):
        for name, copier in round_trips():
            for error in make_errors():
                with self.subTest(copier=name, error=type(error).__name__):
                    clone = copier(error)

                    self.assertIs(type(clone), type(error))
                    self.assertEqual(str(clone), str(error))
                    self.assertEqual(clone.args, error.args)

    def test_alignment_attributes_survive(self):
        for name, copier in round_trips():
            with self.subTest(copier=name):
                clone = copier(errors.GTATextAlignmentError(6, 4, "ctx"))

                self.assertEqual((clone.value, clone.alignment), (6, 4))

    def test_source_location_survives(self):
        for name, copier in round_trips():
            with self.subTest(copier=name):
                clone = copier(
                    errors.GTATextSourceParseError(
                        "bad", "f.txt", 3, 5, "ln", 2
                    )
                )

                self.assertEqual(
                    (
                        clone.msg,
                        clone.filename,
                        clone.lineno,
                        clone.offset,
                        clone.end_offset,
                        clone.text,
                    ),
                    ("bad", "f.txt", 3, 5, 7, "ln"),
                )

    def test_context_added_before_copying_survives(self):
        alignment = errors.GTATextAlignmentError(6, 4, "inner")
        source = errors.GTATextSourceParseError("bad", "f", 1, 1, "x")
        for error in (alignment, source):
            with (
                self.assertRaises(type(error)) as raised,
                errors.error_context("outer"),
            ):
                raise error
            for name, copier in round_trips():
                with self.subTest(copier=name, error=type(error).__name__):
                    clone = copier(raised.exception)

                    self.assertEqual(str(clone), str(raised.exception))
                    self.assertIn("outer: ", str(clone))


class ErrorContextTest(unittest.TestCase):
    def test_prefixes_the_message(self):
        with (
            self.assertRaisesRegex(errors.GTATextParseError, "^ctx: boom$"),
            errors.error_context("ctx"),
        ):
            raise errors.GTATextParseError("boom")

    def test_nested_prefixes_run_from_outermost_to_innermost(self):
        with (
            self.assertRaises(errors.GTATextParseError) as raised,
            errors.error_context("outer"),
            errors.error_context("middle"),
            errors.error_context("inner"),
        ):
            raise errors.GTATextParseError("boom")

        self.assertEqual(str(raised.exception), "outer: middle: inner: boom")

    def test_the_same_exception_object_is_reraised(self):
        original = errors.GTATextWriteError("boom")

        with (
            self.assertRaises(errors.GTATextWriteError) as raised,
            errors.error_context("ctx"),
        ):
            raise original

        self.assertIs(raised.exception, original)

    def test_only_the_requested_types_are_annotated(self):
        with (
            self.assertRaisesRegex(errors.GTATextWriteError, "^boom$"),
            errors.error_context("ctx", errors.GTATextParseError),
        ):
            raise errors.GTATextWriteError("boom")

    def test_subclasses_of_the_requested_types_are_annotated(self):
        with (
            self.assertRaisesRegex(
                errors.GTATextAlignmentError,
                "^ctx: value 3 is not aligned to 4$",
            ),
            errors.error_context("ctx", errors.GTATextParseError),
        ):
            raise errors.GTATextAlignmentError(3, 4)

    def test_every_library_error_is_annotated_by_default(self):
        for error in make_errors():
            with self.subTest(error=type(error).__name__):
                with (
                    self.assertRaises(type(error)) as raised,
                    errors.error_context("ctx"),
                ):
                    raise error

                self.assertIn("ctx: ", str(raised.exception))

    def test_foreign_exceptions_pass_through(self):
        with (
            self.assertRaisesRegex(ValueError, "^boom$"),
            errors.error_context("ctx"),
        ):
            raise ValueError("boom")

    def test_an_error_without_arguments_receives_the_prefix(self):
        with (
            self.assertRaises(errors.GTATextError) as raised,
            errors.error_context("ctx"),
        ):
            raise errors.GTATextError()

        self.assertEqual(str(raised.exception), "ctx")

    def test_extra_arguments_are_kept(self):
        with (
            self.assertRaises(errors.GTATextError) as raised,
            errors.error_context("ctx"),
        ):
            raise errors.GTATextError("boom", 7)

        self.assertEqual(raised.exception.args, ("ctx: boom", 7))

    def test_source_errors_are_prefixed_through_msg(self):
        with (
            self.assertRaises(errors.GTATextSourceParseError) as raised,
            errors.error_context("outer"),
            errors.error_context("inner"),
        ):
            raise errors.GTATextSourceParseError("bad", "f.txt", 2, 3, "text")

        error = raised.exception
        self.assertEqual(error.msg, "outer: inner: bad")
        self.assertEqual(
            (error.filename, error.lineno, error.offset), ("f.txt", 2, 3)
        )

    def test_no_prefix_is_added_without_an_error(self):
        with errors.error_context("ctx"):
            pass


if __name__ == "__main__":
    unittest.main()
