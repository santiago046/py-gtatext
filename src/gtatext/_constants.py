# SPDX-License-Identifier: MIT

"""Define constants shared by the GTA text readers and writers."""

import re
import string
import struct
from typing import Final

__all__ = (
    "ALLOWED_NAME_CHARS",
    "ALLOWED_TOKEN_CHARS",
    "ASCII_GLYPH_MAX_CODE",
    "ASCII_GLYPH_MIN_CODE",
    "ASCII_WHITESPACE_RUN",
    "CHUNK_DATA_ENTRY_STRUCT",
    "CHUNK_KEY_ENTRY_STRUCT",
    "CHUNK_MAGIC_DATA",
    "CHUNK_MAGIC_KEY",
    "CHUNK_MAGIC_TABLE",
    "CHUNK_TABLE_ENTRY_STRUCT",
    "DATA_TYPE_CHAR",
    "DUMMY_ENTRY_KEY",
    "DUMMY_ENTRY_TEXT",
    "ENDIANNESS",
    "IDENTIFIER_ENCODING",
    "KEY_NAME_BUFFER_SIZE",
    "MAIN_TABLE_NAME",
    "MAX_KEY_NAME_LENGTH",
    "MAX_TABLE_NAME_LENGTH",
    "TABLE_ALIGNMENT",
    "TABLE_NAME_BUFFER_SIZE",
    "TOKEN_MARKER",
)

# Character set & Identifier constraints
ALLOWED_NAME_CHARS: Final = frozenset(
    string.ascii_letters + string.digits + "_@-"
)
# Spaces should not be allowed, but LCS ITALIAN.GXT has a buggy `~ w~`
# never fixed or caught because the original compiler does not validate
# the token chars.
ALLOWED_TOKEN_CHARS: Final = frozenset(
    string.ascii_letters + string.digits + " _"
)
TOKEN_MARKER: Final = "~"
IDENTIFIER_ENCODING: Final = "ascii"

MAIN_TABLE_NAME: Final = "MAIN"
MAX_KEY_NAME_LENGTH: Final = 7
MAX_TABLE_NAME_LENGTH: Final = 7

# Text entries
ASCII_WHITESPACE_RUN: Final = re.compile(r"[ \t\r\n\v\f]+")

# On-disk binary field sizes including null-terminator
KEY_NAME_BUFFER_SIZE: Final = MAX_KEY_NAME_LENGTH + 1
TABLE_NAME_BUFFER_SIZE: Final = MAX_TABLE_NAME_LENGTH + 1

# Binary chunk magic bytes
ENDIANNESS: Final = "<"

CHUNK_MAGIC_TABLE: Final = b"TABL"
CHUNK_MAGIC_KEY: Final = b"TKEY"
CHUNK_MAGIC_DATA: Final = b"TDAT"

# Chunk binary layouts & alignment
DATA_TYPE_CHAR: Final = "H"
CHUNK_TABLE_ENTRY_STRUCT: Final = struct.Struct(
    f"{ENDIANNESS}{TABLE_NAME_BUFFER_SIZE}sI"
)
CHUNK_KEY_ENTRY_STRUCT: Final = struct.Struct(
    f"{ENDIANNESS}I{KEY_NAME_BUFFER_SIZE}s"
)
CHUNK_DATA_ENTRY_STRUCT: Final = struct.Struct(f"{ENDIANNESS}{DATA_TYPE_CHAR}")
TABLE_ALIGNMENT: Final = 4

# Glyph mapping constraints
ASCII_GLYPH_MIN_CODE: Final = 0x20
ASCII_GLYPH_MAX_CODE: Final = 0x7F

# Text source
DUMMY_ENTRY_KEY: Final = "DUMMY"
DUMMY_ENTRY_TEXT: Final = (
    "THIS LABEL NEEDS TO BE HERE!!!\nAS THE LAST LABEL DOES NOT GET COMPILED"
)
