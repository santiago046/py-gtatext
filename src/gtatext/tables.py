# SPDX-License-Identifier: MIT

"""Provide GTATextTable and its TKEY and TDAT chunk serialization."""

import collections
from collections.abc import ItemsView, Iterable, KeysView, Mapping, ValuesView
import operator
import struct
from typing import Any, BinaryIO, Self

from gtatext import _chunks
from gtatext import _constants
from gtatext import _helpers
from gtatext import _identifiers
from gtatext import errors
from gtatext import glyphs

__all__ = ("GTATextTable", "read_table", "store_validated_key", "write_table")


class GTATextTable(collections.UserDict[str, str]):
    """Store a mapping of text keys to normalized strings.

    Keys are normalized to uppercase ASCII identifiers of at most 7 characters.
    In values, each run of ASCII whitespace becomes one space and leading and
    trailing whitespace is removed. A value with a null character or a malformed
    format token (`~...~`) is rejected. A token must be closed and non-empty and
    may contain only ASCII letters, digits, underscores, and spaces.

    A table holds Unicode text and knows nothing about glyph codes. `GTAText`
    converts tables to and from binary files.
    """

    def __setitem__(self, key: str, item: str) -> None:
        """Store a normalized string under a normalized key.

        Args:
            key: Key to assign.
            item Text to store.

        Raises:
            TypeError: If `key` or `item` is not a string.
            ValueError: If `key` is empty, contains disallowed characters, or
                exceeds the maximum length, or if `item` contains a null
                character or a malformed format token.
        """
        super().__setitem__(_normalize_key(key), _normalize_text(item))

    def __getitem__(self, key: str) -> str:
        """Return the string stored under a key.

        Args:
            key: Key to look up.

        Raises:
            KeyError: If the key is not in the table.
            TypeError: If `key` is not a string.
            ValueError: If `key` is not a valid key.
        """
        return super().__getitem__(_normalize_key(key))

    def __delitem__(self, key: str) -> None:
        """Remove the entry stored under a key.

        Args:
            key: Key to remove.

        Raises:
            KeyError: If the key is not in the table.
            TypeError: If `key` is not a string.
            ValueError: If `key` is not a valid key.
        """
        super().__delitem__(_normalize_key(key))

    def __contains__(self, key: object) -> bool:
        """Return whether a key is in the table.

        Args:
            key: Key to look up. A non-string or invalid key is never in the
                table.
        """
        if isinstance(key, str):
            try:
                normalized = _normalize_key(key)
            except (TypeError, ValueError):
                return False
            return super().__contains__(normalized)
        return False

    def __ior__(
        self,
        other: (
            _helpers.SupportsKeysAndGetItem[str, str]
            | Iterable[tuple[str, str]]
        ),
    ) -> Self:
        """Update the table with entries from another mapping.

        Args:
            other: Entries to store, validated like `__setitem__`.
        """
        self.update(other)
        return self

    def keys(self) -> KeysView[str]:
        """Return a view of the keys."""
        return self.data.keys()

    def items(self) -> ItemsView[str, str]:
        """Return a view of the (key, value) pairs."""
        return self.data.items()

    def values(self) -> ValuesView[str]:
        """Return a view of the stored strings."""
        return self.data.values()

    def pop(self, key: str, *args: Any) -> Any:
        """Remove and return the string stored under a key.

        Args:
            key: Key to remove.
            *args: At most one default to return if the key is missing or
                invalid.

        Raises:
            KeyError: If the key is missing or invalid and no default is given.
            TypeError: If more than one default is given.
        """
        if len(args) > 1:
            raise TypeError(
                f"pop expected at most 2 arguments, got {len(args) + 1}"
            )
        try:
            normalized = _normalize_key(key)
        except (TypeError, ValueError):
            if args:
                return args[0]
            raise KeyError(key) from None

        return super().pop(normalized, *args)

    def get(self, key: str, default: Any = None) -> Any:
        """Return the string stored under a key, or a default.

        Args:
            key: Key to look up.
            default: Value to return when the key is missing or invalid.
        """
        try:
            normalized = _normalize_key(key)
        except (TypeError, ValueError):
            return default
        return super().get(normalized, default)

    def setdefault(self, key: str, default: str = "") -> str:
        """Store a default under a key if absent, and return the stored string.

        Args:
            key: Key to look up.
            default: Text to store when the key is absent.

        Raises:
            TypeError: If `key` or `default` is not a string.
            ValueError: If `key` is empty, contains disallowed characters, or
                exceeds the maximum length, or if `default` contains a null
                character or a malformed format token.
        """
        normalized_key = _normalize_key(key)
        normalized_default = _normalize_text(default, "default value")
        if normalized_key not in self.data:
            self.data[normalized_key] = normalized_default
        return self.data[normalized_key]


