# SPDX-License-Identifier: MIT

"""Parse and represent internal binary chunks for the GTA text format."""

from collections.abc import Iterator
import dataclasses
import enum
import struct
from typing import Any, BinaryIO, ClassVar, Final, NoReturn, Self

from gtatext import _constants
from gtatext import _helpers
from gtatext import _identifiers
from gtatext import errors

__all__ = (
    "GTATextChunk",
    "GTATextChunkType",
)


class GTATextChunkType(enum.Enum):
    """Define binary chunk types supported by the GTA text format.

    Attributes:
        magic: Four-byte chunk identifier.
        entry_struct: Struct layout of one entry in the chunk payload.
    """

    TABLE = (_constants.CHUNK_MAGIC_TABLE, _constants.CHUNK_TABLE_ENTRY_STRUCT)
    KEY = (_constants.CHUNK_MAGIC_KEY, _constants.CHUNK_KEY_ENTRY_STRUCT)
    DATA = (_constants.CHUNK_MAGIC_DATA, _constants.CHUNK_DATA_ENTRY_STRUCT)

    def __init__(self, magic: bytes, entry_struct: struct.Struct) -> None:
        self.magic = magic
        self.entry_struct = entry_struct

    @property
    def alignment(self) -> int:
        """Return the required payload size alignment in bytes."""
        return self.entry_size

    @property
    def entry_size(self) -> int:
        """Return the size of one entry in bytes."""
        return self.entry_struct.size


_CHUNKS_BY_MAGIC: Final[dict[bytes, GTATextChunkType]] = {
    chunk_type.magic: chunk_type for chunk_type in GTATextChunkType
}


@dataclasses.dataclass(frozen=True, slots=True)
class GTATextChunk:
    """Represent a validated GTA text chunk.

    Construction validates the payload: it must be non-empty, a multiple of the
    entry size, and hold well-formed entries for its type. Failures raise
    `errors.GTATextParseError`.

    Attributes:
        type: Chunk type.
        payload: Raw chunk payload bytes.
        HEADER_STRUCT: Struct representing the chunk header.
    """

    type: GTATextChunkType
    payload: bytes
    _parsed_entries: tuple[tuple[int, str], ...] | None = dataclasses.field(
        init=False, repr=False, compare=False
    )

    HEADER_STRUCT: ClassVar[struct.Struct] = struct.Struct("<4sI")

    def __post_init__(self) -> None:
        """Validate chunk payload integrity and entry constraints."""
        _validate_payload(self)

        if self.type is GTATextChunkType.DATA:
            object.__setattr__(self, "_parsed_entries", None)
            return

        parsed: list[tuple[int, str]] = []
        if self.type is GTATextChunkType.TABLE:
            prev_offset: int | None = None
            seen_table_names: set[str] = set()
            for index, (raw_name, offset) in enumerate(
                self.type.entry_struct.iter_unpack(self.payload)
            ):
                entry_ctx = _format_entry_context(self.type, index)
                name = _identifiers.validate_raw_identifier(raw_name, entry_ctx)
                _validate_offset_alignment(
                    offset, _constants.TABLE_ALIGNMENT, entry_ctx
                )
                _validate_table_entry(
                    name, offset, prev_offset, seen_table_names, entry_ctx
                )
                prev_offset = offset
                parsed.append((offset, name))
        else:
            prev_name = ""
            seen_key_offsets: set[int] = set()
            alignment = GTATextChunkType.DATA.alignment
            for index, (offset, raw_name) in enumerate(
                self.type.entry_struct.iter_unpack(self.payload)
            ):
                entry_ctx = _format_entry_context(self.type, index)
                name = _identifiers.validate_raw_identifier(raw_name, entry_ctx)
                _validate_offset_alignment(offset, alignment, entry_ctx)
                _validate_key_entry(
                    prev_name, name, offset, seen_key_offsets, entry_ctx
                )
                prev_name = name
                parsed.append((offset, name))

        object.__setattr__(self, "_parsed_entries", tuple(parsed))

    @property
    def entries(self) -> Iterator[tuple[Any, ...]]:
        """Return an iterator over the parsed entries of the chunk.

        Returns:
            An iterator of tuples. Their contents depend on the chunk type:
            TABLE: `(file_offset, table_name)`.
            KEY: `(data_offset, key_name)`.
            DATA: `(string_byte_offset, char_codes)`.
        """
        if self._parsed_entries is not None:
            return iter(self._parsed_entries)

        return _iter_text_entries(self)

    @classmethod
    def from_file(
        cls,
        file_obj: _helpers.BinaryReader,
        *,
        expected_type: GTATextChunkType | None = None,
    ) -> Self:
        """Read a chunk from a binary stream.

        Args:
            file_obj: Stream positioned at a chunk header. Positioned after the
                chunk payload upon return.
            expected_type: Optional chunk type to validate against.

        Returns:
            Parsed chunk.

        Raises:
            errors.GTATextParseError: If the header or payload is truncated, the
                magic is unknown, the chunk type mismatches `expected_type`, the
                payload size is zero, or payload validation fails.
        """
        prefix = f"{expected_type.name} " if expected_type is not None else ""
        header_ctx = f"{prefix}chunk header"

        header_data = _read_exact(file_obj, cls.HEADER_STRUCT.size, header_ctx)
        magic, size = cls.HEADER_STRUCT.unpack(header_data)

        chunk_type = _CHUNKS_BY_MAGIC.get(magic)
        if chunk_type is None:
            _fail(header_ctx, f"unknown magic {magic!r}")

        if expected_type is not None and chunk_type is not expected_type:
            raise errors.GTATextParseError(
                f"expected {expected_type.name} chunk, got {chunk_type.name}"
            )

        payload_ctx = f"{chunk_type.name} chunk payload"
        payload = _read_exact(file_obj, size, payload_ctx)

        return cls(chunk_type, payload)

    @classmethod
    def write_raw(
        cls,
        file_obj: BinaryIO,
        chunk_type: GTATextChunkType,
        payload: bytes | bytearray | memoryview,
    ) -> None:
        """Write a raw chunk header and payload without validation.

        Args:
            file_obj: Binary stream to write to.
            chunk_type: Type that selects the magic of the header.
            payload: Bytes to write after the header.
        """
        file_obj.write(cls.HEADER_STRUCT.pack(chunk_type.magic, len(payload)))
        file_obj.write(payload)

    def to_file(self, file_obj: BinaryIO) -> None:
        """Write the chunk to a binary stream at its current position.

        Args:
            file_obj: Binary stream to write to.
        """
        self.write_raw(file_obj, self.type, self.payload)


