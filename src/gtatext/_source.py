# SPDX-License-Identifier: MIT

r"""Parse and serialize the GTA Text Source format.

GTA Text Source is a plain-text representation of GXT text tables. A source
file holds an optional table list followed by entries:

    start
    TABLE1
    end

    [KEY]
    Text of an entry in the MAIN table.

    [KEY2:TABLE1]
    Text of an entry in TABLE1.

Syntax rules:
- The optional table list comes first and declares every table other than
  the implicit MAIN table.
- {...} is a comment. Comments may span lines but cannot nest, and a
  comment in the middle of a word does not split it.
- A backslash escapes only curly braces and square brackets. An escaped
  character is literal in text and does not affect comment or label parsing.
  Before any other character, including a line break, a backslash is a
  literal backslash, because the original sources use it as a glyph. A
  literal backslash before a bracket or brace is written as a backslash
  followed by the escaped character: `\\[` reads as `\[`, and the writer
  produces it that way.
- An unescaped [ starts the next entry label wherever it occurs between
  entries. An unescaped ] is invalid in entry text. Literal square brackets
  must be escaped.
- ~...~ is a format token. Its body holds only ASCII letters, digits,
  underscores, and spaces. A space occurs in LCS ITALIAN.GXT because the
  original compiler does not validate token characters. Any other
  character inside a token (including line breaks, comments, escapes, and
  brackets) is an error, as are empty and unclosed tokens.
- Whitespace in entry text, including inside format tokens, is collapsed:
  each run of ASCII whitespace becomes one space, and leading and trailing
  whitespace is removed. Comments are removed before collapsing, so a
  comment between two spaces leaves one space.
- Table and key names have at most 7 characters from A-Z, a-z, 0-9, _, @,
  and -. They are normalized to upper case.
- Entry text cannot contain null characters.
- A key defined again in the same table replaces the earlier entry, like
  reassigning a shell variable. A key defined in two different tables is an
  error, because key names are unique across all tables. An empty entry is
  an empty string, like any other declared entry.
- The last entry is always discarded, whatever its name. It is not stored,
  its key does not count as defined, and it does not count as an entry of
  its table. Its text is still parsed. A source that stores no entry,
  such as an empty file, is an error. The writer appends a DUMMY entry.

The parser and GTATextTable share one whitespace rule, so inserting parsed
entries into a GTATextTable does not change them again. Converting source
text is not lossless for text containing repeated whitespace.
"""

from collections.abc import Iterable, Iterator, Mapping
import dataclasses
import re
from typing import Any, Final, TextIO

from gtatext import _constants
from gtatext import _helpers
from gtatext import _identifiers
from gtatext import errors

__all__ = (
    "parse_file",
    "to_file",
)

COMMENT_OPENING: Final = "{"
COMMENT_CLOSING: Final = "}"

LABEL_OPENING: Final = "["
LABEL_CLOSING: Final = "]"
LABEL_TABLE_SEPARATOR: Final = ":"

TABLE_LIST_OPENING: Final = "start"
TABLE_LIST_CLOSING: Final = "end"

_COMMENT_CHARS: Final = COMMENT_OPENING + COMMENT_CLOSING
_LABEL_CHARS: Final = LABEL_OPENING + LABEL_CLOSING

ESCAPE_CHAR: Final = "\\"
# A backslash escapes only these characters. Before any other character it
# is a literal backslash, because the original sources use it as a glyph.
ESCAPABLE_CHARS: Final = _COMMENT_CHARS + _LABEL_CHARS
STRUCTURAL_CHARS: Final = (
    _COMMENT_CHARS + _LABEL_CHARS + _constants.TOKEN_MARKER + ESCAPE_CHAR
)

ESCAPE_TRANSLATION: Final[dict[int, str]] = str.maketrans(
    {char: f"{ESCAPE_CHAR}{char}" for char in ESCAPABLE_CHARS}
)

TEXT_RUN: Final = re.compile(rf"[^\s{re.escape(STRUCTURAL_CHARS)}]+")
IDENTIFIER_RUN: Final = re.compile(
    rf"[^\s{re.escape(_COMMENT_CHARS + _LABEL_CHARS)}]+"
)
TOKEN_BODY: Final = re.compile(
    rf"[{re.escape(''.join(sorted(_constants.ALLOWED_TOKEN_CHARS)))}]*"
)

LABEL_BODY: Final = re.compile(
    rf"[^{re.escape(_COMMENT_CHARS + _LABEL_CHARS)}\r\n]*"
)
_NO_ENTRIES_MESSAGE: Final = (
    "source has no entries to store, because the last entry is discarded"
)
_CARRIAGE_RETURN_RUN: Final = re.compile(r"\r\n?")
_LINE_PATTERN: Final = re.compile(r"[^\r\n]*(?:\r\n|\r|\n)")