def _normalize_key(key: Any) -> str:
    return _identifiers.normalize_identifier(key, "key")


def _normalize_text(value: Any, label: str = "value") -> str:
    """Validate `value` and return it with collapsed whitespace."""
    if not isinstance(value, str):
        raise TypeError(
            f"{label} must be of type str, got {type(value).__name__}"
        )
    if "\0" in value:
        raise ValueError(f"{label} contains a null character")

    _validate_tokens(value, label)

    return _helpers.collapse_whitespace(value)


def _validate_tokens(value: str, label: str) -> None:
    """Raise ValueError if `value` contains a malformed format token."""
    marker = _constants.TOKEN_MARKER
    if marker not in value:
        return

    marker_len = len(_constants.TOKEN_MARKER)
    search_from = 0

    while True:
        open_index = value.find(marker, search_from)
        if open_index == -1:
            return

        close_index = value.find(marker, open_index + marker_len)
        if close_index == -1:
            raise ValueError(f"{label} ends with an unclosed token")

        token_body = value[open_index + marker_len : close_index]
        if not token_body:
            raise ValueError(f"{label} contains an empty format token")
        if not _constants.ALLOWED_TOKEN_CHARS.issuperset(token_body):
            invalid = sorted(set(token_body) - _constants.ALLOWED_TOKEN_CHARS)
            raise ValueError(
                f"{label} has invalid characters {invalid} in token "
                f"{token_body!r}"
            )

        search_from = close_index + marker_len


def store_validated_key(table: GTATextTable, key: str, value: str) -> None:
    """Store a value under a key that is already normalized.

    Skip the key normalization of `GTATextTable.__setitem__`. The value is still
    validated and normalized.

    Args:
        table: Table to update.
        key: Nonempty uppercase key of at most 7 allowed characters, such as one
            returned by `_identifiers.validate_raw_identifier`.
        value: Text to store.
    """
    table.data[key] = _normalize_text(value)


def read_table(
    file_obj: _helpers.BinaryReader,
    glyph_charmap: glyphs.GlyphCharmap,
    key_chunk: _chunks.GTATextChunk | None = None,
) -> GTATextTable:
    """Read a table from a binary stream.

    Args:
        file_obj: Stream positioned at the `TKEY` chunk header (or at the
            `TDAT` header when `key_chunk` is provided).
        glyph_charmap: Glyph mapping for character codes.
        key_chunk: `TKEY` chunk that the caller already read, if any.

    Returns:
        Table with entries preserved in `TDAT` appearance order.

    Raises:
        errors.GTATextParseError: If either chunk is malformed, key offsets
            do not match string offsets one-to-one, or an entry has an
            unmapped character code or a malformed format token. The message
            names the entry key and its `TDAT` offset.
    """
    if key_chunk is None:
        key_chunk = _chunks.GTATextChunk.from_file(
            file_obj, expected_type=_chunks.GTATextChunkType.KEY
        )

    keys_by_offset = dict(key_chunk.entries)
    code_units_by_offset = _read_data_chunk(file_obj)

    if keys_by_offset.keys() != code_units_by_offset.keys():
        raise errors.GTATextParseError(
            _describe_offset_mismatch(keys_by_offset, code_units_by_offset)
        )

    table = GTATextTable()
    for offset, code_units in code_units_by_offset.items():
        key = keys_by_offset[offset]
        try:
            # The key was validated when the TKEY chunk was parsed, and the
            # chunk guarantees that keys are unique.
            store_validated_key(
                table, key, _decode(code_units, glyph_charmap.code_to_char)
            )
        except (errors.GTATextParseError, ValueError) as error:
            raise errors.GTATextParseError(
                f"entry {key!r} (TDAT offset {offset}): {error}"
            ) from error

    return table