def _validate_payload(chunk: GTATextChunk) -> None:
    if not chunk.payload:
        _fail(f"{chunk.type.name} chunk", "payload is empty")
    chunk_size = len(chunk.payload)
    if chunk_size % chunk.type.alignment != 0:
        raise errors.GTATextAlignmentError(
            chunk_size,
            chunk.type.alignment,
            f"{chunk.type.name} chunk payload size",
        )


def _format_entry_context(chunk_type: GTATextChunkType, index: int) -> str:
    return f"{chunk_type.name} entry #{index}"


def _validate_offset_alignment(
    offset: int, alignment: int, context: str
) -> None:
    if offset % alignment != 0:
        raise errors.GTATextAlignmentError(
            offset,
            alignment,
            f"{context} offset",
        )


def _validate_table_entry(
    name: str,
    offset: int,
    prev_offset: int | None,
    seen_names: set[str],
    context: str,
) -> None:
    if not seen_names and name != _constants.MAIN_TABLE_NAME:
        _fail(
            context,
            f"first entry name ({name!r}) is not "
            f"{_constants.MAIN_TABLE_NAME!r}",
        )

    if name in seen_names:
        _fail(context, f"duplicate name {name!r}")

    if prev_offset is not None and prev_offset >= offset:
        _fail(context, "offsets are not strictly increasing sequence")

    seen_names.add(name)


def _validate_key_entry(
    prev_name: str,
    name: str,
    offset: int,
    seen_offsets: set[int],
    context: str,
) -> None:
    if offset in seen_offsets:
        _fail(context, f"duplicate offset {offset}")

    if prev_name and prev_name >= name:
        _fail(
            context,
            f"entries are not sorted lexicographically: {prev_name!r} "
            f"appears before {name!r}",
        )

    seen_offsets.add(offset)


def _iter_text_entries(
    chunk: GTATextChunk,
) -> Iterator[tuple[int, tuple[int, ...]]]:
    """Yield (byte_offset, char_codes) for each null-terminated entry."""
    entry_size = chunk.type.entry_size
    num_units = len(chunk.payload) // entry_size
    chunk_ctx = f"{chunk.type.name} chunk"

    words: tuple[int, ...] = struct.unpack(
        f"{_constants.ENDIANNESS}{num_units}{_constants.DATA_TYPE_CHAR}",
        chunk.payload,
    )

    start_word_idx = 0
    while start_word_idx < num_units:
        try:
            null_idx = words.index(0, start_word_idx)
        except ValueError:
            _fail(
                chunk_ctx,
                f"string at offset {start_word_idx * entry_size} is not "
                "null-terminated",
            )

        if null_idx == start_word_idx:
            _fail(
                chunk_ctx,
                f"empty string at offset {start_word_idx * entry_size}",
            )

        yield start_word_idx * entry_size, words[start_word_idx:null_idx]
        start_word_idx = null_idx + 1


def _read_exact(
    file_obj: _helpers.BinaryReader, size: int, context: str
) -> bytes:
    data = file_obj.read(size)
    if len(data) == size:
        return data

    buf = bytearray(data)
    while len(buf) < size:
        chunk = file_obj.read(size - len(buf))
        if not chunk:
            _fail(context, f"expected {size} bytes, got {len(buf)}")
        buf.extend(chunk)

    return bytes(buf)


def _fail(
    context: str, message: str, cause: BaseException | None = None
) -> NoReturn:
    raise errors.GTATextParseError(f"{context}: {message}") from cause
