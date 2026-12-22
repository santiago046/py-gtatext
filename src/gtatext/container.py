# SPDX-License-Identifier: MIT

"""Provide GTAText for TABL-indexed and unindexed GTA text collections."""

import collections
from collections.abc import ItemsView, Iterable, KeysView, ValuesView
import io
from typing import Any, BinaryIO, Self, TextIO

from gtatext import _chunks
from gtatext import _constants
from gtatext import _helpers
from gtatext import _identifiers
from gtatext import _source
from gtatext import errors
from gtatext import glyphs
from gtatext import tables

__all__ = ("GTAText",)


class GTAText(collections.UserDict[str, tables.GTATextTable]):
    """Store a collection of named GTA text tables.

    Table names follow the same rules as keys: ASCII identifiers of at most 7
    characters, normalized to upper case. Keys must be unique across the whole
    collection.

    A binary file is either indexed, beginning with a `TABL` chunk that lists
    every table, or unindexed, holding only the `MAIN` table. `MAIN` must be the
    first table for the collection to be written.
    """

    def __setitem__(self, key: str, item: tables.GTATextTable) -> None:
        """Store a text table under a normalized table name.

        Args:
            key: Table name to assign.
            item Table to store.

        Raises:
            TypeError: If `key` is not a string or `item` is not a
                `GTATextTable`.
            ValueError: If `key` is empty, contains disallowed characters, or
                exceeds the maximum length, or if a key of `item` is already
                in another table.
        """
        validated_name = _validate_table_name(key)
        if not isinstance(item, tables.GTATextTable):
            raise TypeError(
                f"value must be of type GTATextTable, got {type(item).__name__}"
            )
        self._require_unique_keys(validated_name, item)
        super().__setitem__(validated_name, item)

    def _require_unique_keys(
        self, table_name: str, table: tables.GTATextTable
    ) -> None:
        """Raise ValueError if a key of `table` is in a table other than it."""
        owner_by_key = {
            key: other_name
            for other_name, other_table in self.data.items()
            if other_name != table_name
            for key in other_table
        }
        duplicates = _helpers.claim_keys(owner_by_key, table_name, table)
        if duplicates is not None:
            raise ValueError(
                f"table {table_name!r} contains keys that are already in "
                f"another table: {duplicates}"
            )

    def __getitem__(self, key: str) -> tables.GTATextTable:
        """Return the table stored under a table name.

        Args:
            key: Table name to look up.

        Raises:
            KeyError: If the table is not in the collection.
            TypeError: If `key` is not a string.
            ValueError: If `key` is not a valid table name.
        """
        return super().__getitem__(_validate_table_name(key))

    def __delitem__(self, key: str) -> None:
        """Remove the table stored under a table name.

        Args:
            key: Table name to remove.

        Raises:
            KeyError: If the table is not in the collection.
            TypeError: If `key` is not a string.
            ValueError: If `key` is not a valid table name.
        """
        super().__delitem__(_validate_table_name(key))

    def __ior__(
        self,
        other: (
            _helpers.SupportsKeysAndGetItem[str, tables.GTATextTable]
            | Iterable[tuple[str, tables.GTATextTable]]
        ),
    ) -> Self:
        """Update the collection with tables from another mapping.

        Args:
            other: Tables to store, validated like `__setitem__`.
        """
        self.update(other)
        return self

    def keys(self) -> KeysView[str]:
        """Return a view of the table names."""
        return self.data.keys()

    def items(self) -> ItemsView[str, tables.GTATextTable]:
        """Return a view of the (table name, table) pairs."""
        return self.data.items()

    def values(self) -> ValuesView[tables.GTATextTable]:
        """Return a view of the stored tables."""
        return self.data.values()

    def __contains__(self, key: object) -> bool:
        """Return whether a table name is in the collection.

        Args:
            key: Table name to look up. A non-string or invalid name is never in
                the collection.
        """
        if isinstance(key, str):
            try:
                normalized = _validate_table_name(key)
            except (TypeError, ValueError):
                return False
            return super().__contains__(normalized)
        return False

    def pop(self, key: str, *args: Any) -> Any:
        """Remove and return the table stored under a table name.

        Args:
            key: Table name to remove.
            *args: At most one default to return if the table is missing or
                the name is invalid.

        Raises:
            KeyError: If the table is missing or the name is invalid and no
                default is given.
            TypeError: If more than one default is given.
        """
        if len(args) > 1:
            raise TypeError(
                f"pop expected at most 2 arguments, got {len(args) + 1}"
            )
        try:
            valid_key = _validate_table_name(key)
        except (TypeError, ValueError):
            if args:
                return args[0]
            raise KeyError(key) from None

        return super().pop(valid_key, *args)

    def get(self, key: str, default: Any = None) -> Any:
        """Return the table stored under a table name, or a default.

        Args:
            key: Table name to look up.
            default: Value to return when the table is missing or the name is
                invalid.
        """
        try:
            valid_key = _validate_table_name(key)
        except (TypeError, ValueError):
            return default
        return super().get(valid_key, default)

    def setdefault(
        self,
        key: str,
        default: tables.GTATextTable | None = None,
    ) -> tables.GTATextTable:
        """Store a table under a name if absent, and return the stored table.

        Args:
            key: Table name to look up.
            default: Table to store when the name is absent. An empty table is
                stored if None.

        Raises:
            TypeError: If `key` is not a string or `default` is neither `None`
                nor a `GTATextTable`.
            ValueError: If `key` is empty, contains disallowed characters, or
                exceeds the maximum length, or if `default` is stored and a
                key of it is already in another table.
        """
        validated_name = _validate_table_name(key)
        if default is not None and not isinstance(default, tables.GTATextTable):
            raise TypeError(
                "default value must be of type GTATextTable, got "
                f"{type(default).__name__}"
            )
        if validated_name not in self.data:
            table = tables.GTATextTable() if default is None else default
            self._require_unique_keys(validated_name, table)
            self.data[validated_name] = table
        return self.data[validated_name]

    @classmethod
    def from_file(
        cls,
        file_obj: BinaryIO,
        glyph_charmap: glyphs.GlyphCharmap = glyphs.ASCII_GLYPH_CHARMAP,
    ) -> Self:
        """Read a collection of tables from a binary stream.

        Read an unindexed `MAIN` table if the stream begins with a `TKEY` chunk.
        Otherwise read the `TABL` index and every table it references.

        Args:
            file_obj: Binary stream positioned at the start of the GXT data.
                Table offsets are relative to this position, so the data may be
                embedded in a larger stream. The rest of the stream is read
                into memory, so the stream does not need to be seekable, and it
                is left at its end.
            glyph_charmap: Glyph mapping for character codes. Defaults to ASCII.

        Returns:
            The populated collection.

        Raises:
            TypeError: If `file_obj` is a text stream.
            errors.GTATextParseError: If the first chunk is not `TABL` or
                `TKEY`, the index or any table is malformed, `MAIN` is not first
                or does not directly follow the index, a table offset is
                invalid, a chunk crosses a table boundary, a subtable header
                mismatches its index entry, or a key is duplicated across
                tables.
        """
        _helpers.require_binary_stream(file_obj)
        stream = io.BytesIO(file_obj.read())
        first_chunk = _chunks.GTATextChunk.from_file(stream)

        if first_chunk.type is _chunks.GTATextChunkType.KEY:
            container = cls()
            with errors.error_context(
                f"failed to read table {_constants.MAIN_TABLE_NAME!r}",
                errors.GTATextParseError,
            ):
                container.data[_constants.MAIN_TABLE_NAME] = tables.read_table(
                    stream, glyph_charmap, key_chunk=first_chunk
                )
            return container

        if first_chunk.type is not _chunks.GTATextChunkType.TABLE:
            raise errors.GTATextParseError(
                f"expected {_chunks.GTATextChunkType.TABLE.name} or "
                f"{_chunks.GTATextChunkType.KEY.name} chunk, got "
                f"{first_chunk.type.name}"
            )

        table_chunk_end = stream.tell()
        start_offset = table_chunk_end - (
            _chunks.GTATextChunk.HEADER_STRUCT.size + len(first_chunk.payload)
        )
        offsets = [
            (offset + start_offset, name)
            for offset, name in first_chunk.entries
        ]
        main_offset = offsets[0][0]

        if main_offset != table_chunk_end:
            raise errors.GTATextParseError(
                f"{_constants.MAIN_TABLE_NAME!r} table offset {main_offset} "
                f"does not directly follow the index (expected "
                f"{table_chunk_end})"
            )

        parsed_tables: dict[str, tables.GTATextTable] = {}
        owner_by_key: dict[str, str] = {}

        file_size = len(stream.getbuffer())

        for index, (offset, name) in enumerate(offsets):
            if offset >= file_size:
                raise errors.GTATextParseError(
                    f"table {name!r} offset {offset} is outside file size "
                    f"{file_size}"
                )
            next_offset = (
                offsets[index + 1][0] if index + 1 < len(offsets) else file_size
            )
            stream.seek(offset)

            bounded_file = _BoundedReader(stream, next_offset - offset)
            with errors.error_context(
                f"failed to read table {name!r} at offset {offset}",
                errors.GTATextParseError,
            ):
                table = _read_table(bounded_file, name, glyph_charmap)

            duplicates = _helpers.claim_keys(owner_by_key, name, table)
            if duplicates is not None:
                raise errors.GTATextParseError(
                    f"text table {name!r} contains globally duplicated keys: "
                    f"{duplicates}"
                )
            parsed_tables[name] = table

        container = cls()
        container.data = parsed_tables
        return container

    @classmethod
    def from_source_file(
        cls,
        file_obj: TextIO,
        *,
        file_name: str | None = None,
    ) -> Self:
        """Read a GTA Text Source stream into a collection.

        Args:
            file_obj: Text stream to read.
            file_name: Name used in error messages. Defaults to the name of
                `file_obj`.

        Returns:
            The populated collection. The last definition of a key wins within
            a table.

        Raises:
            TypeError: If `file_obj` is a binary stream.
            errors.GTATextSourceParseError: If the source is malformed, a key
                is defined in two different tables, or no entry is left after
                the last one is discarded.
        """
        entries = _source.parse_file(
            file_obj,
            file_name=file_name,
        )

        return cls(
            {
                table_name: tables.GTATextTable(table_entries)
                for table_name, table_entries in entries.items()
            }
        )

    def to_file(
        self,
        file_obj: BinaryIO,
        glyph_charmap: glyphs.GlyphCharmap = glyphs.ASCII_GLYPH_CHARMAP,
    ) -> None:
        """Write the collection to a binary stream.

        A collection holding only the `MAIN` table is written unindexed, as a
        bare `TKEY` chunk followed by a `TDAT` chunk. Any other collection is
        written as a `TABL` index followed by the aligned tables. Tables
        without any non-empty entry are skipped, except `MAIN`.

        The whole output is built in memory first, so a failure leaves
        `file_obj` untouched.

        Args:
            file_obj: Binary stream positioned at its target start offset.
            glyph_charmap: Glyph mapping for character codes. Defaults to ASCII.

        Raises:
            TypeError: If `file_obj` is a text stream.
            errors.GTATextWriteError: If `MAIN` is not the first table, keys
                are duplicated across tables, or any table fails to serialize.
                Tables skipped for holding only empty entries still count for
                the duplicate check.
        """
        _helpers.require_binary_stream(file_obj)
        buffer = io.BytesIO()
        self._write_binary(buffer, glyph_charmap)
        file_obj.write(buffer.getbuffer())

    def _write_binary(
        self,
        file_obj: BinaryIO,
        glyph_charmap: glyphs.GlyphCharmap,
    ) -> None:
        """Write the collection to a fresh stream positioned at offset 0."""
        first_table = next(iter(self), None)
        if first_table != _constants.MAIN_TABLE_NAME:
            found = "no tables" if first_table is None else repr(first_table)
            raise errors.GTATextWriteError(
                f"expected {_constants.MAIN_TABLE_NAME!r} as first table, "
                f"got {found}"
            )

        owner_by_key: dict[str, str] = {}
        for table_name, table in self.items():
            duplicates = _helpers.claim_keys(owner_by_key, table_name, table)
            if duplicates is not None:
                raise errors.GTATextWriteError(
                    f"table {table_name!r} contains globally duplicated keys: "
                    f"{duplicates}"
                )

        tables_to_write = [
            (table_name, table)
            for table_name, table in self.items()
            if table_name == _constants.MAIN_TABLE_NAME or any(table.values())
        ]

        if len(tables_to_write) == 1:
            with errors.error_context(
                f"failed to write table {first_table!r}",
                errors.GTATextWriteError,
            ):
                tables.write_table(
                    tables_to_write[0][1], file_obj, glyph_charmap
                )
            return

        index_size = (
            _chunks.GTATextChunk.HEADER_STRUCT.size
            + len(tables_to_write) * _chunks.GTATextChunkType.TABLE.entry_size
        )
        file_obj.seek(index_size)

        index_payload = bytearray()
        for table_name, table in tables_to_write:
            with errors.error_context(
                f"failed to write table {table_name!r}",
                errors.GTATextWriteError,
            ):
                encoded_name = _identifiers.encode_identifier(
                    table_name, "table"
                )
                table_offset = _write_table(
                    file_obj, table_name, encoded_name, table, glyph_charmap
                )
            index_payload.extend(
                _chunks.GTATextChunkType.TABLE.entry_struct.pack(
                    encoded_name, table_offset
                )
            )

        file_obj.seek(0)
        _chunks.GTATextChunk.write_raw(
            file_obj, _chunks.GTATextChunkType.TABLE, index_payload
        )

    def to_source_file(self, file_obj: TextIO) -> None:
        """Write the collection to a text stream in the GTA Text Source format.

        A `DUMMY` entry is appended last, because the reader discards the last
        entry.

        Args:
            file_obj: Text stream to write.

        Raises:
            errors.GTATextWriteError: If a table or key name is invalid or
                duplicated, or a value is not a string.
        """
        _source.to_file(self, file_obj)