@dataclasses.dataclass(slots=True, frozen=True)
class Position:
    """Represent a 1-based line and column location in the source text.

    Attributes:
        line: The line number.
        column: The column number.
        line_text: Text of the line, including its line ending if any.
    """

    line: int
    column: int
    line_text: str


def _iter_lines(chunks: Iterable[str]) -> Iterator[str]:
    """Yield lines whose line endings are all normalized to LF."""
    buffer = ""
    for chunk in chunks:
        if not chunk:
            continue
        buffer += chunk

        pos = 0
        limit = len(buffer) - 1 if buffer.endswith("\r") else len(buffer)
        while pos < limit:
            match = _LINE_PATTERN.match(buffer, pos)
            if match is None or match.end() > limit:
                break
            line = match.group()
            if "\r" in line:
                line = _CARRIAGE_RETURN_RUN.sub("\n", line)
            yield line
            pos = match.end()

        buffer = buffer[pos:]

    if buffer:
        yield (
            _CARRIAGE_RETURN_RUN.sub("\n", buffer) if "\r" in buffer else buffer
        )


class SourceCursor:
    """Walk through source lines, tracking the current line and column.

    Only the current line is kept in memory. Line endings (LF, CRLF, and CR)
    are normalized to LF, so line numbers and the line text of errors agree
    with each other.

    Args:
        lines: The source lines to walk.
        file_name: Name of the source file, used in error messages.

    Attributes:
        file_name: Name of the source file.
    """

    __slots__ = (
        "_column",
        "_index",
        "_line",
        "_line_text",
        "_lines",
        "file_name",
    )

    def __init__(
        self, lines: Iterable[str], file_name: str = "<string>"
    ) -> None:
        self.file_name = file_name
        self._lines = _iter_lines(lines)
        self._line_text = next(self._lines, "")
        self._index = 0
        self._line = 1
        self._column = 1

    def mark(self) -> Position:
        """Return the current position."""
        return Position(self._line, self._column, self._line_text)

    def eof(self) -> bool:
        """Return whether the cursor is at the end of the source."""
        return self._index >= len(self._line_text)

    def peek(self) -> str:
        """Return the next character without advancing the cursor."""
        return self._line_text[self._index : self._index + 1]

    def advance(self) -> None:
        """Consume the next character."""
        if self._index < len(self._line_text):
            self._index += 1
            self._column += 1
            if self._index >= len(self._line_text):
                self._load_next_line()

    def read_run(self, pattern: re.Pattern[str]) -> str:
        """Consume and return text matching a pattern within the line.

        Args:
            pattern: Compiled pattern, matched at the cursor.

        Returns:
            The matched text, or an empty string if the pattern does not match.
        """
        regex_match = pattern.match(self._line_text, self._index)
        if not regex_match:
            return ""

        run = regex_match.group()
        length = len(run)
        self._index += length
        self._column += length
        if self._index >= len(self._line_text):
            self._load_next_line()
        return run

    def read_escape(self) -> str:
        """Consume a backslash and return the literal text it stands for.

        Before a character in `ESCAPABLE_CHARS`, consume both and return that
        character. In any other position, including before a line break or at
        the end of the input, consume only the backslash and return it.

        Returns:
            The escaped character, or a literal backslash.
        """
        self.advance()
        char = self.peek()

        if char and char in ESCAPABLE_CHARS:
            self.advance()
            return char

        return ESCAPE_CHAR

    def skip_ignored_source(self) -> None:
        """Skip whitespace runs and comments."""
        while char := self.peek():
            if char.isspace():
                self.advance()
            elif not self.try_skip_comment():
                break

    def try_skip_comment(self) -> bool:
        """Skip a comment if one starts at the cursor.

        Returns:
            True if a comment was skipped, False otherwise.

        Raises:
            errors.GTATextSourceParseError: If an unmatched comment closing
                delimiter or a malformed comment is found.
        """
        char = self.peek()
        if char == COMMENT_OPENING:
            self._skip_comment()
            return True

        if char == COMMENT_CLOSING:
            raise self.error(
                f"unmatched comment closing {COMMENT_CLOSING!r}: "
                f"no comment is open"
            )

        return False

    def error(
        self,
        message: str,
        position: Position | None = None,
        length: int = 1,
    ) -> errors.GTATextSourceParseError:
        """Return a parse error located at a position.

        Args:
            message: Description of the problem.
            position: Location of the problem. Defaults to the current position.
            length: Span length of the offending text.

        Returns:
            The error, ready to be raised.
        """
        if position is None:
            position = self.mark()

        return errors.GTATextSourceParseError(
            message,
            self.file_name,
            position.line,
            position.column,
            position.line_text.removesuffix("\n"),
            length,
        )

    def _load_next_line(self) -> None:
        """Move to the next line once the current line is fully consumed."""
        if self._line_text.endswith("\n"):
            self._line += 1
            self._column = 1
            self._index = 0
            self._line_text = next(self._lines, "")

    def _skip_comment(self) -> None:
        start_position = self.mark()
        self.advance()

        while not self.eof():
            char = self.peek()
            if char == ESCAPE_CHAR:
                self.read_escape()
            elif char == COMMENT_OPENING:
                raise self.error(
                    f"nested comment: {COMMENT_OPENING!r} found inside "
                    f"the comment opened at line {start_position.line}, "
                    f"column {start_position.column}"
                )
            elif char == COMMENT_CLOSING:
                self.advance()
                return
            else:
                self.advance()

        raise self.error(
            f"unclosed comment: {COMMENT_OPENING!r} has no matching "
            f"{COMMENT_CLOSING!r} before end of file",
            start_position,
        )