def write_table(
    table: GTATextTable,
    file_obj: BinaryIO,
    glyph_charmap: glyphs.GlyphCharmap,
) -> None:
    """Write a table to a binary stream as TKEY and TDAT chunks.

    Entries with empty text are not written, because `TDAT` cannot store empty
    strings.

    Args:
        table: Table to write.
        file_obj: Binary stream positioned at its target write position.
        glyph_charmap: Glyph mapping for character codes.

    Raises:
        errors.GTATextWriteError: If the table has no non-empty entries or an
            entry contains an unmapped character.
    """
    key_records: list[tuple[str, int]] = []
    data_payload = bytearray()

    for key, text in table.items():
        if not text:
            continue

        try:
            encoded_text = _encode(text, glyph_charmap.char_to_code)
        except errors.GTATextWriteError:
            # A context manager per entry costs time on every success, so
            # the context is added on failure only.
            with errors.error_context(
                f"entry {key!r}", errors.GTATextWriteError
            ):
                raise

        offset = len(data_payload)
        data_payload.extend(encoded_text)
        key_records.append((key, offset))

    if not key_records:
        reason = (
            f"has only empty entries ({len(table)})"
            if table
            else "has no entries"
        )
        raise errors.GTATextWriteError(f"text table {reason}")

    key_records.sort(key=operator.itemgetter(0))

    key_type = _chunks.GTATextChunkType.KEY
    key_entry_size = key_type.entry_size
    pack_key_into = key_type.entry_struct.pack_into
    key_payload = bytearray(key_entry_size * len(key_records))

    for index, (key, offset) in enumerate(key_records):
        encoded_key = _identifiers.encode_identifier(key, "key")
        pack_key_into(
            key_payload,
            index * key_entry_size,
            offset,
            encoded_key,
        )

    _chunks.GTATextChunk.write_raw(file_obj, key_type, key_payload)
    _chunks.GTATextChunk.write_raw(
        file_obj, _chunks.GTATextChunkType.DATA, data_payload
    )


def _read_data_chunk(
    file_obj: _helpers.BinaryReader,
) -> dict[int, tuple[int, ...]]:
    """Read a TDAT chunk and return its code units keyed by byte offset."""
    chunk = _chunks.GTATextChunk.from_file(
        file_obj,
        expected_type=_chunks.GTATextChunkType.DATA,
    )

    return dict(chunk.entries)


def _describe_offset_mismatch(
    keys_by_offset: Mapping[int, str],
    code_units_by_offset: Mapping[int, tuple[int, ...]],
) -> str:
    """Describe how the key offsets and string offsets differ."""
    parts: list[str] = []

    missing_strings = sorted(
        keys_by_offset.keys() - code_units_by_offset.keys()
    )
    if missing_strings:
        parts.append(
            "keys without strings: "
            + _helpers.format_limited(
                [
                    f"{keys_by_offset[offset]!r} (offset {offset})"
                    for offset in missing_strings
                ]
            )
        )

    missing_keys = sorted(code_units_by_offset.keys() - keys_by_offset.keys())
    if missing_keys:
        parts.append(
            "strings without keys at offsets: "
            + _helpers.format_limited([str(offset) for offset in missing_keys])
        )

    return f"chunk offset mismatch: {' | '.join(parts)}"


def _encode(
    text: str,
    charmap: Mapping[str, int],
) -> bytes:
    """Encode text as null-terminated glyph code units."""
    try:
        code_units = [charmap[char] for char in text]
    except KeyError as error:
        char = error.args[0]
        raise errors.GTATextWriteError(
            f"unmapped character {char!r} (U+{ord(char):04X}) at index "
            f"{text.index(char)}"
        ) from None

    code_units.append(0)
    return struct.pack(
        f"{_constants.ENDIANNESS}{len(code_units)}{_constants.DATA_TYPE_CHAR}",
        *code_units,
    )


def _decode(
    code_units: tuple[int, ...],
    charmap: Mapping[int, str],
) -> str:
    """Decode glyph code units, without the terminator, into text."""
    try:
        return "".join([charmap[code] for code in code_units])
    except KeyError as error:
        code = error.args[0]
        raise errors.GTATextParseError(
            f"unmapped character code 0x{code:04X} at index "
            f"{code_units.index(code)}"
        ) from None