def _validate_table_name(name: Any) -> str:
    return _identifiers.normalize_identifier(name, "table")


class _BoundedReader:
    """Provide a read-only stream view bounded to one table's byte range."""

    __slots__ = ("_file", "_remaining")

    def __init__(self, file_obj: BinaryIO, size: int) -> None:
        self._file = file_obj
        self._remaining = size

    def read(self, size: int = -1) -> bytes:
        if size < 0 or size > self._remaining:
            size = self._remaining
        data = self._file.read(size)
        self._remaining -= len(data)
        return data


def _read_table(
    file_obj: _helpers.BinaryReader,
    name: str,
    glyph_charmap: glyphs.GlyphCharmap,
) -> tables.GTATextTable:
    if name != _constants.MAIN_TABLE_NAME:
        header_len = _constants.TABLE_NAME_BUFFER_SIZE
        raw_name = file_obj.read(header_len)
        if len(raw_name) != header_len:
            raise errors.GTATextParseError(
                f"subtable {name!r} header truncated: expected {header_len} "
                f"bytes, got {len(raw_name)}"
            )

        embedded_name = _identifiers.validate_raw_identifier(
            raw_name, f"subtable {name!r} header"
        )
        if embedded_name != name:
            raise errors.GTATextParseError(
                f"expected table name {name!r}, got {embedded_name!r}"
            )

    return tables.read_table(file_obj, glyph_charmap)


def _write_table(
    file_obj: BinaryIO,
    name: str,
    encoded_name: bytes,
    table: tables.GTATextTable,
    glyph_charmap: glyphs.GlyphCharmap,
) -> int:
    """Write an aligned table at the current position and return its offset."""
    file_obj.write(bytes(-file_obj.tell() % _constants.TABLE_ALIGNMENT))
    table_offset = file_obj.tell()

    if name != _constants.MAIN_TABLE_NAME:
        file_obj.write(encoded_name)
    tables.write_table(table, file_obj, glyph_charmap)

    return table_offset
