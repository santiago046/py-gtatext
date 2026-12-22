"""Share fixtures and binary builders between the test modules."""

import io
import struct

import gtatext

HEADER = struct.Struct("<4sI")
TABLE_ENTRY = struct.Struct("<8sI")
KEY_ENTRY = struct.Struct("<I8s")


def make_text() -> gtatext.GTAText:
    """Return a collection with `MAIN` and two subtables."""
    return gtatext.GTAText(
        {
            "MAIN": gtatext.GTATextTable(
                {"AB": "hello ~k~", "CD": "two words"}
            ),
            "SUB": gtatext.GTATextTable({"Q1": "text", "Q2": "more text"}),
            "ZED": gtatext.GTATextTable({"A": "a"}),
        }
    )


def make_main_only() -> gtatext.GTAText:
    """Return a collection that is written without an index."""
    return gtatext.GTAText(
        {"MAIN": gtatext.GTATextTable({"A": "x", "B": "yz"})}
    )


def as_dicts(text: gtatext.GTAText) -> dict[str, dict[str, str]]:
    """Return a plain nested dictionary of a collection."""
    return {name: dict(table) for name, table in text.items()}


def write_binary(text: gtatext.GTAText, charmap=None) -> bytes:
    """Return the binary form of a collection."""
    stream = io.BytesIO()
    if charmap is None:
        text.to_file(stream)
    else:
        text.to_file(stream, charmap)
    return stream.getvalue()


def read_binary(data: bytes, charmap=None) -> gtatext.GTAText:
    """Read a collection from bytes."""
    if charmap is None:
        return gtatext.GTAText.from_file(io.BytesIO(data))
    return gtatext.GTAText.from_file(io.BytesIO(data), charmap)


def write_source(text: gtatext.GTAText) -> str:
    """Return the source form of a collection."""
    buffer = io.StringIO()
    text.to_source_file(buffer)
    return buffer.getvalue()


def read_source(source_text: str) -> gtatext.GTAText:
    """Read a collection from source text."""
    return gtatext.GTAText.from_source_file(
        io.StringIO(source_text), file_name="test.txt"
    )


def raw_name(name: str) -> bytes:
    """Return a name padded to the 8-byte on-disk buffer."""
    return name.encode("ascii").ljust(8, b"\0")


def chunk(magic: bytes, payload: bytes) -> bytes:
    """Return a chunk with its header."""
    return HEADER.pack(magic, len(payload)) + payload


def words(*codes: int) -> bytes:
    """Return little-endian 16-bit words."""
    return struct.pack(f"<{len(codes)}H", *codes)


def string_words(text: str) -> bytes:
    """Return a null-terminated string as ASCII glyph words."""
    return words(*[ord(char) for char in text], 0)


def key_chunk(entries: list[tuple[str, int]]) -> bytes:
    """Return a TKEY chunk from (key, data offset) pairs."""
    return chunk(
        b"TKEY",
        b"".join(
            KEY_ENTRY.pack(offset, raw_name(key)) for key, offset in entries
        ),
    )


def data_chunk(*texts: str) -> bytes:
    """Return a TDAT chunk holding null-terminated strings."""
    return chunk(b"TDAT", b"".join(string_words(text) for text in texts))


def table_chunk(entries: list[tuple[str, int]]) -> bytes:
    """Return a TABL chunk from (table name, file offset) pairs."""
    return chunk(
        b"TABL",
        b"".join(
            TABLE_ENTRY.pack(raw_name(name), offset) for name, offset in entries
        ),
    )


def table_bytes(entries: dict[str, str], header: str | None = None) -> bytes:
    """Return the TKEY and TDAT chunks of one table, sorted by key.

    Strings are stored in the order of `entries`, keys are sorted, and a
    subtable name header is prepended when `header` is given.
    """
    offsets = {}
    position = 0
    for key, text in entries.items():
        offsets[key] = position
        position += 2 * (len(text) + 1)
    prefix = raw_name(header) if header is not None else b""
    return (
        prefix
        + key_chunk(sorted(offsets.items()))
        + data_chunk(*entries.values())
    )


def indexed_bytes(tables: dict[str, dict[str, str]]) -> bytes:
    """Return a valid indexed file for the given tables.

    Tables are aligned to 4 bytes, like the writer does, and the first table
    is `MAIN`.
    """
    index_size = HEADER.size + len(tables) * TABLE_ENTRY.size
    body = b""
    index = []
    for name, entries in tables.items():
        body += bytes(-(index_size + len(body)) % 4)
        index.append((name, index_size + len(body)))
        body += table_bytes(entries, None if name == "MAIN" else name)
    return table_chunk(index) + body


class NonSeekable(io.RawIOBase):
    """Provide a readable stream that cannot seek."""

    def __init__(self, data: bytes) -> None:
        super().__init__()
        self._buffer = io.BytesIO(data)

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return False

    def readinto(self, buffer) -> int:
        data = self._buffer.read(len(buffer))
        buffer[: len(data)] = data
        return len(data)


class Trickle(io.RawIOBase):
    """Provide a stream whose reads return at most a few bytes."""

    def __init__(self, data: bytes, step: int = 3) -> None:
        super().__init__()
        self._buffer = io.BytesIO(data)
        self._step = step

    def readable(self) -> bool:
        return True

    def readinto(self, buffer) -> int:
        data = self._buffer.read(min(len(buffer), self._step))
        buffer[: len(data)] = data
        return len(data)
