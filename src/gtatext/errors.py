# SPDX-License-Identifier: MIT

"""Define exceptions raised by the GTA text library."""

from collections.abc import Generator
import contextlib
from typing import Any

__all__ = (
    "GTATextAlignmentError",
    "GTATextError",
    "GTATextParseError",
    "GTATextSourceParseError",
    "GTATextWriteError",
    "error_context",
)


class GTATextError(Exception):
    """Represent the base exception for all GTA text library errors."""


class GTATextParseError(GTATextError):
    """Represent a malformed or inconsistent GTA text file."""


class GTATextAlignmentError(GTATextParseError):
    """Represent a size or offset that violates its required alignment.

    Attributes:
        value: Offending size or offset in bytes.
        alignment: Required alignment multiple in bytes.
    """

    value: int
    alignment: int

    def __init__(self, value: int, alignment: int, context: str = "") -> None:
        """Initialize the error with the offending value and its alignment.

        Args:
            value: Offending size or offset in bytes.
            alignment: Required alignment multiple in bytes.
            context: Optional descriptive context to prepend to the message.
        """
        prefix = f"{context}: " if context else ""
        super().__init__(f"{prefix}value {value} is not aligned to {alignment}")
        self.value = value
        self.alignment = alignment

    def __reduce__(self) -> tuple[Any, ...]:
        """Support pickling, keeping the message and added context."""
        return (
            _restore_alignment_error,
            (type(self), self.args, self.value, self.alignment),
        )


class GTATextWriteError(GTATextError):
    """Represent data that cannot be serialized to the GTA text format."""


class GTATextSourceParseError(GTATextParseError, SyntaxError):
    """Represent an error raised when GTA Text Source syntax is malformed."""

    def __init__(
        self,
        message: str,
        filename: str,
        line: int,
        column: int,
        line_text: str,
        length: int = 1,
    ) -> None:
        """Initialize the error with its message and source location.

        Args:
            message: Description of the problem.
            filename: Name of the source file.
            line: 1-based line number of the problem.
            column: 1-based column number of the problem.
            line_text: Full text of the offending line.
            length: Span length of the offending token.
        """
        end_column = column + max(length, 1)
        super().__init__(
            message, (filename, line, column, line_text, line, end_column)
        )

    def __reduce__(self) -> tuple[Any, ...]:
        """Support pickling, keeping the message and added context."""
        if self.end_offset is None or self.offset is None:
            length = 1
        else:
            length = self.end_offset - self.offset
        return (
            type(self),
            (
                self.msg,
                self.filename,
                self.lineno,
                self.offset,
                self.text,
                length,
            ),
        )


def _restore_alignment_error(
    error_type: type[GTATextAlignmentError],
    args: tuple[Any, ...],
    value: int,
    alignment: int,
) -> GTATextAlignmentError:
    """Rebuild an alignment error without calling its constructor."""
    error = error_type.__new__(error_type, *args)
    error.args = args
    error.value = value
    error.alignment = alignment
    return error


@contextlib.contextmanager
def error_context(
    prefix: str,
    *exc_types: type[GTATextError],
) -> Generator[None]:
    """Prepend a context prefix to errors raised inside the `with` block.

    Matching exceptions are re-raised with `prefix` and a colon added to
    their message. Nested blocks order the prefixes from the outermost to
    the innermost.

    Args:
        prefix: Context text to prepend.
        *exc_types: Exception types to annotate. Defaults to `GTATextError`.
    """
    target = exc_types or (GTATextError,)
    try:
        yield
    except target as error:
        if isinstance(error, SyntaxError):
            error.msg = f"{prefix}: {error.msg}"
        elif error.args:
            error.args = (f"{prefix}: {error.args[0]}", *error.args[1:])
        else:
            error.args = (prefix,)
        raise