def parse_file(
    file_obj: TextIO,
    *,
    file_name: str | None = None,
) -> dict[str, dict[str, str]]:
    """Parse GTA Text Source syntax from a text stream.

    Args:
        file_obj: Text stream to read.
        file_name: Name used in error messages. Defaults to the name of
            `file_obj`.

    Returns:
        A mapping of table names to mappings of key names to entry text with
        collapsed whitespace. The last definition of a key wins within a table.
        The last entry is not included.

    Raises:
        TypeError: If `file_obj` is a binary stream.
        errors.GTATextSourceParseError: If the syntax is malformed, a key is
            defined in two different tables, or no entry is left after the last
            one is discarded.
    """
    _helpers.require_text_stream(file_obj)
    return _parse_source(
        file_obj,
        file_name or str(getattr(file_obj, "name", "<file>")),
    )


def to_file(
    entries: Mapping[str, Mapping[str, str]],
    file_obj: TextIO,
) -> None:
    """Write table entries to a text stream in the GTA Text Source format.

    Tables other than `MAIN` are declared in a table list only if they have
    entries. An empty entry is written as a comment marker. A `DUMMY` entry is
    always appended last, because the reader discards the last entry.

    Args:
        entries: Mapping of table names to mappings of key names to text.
        file_obj: Text stream to write.

    Raises:
        TypeError: If `file_obj` is a binary stream.
        errors.GTATextWriteError: If a table or key name is invalid or
            duplicated, or a value is not a string.
    """
    _helpers.require_text_stream(file_obj)
    tables_to_write: dict[str, dict[str, str]] = {}
    owner_by_key: dict[str, str] = {}

    for raw_table_name, table_entries in entries.items():
        table_name = _normalize_write_name(raw_table_name, "table")

        if table_name in tables_to_write:
            raise errors.GTATextWriteError(
                f"duplicate table name {table_name!r}"
            )

        normalized_entries: dict[str, str] = {}
        for raw_key, text in table_entries.items():
            key = _normalize_write_name(raw_key, "key")

            existing_owner = owner_by_key.get(key)
            if existing_owner is not None:
                raise errors.GTATextWriteError(
                    f"globally duplicated key {key!r} "
                    f"(also in {existing_owner!r})"
                )
            if not isinstance(text, str):
                raise errors.GTATextWriteError(
                    f"text for key {key!r} must be str"
                )

            owner_by_key[key] = table_name
            normalized_entries[key] = text

        tables_to_write[table_name] = normalized_entries

    table_names = [
        table_name
        for table_name, table_entries in tables_to_write.items()
        if table_name != _constants.MAIN_TABLE_NAME and table_entries
    ]

    if table_names:
        file_obj.write(
            f"{TABLE_LIST_OPENING}\n"
            f"{'\n'.join(table_names)}\n"
            f"{TABLE_LIST_CLOSING}\n\n"
        )

    for table_name, table_entries in tables_to_write.items():
        table_suffix = (
            f"{LABEL_TABLE_SEPARATOR}{table_name}"
            if table_name != _constants.MAIN_TABLE_NAME
            else ""
        )
        for key_name, text in table_entries.items():
            label_text = f"{key_name}{table_suffix}"
            file_obj.write(f"{LABEL_OPENING}{label_text}{LABEL_CLOSING}\n")
            if text:
                file_obj.write(f"{text.translate(ESCAPE_TRANSLATION)}\n\n")
            else:
                file_obj.write("\n{ Empty Entry }\n")

    file_obj.write(
        f"{LABEL_OPENING}{_constants.DUMMY_ENTRY_KEY}"
        f"{LABEL_CLOSING}\n"
        f"{_constants.DUMMY_ENTRY_TEXT}\n"
    )


def _normalize_write_name(name: Any, kind: str) -> str:
    try:
        return _identifiers.normalize_identifier(name, kind)
    except (TypeError, ValueError) as error:
        raise errors.GTATextWriteError(str(error)) from error


def _parse_source(
    lines: Iterable[str],
    file_name: str = "<string>",
) -> dict[str, dict[str, str]]:
    """Parse source lines into a mapping of table names to entries."""
    cursor = SourceCursor(lines, file_name)
    entries: dict[str, dict[str, str]] = {_constants.MAIN_TABLE_NAME: {}}

    cursor.skip_ignored_source()
    if cursor.eof():
        raise cursor.error(_NO_ENTRIES_MESSAGE)

    table_positions = _read_table_list(cursor, entries)
    tables_with_entries = _read_entries(cursor, entries)
    for table_name, table_position in table_positions.items():
        if table_name not in tables_with_entries:
            raise cursor.error(
                f"table {table_name!r} declared between "
                f"{TABLE_LIST_OPENING!r} and "
                f"{TABLE_LIST_CLOSING!r} "
                "has no text entries",
                table_position,
            )
    if not tables_with_entries:
        raise cursor.error(_NO_ENTRIES_MESSAGE)

    return entries


def _read_table_list(
    cursor: SourceCursor, entries: dict[str, dict[str, str]]
) -> dict[str, Position]:
    """Read the optional table list and register declared tables."""
    table_positions: dict[str, Position] = {}

    if cursor.peek() == LABEL_OPENING:
        return table_positions

    list_position = cursor.mark()
    keyword = cursor.read_run(IDENTIFIER_RUN)

    if keyword != TABLE_LIST_OPENING:
        found = keyword or cursor.peek()
        raise cursor.error(
            f"expected {LABEL_OPENING!r} or "
            f"{TABLE_LIST_OPENING!r} at start of file, got {found!r}",
            list_position,
        )

    while True:
        cursor.skip_ignored_source()

        if cursor.eof():
            raise cursor.error(
                f"table list opened with {TABLE_LIST_OPENING!r} "
                f"is not closed with {TABLE_LIST_CLOSING!r}",
                list_position,
            )

        name_position = cursor.mark()
        table_name = cursor.read_run(IDENTIFIER_RUN)

        if not table_name:
            raise cursor.error(
                f"expected table name or {TABLE_LIST_CLOSING!r}, "
                f"got {cursor.peek()!r}"
            )

        if table_name == TABLE_LIST_CLOSING:
            return table_positions

        table_name = _normalize_source_identifier(
            cursor, table_name, "table", name_position, len(table_name)
        )

        if table_name in table_positions:
            previous = table_positions[table_name]
            raise cursor.error(
                f"duplicate table name {table_name!r} (already "
                f"declared at line {previous.line}, column {previous.column})",
                name_position,
                len(table_name),
            )

        if table_name in entries:
            raise cursor.error(
                f"table name {table_name!r} is reserved for the "
                f"implicit main table",
                name_position,
                len(table_name),
            )

        entries[table_name] = {}
        table_positions[table_name] = name_position


def _read_entries(
    cursor: SourceCursor,
    entries: dict[str, dict[str, str]],
) -> set[str]:
    """Read the entries and return the tables that hold at least one.

    The last entry is read but discarded, like the original compiler does.
    """
    defined_keys: dict[str, tuple[str, int]] = {}
    tables_with_entries: set[str] = set()

    while True:
        cursor.skip_ignored_source()
        if cursor.eof():
            break

        table_name, key_name, label_position = _read_entry_label(
            cursor, entries
        )
        text = _read_entry_text(cursor)

        if cursor.eof():
            break

        if key_name in defined_keys:
            previous_table, previous_line = defined_keys[key_name]
            if previous_table != table_name:
                raise cursor.error(
                    f"duplicate key {key_name!r}: already defined in table "
                    f"{previous_table!r} at line {previous_line}",
                    label_position,
                )
        else:
            defined_keys[key_name] = (table_name, label_position.line)

        tables_with_entries.add(table_name)
        entries[table_name][key_name] = text

    return tables_with_entries


def _normalize_source_identifier(
    cursor: SourceCursor,
    name: str,
    kind: str,
    position: Position,
    length: int = 1,
) -> str:
    """Validate and normalize an identifier using shared format rules."""
    try:
        return _identifiers.normalize_identifier(name.strip(), kind)
    except (TypeError, ValueError) as error:
        raise cursor.error(str(error), position, length) from error


def _read_entry_label(
    cursor: SourceCursor,
    declared_tables: dict[str, dict[str, str]],
) -> tuple[str, str, Position]:
    """Read an entry label, returning (table_name, key_name, position)."""
    if cursor.peek() != LABEL_OPENING:
        raise cursor.error(
            f"expected {LABEL_OPENING!r} to start an entry, got "
            f"{cursor.peek()!r}"
        )

    label_position = cursor.mark()
    cursor.advance()

    label_text = cursor.read_run(LABEL_BODY)

    if cursor.eof():
        raise cursor.error(
            f"unclosed {LABEL_OPENING!r}: no matching "
            f"{LABEL_CLOSING!r} before end of file",
            label_position,
        )

    terminator = cursor.peek()
    if terminator == LABEL_OPENING:
        raise cursor.error(
            f"nested {LABEL_OPENING!r}: unexpected opening bracket "
            f"inside key definition"
        )

    if terminator in ("\r", "\n"):
        raise cursor.error(
            f"newline inside key definition: expected "
            f"{LABEL_CLOSING!r} before end of line",
            label_position,
        )

    if terminator != LABEL_CLOSING:
        raise cursor.error(
            f"comment character {terminator!r} is not allowed "
            f"inside key definition"
        )

    cursor.advance()

    table_name, key_name = _parse_entry_label(
        cursor, label_text.strip(), declared_tables, label_position
    )

    return table_name, key_name, label_position


def _read_entry_text(cursor: SourceCursor) -> str:
    """Read entry text up to the next label or end of file."""
    parts: list[str] = []

    while not cursor.eof():
        char = cursor.peek()

        if char == LABEL_OPENING:
            break
        elif char == LABEL_CLOSING:
            raise cursor.error(
                f"unmatched label closing {LABEL_CLOSING}: "
                "no entry label is open"
            )
        elif char == ESCAPE_CHAR:
            parts.append(cursor.read_escape())
        elif char == _constants.TOKEN_MARKER:
            parts.append(_read_format_token(cursor))
        elif char.isspace():
            parts.append(char)
            cursor.advance()
        elif cursor.try_skip_comment():
            continue
        else:
            run_position = cursor.mark()
            run = cursor.read_run(TEXT_RUN)
            if "\0" in run:
                raise cursor.error(
                    "null character is not allowed in entry text",
                    dataclasses.replace(
                        run_position,
                        column=run_position.column + run.index("\0"),
                    ),
                )
            parts.append(run)

    return _helpers.collapse_whitespace("".join(parts))


def _parse_entry_label(
    cursor: SourceCursor,
    label_text: str,
    declared_tables: dict[str, dict[str, str]],
    label_position: Position,
) -> tuple[str, str]:
    """Extract and validate table and key names from label contents."""
    if not label_text:
        raise cursor.error(
            f"empty key definition "
            f"{LABEL_OPENING}{LABEL_CLOSING}: "
            f"a key name is required",
            label_position,
        )

    parts = label_text.split(LABEL_TABLE_SEPARATOR)

    if len(parts) > 2:
        raise cursor.error(
            f"too many colons in key definition {label_text!r}: "
            f"expected at most 1",
            label_position,
        )

    label_length = len(label_text) + 2
    key_name = _normalize_source_identifier(
        cursor, parts[0], "key", label_position, label_length
    )

    if len(parts) == 1:
        return _constants.MAIN_TABLE_NAME, key_name

    table_name = _normalize_source_identifier(
        cursor, parts[1], "table", label_position, label_length
    )

    if table_name not in declared_tables:
        raise cursor.error(
            f"unknown table {table_name!r} in key definition "
            f"{label_text!r} (declared tables: "
            f"{', '.join(sorted(declared_tables))})",
            label_position,
        )

    return table_name, key_name


def _read_format_token(cursor: SourceCursor) -> str:
    """Read a format token (e.g. ~k~) including opening and closing markers."""
    token_position = cursor.mark()
    cursor.advance()

    body = cursor.read_run(TOKEN_BODY)
    char = cursor.peek()

    if char != _constants.TOKEN_MARKER:
        if not char or char == "\n":
            raise cursor.error("unclosed format token", token_position)
        raise cursor.error(f"invalid character {char!r} in format token")
    if not body:
        raise cursor.error("empty format token", token_position)

    cursor.advance()
    return f"{_constants.TOKEN_MARKER}{body}{_constants.TOKEN_MARKER}"
