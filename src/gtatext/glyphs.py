# SPDX-License-Identifier: MIT

"""Map between glyph codes stored in TDAT and Python characters."""

from collections.abc import Iterator, Mapping
import re
import tomllib
import types
from typing import Any, Final, Self, TextIO, overload

from gtatext import _constants
from gtatext import _helpers
from gtatext import errors

__all__ = (
    "ASCII_GLYPH_CHARMAP",
    "GlyphCharmap",
)

_TEXT_DATA_MAXIMUM_CODE: Final = (
    1 << (_constants.CHUNK_DATA_ENTRY_STRUCT.size * 8)
) - 1

_CHARMAP_TABLE: Final = "charmap"
_NOBREAK_TABLE: Final = "nobreak"
_NOBREAK_CHARS_KEY: Final = "chars"
_BREAK_FLAG: Final = 0x8000
_HEX_INDEX_PATTERN: Final = re.compile(r"(?:0[xX])?[0-9A-Fa-f]+")


class GlyphCharmap(Mapping[int, str]):
    """Represent an immutable two-way mapping of glyph codes and characters.

    Look up an entry by integer glyph code or by single-character string.
    Iteration and `len()` cover the code-to-character pairs.

    Example:
        charmap[0x80]  # -> 'é'
        charmap['é']   # -> 0x80

    Attributes:
        code_to_char: Read-only mapping from glyph code to character.
        char_to_code: Read-only mapping from character to glyph code.
    """

    __slots__ = (
        "_char_to_code",
        "_code_to_char",
        "_raw_char_to_code",
        "_raw_code_to_char",
    )

    _code_to_char: types.MappingProxyType[int, str]
    _char_to_code: types.MappingProxyType[str, int]
    _raw_code_to_char: dict[int, str]
    _raw_char_to_code: dict[str, int]

    def __init__(self, code_to_char: Mapping[int, str]) -> None:
        """Initialize the mapping from glyph codes to characters.

        Args:
            code_to_char: Map from glyph codes to single-character strings.

        Raises:
            TypeError: If a glyph code is not an integer or a character is not a
                string.
            errors.GTATextError: If a glyph code is outside the valid range, a
                character does not have length 1, or a character is mapped to
                multiple glyph codes.
        """
        forward: dict[int, str] = {}
        reverse: dict[str, int] = {}

        for code, char in code_to_char.items():
            if not isinstance(code, int) or isinstance(code, bool):
                raise TypeError(
                    f"glyph code must be an int, got {type(code).__name__}"
                )
            if not 0 < code <= _TEXT_DATA_MAXIMUM_CODE:
                raise errors.GTATextError(
                    f"glyph code 0x{code:X} is outside the range "
                    f"0x1-0x{_TEXT_DATA_MAXIMUM_CODE:X}"
                )
            if not isinstance(char, str):
                raise TypeError(
                    f"glyph character must be a str, got {type(char).__name__}"
                )
            if len(char) != 1:
                raise errors.GTATextError(
                    f"glyph code 0x{code:X} must map to exactly one "
                    f"character, got {char!r}"
                )
            if char in reverse:
                existing_code = reverse[char]
                raise errors.GTATextError(
                    f"character {char!r} is mapped by both "
                    f"0x{existing_code:X} and 0x{code:X}"
                )
            forward[code] = char
            reverse[char] = code

        self._raw_code_to_char = forward
        self._raw_char_to_code = reverse
        self._code_to_char = types.MappingProxyType(forward)
        self._char_to_code = types.MappingProxyType(reverse)

    @classmethod
    def from_file(
        cls, file_obj: TextIO, *, file_name: str | None = None
    ) -> Self:
        """Load a character map from a TOML file.

        The `[charmap]` table maps hexadecimal glyph codes to single
        characters. The optional `[nobreak]` table lists, in `chars`, the
        characters before which the game never breaks a line. When `[nobreak]`
        is present, every other character gets the break flag `0x8000`, which
        allows a break before it, added to its glyph code.

        Only the Japanese version of the games honors the break flag. In other
        versions it produces invalid glyph codes.

        Example:
            [charmap]
            "0x0020" = " "
            "0x0041" = "A"
            "0x0093" = "あ"

            [nobreak]
            chars = [" ", "A"]

        Args:
            file_obj: Text stream that contains the TOML document.
            file_name: Name used as a prefix in error messages. Defaults to the
                `name` attribute of the stream.

        Returns:
            The loaded character map.

        Raises:
            TypeError: If the stream is not a text stream.
            errors.GTATextError: If the document is malformed or the resulting
                map is invalid.
        """
        _helpers.require_text_stream(file_obj)
        name = file_name or str(getattr(file_obj, "name", "<file>"))
        try:
            return cls(_read_toml_document(tomllib.loads(file_obj.read())))
        except (TypeError, ValueError, errors.GTATextError) as error:
            raise errors.GTATextError(f"{name}: {error}") from error

    @property
    def code_to_char(self) -> types.MappingProxyType[int, str]:
        """Return a read-only view mapping glyph codes to characters."""
        return self._code_to_char

    @property
    def char_to_code(self) -> types.MappingProxyType[str, int]:
        """Return a read-only view mapping characters to glyph codes."""
        return self._char_to_code

    @overload
    def __getitem__(self, key: int) -> str: ...

    @overload
    def __getitem__(self, key: str) -> int: ...

    def __getitem__(self, key: int | str) -> str | int:
        """Return the character for a glyph code, or the code for a character.

        Args:
            key: Glyph code or single-character string.

        Returns:
            Mapped character for an integer key, or mapped glyph code for a
            string key.

        Raises:
            TypeError: If `key` is neither an integer nor a string.
            KeyError: If the glyph code or character is not mapped.
        """
        if isinstance(key, int) and not isinstance(key, bool):
            try:
                return self._raw_code_to_char[key]
            except KeyError:
                raise KeyError(f"unmapped glyph code: 0x{key:X}") from None

        if isinstance(key, str):
            try:
                return self._raw_char_to_code[key]
            except KeyError:
                raise KeyError(f"unmapped character: {key!r}") from None

        raise TypeError(f"key must be int or str, got {type(key).__name__}")

    def __contains__(self, key: object) -> bool:
        """Return whether a glyph code or character is mapped."""
        if isinstance(key, int) and not isinstance(key, bool):
            return key in self._raw_code_to_char
        if isinstance(key, str):
            return key in self._raw_char_to_code
        return False

    def __iter__(self) -> Iterator[int]:
        """Iterate over mapped glyph codes in insertion order."""
        return iter(self._raw_code_to_char)

    def __len__(self) -> int:
        """Return the number of mapped glyph codes."""
        return len(self._raw_code_to_char)

    def __repr__(self) -> str:
        """Return a string representation of the mapping."""
        entries = ", ".join(
            f"0x{code:02X}: {char!r}"
            for code, char in self._raw_code_to_char.items()
        )
        return f"{self.__class__.__name__}({{{entries}}})"

    def __eq__(self, other: object) -> bool:
        """Compare with another glyph charmap or code-to-character mapping."""
        if isinstance(other, GlyphCharmap):
            return self._raw_code_to_char == other._raw_code_to_char
        if isinstance(other, Mapping):
            return self._raw_code_to_char == other
        return NotImplemented


def _read_toml_document(document: Mapping[str, Any]) -> dict[int, str]:
    """Return the glyph codes of a TOML document, with break flags applied."""
    unknown = sorted(document.keys() - {_CHARMAP_TABLE, _NOBREAK_TABLE})
    if unknown:
        raise ValueError(f"unknown top-level entries: {unknown}")

    entries = document.get(_CHARMAP_TABLE)
    if not isinstance(entries, dict) or not entries:
        raise ValueError(f"missing or empty [{_CHARMAP_TABLE}] table")

    code_to_char: dict[int, str] = {}
    for key, char in entries.items():
        if not _HEX_INDEX_PATTERN.fullmatch(key):
            raise ValueError(
                f"[{_CHARMAP_TABLE}] {key!r}: expected a hexadecimal glyph code"
            )
        code = int(key, 16)
        if not isinstance(char, str) or len(char) != 1:
            raise ValueError(
                f"[{_CHARMAP_TABLE}] {key!r}: expected a single character, "
                f"got {char!r}"
            )
        if code in code_to_char:
            raise ValueError(
                f"[{_CHARMAP_TABLE}] {key!r}: glyph code 0x{code:X} is "
                "defined more than once"
            )
        code_to_char[code] = char

    nobreak_chars = _read_nobreak_chars(document.get(_NOBREAK_TABLE))
    if nobreak_chars is None:
        return code_to_char

    missing = sorted(nobreak_chars - set(code_to_char.values()))
    if missing:
        raise ValueError(
            f"[{_NOBREAK_TABLE}] characters missing from "
            f"[{_CHARMAP_TABLE}]: {missing}"
        )
    too_large = sorted(code for code in code_to_char if code >= _BREAK_FLAG)
    if too_large:
        raise ValueError(
            f"[{_CHARMAP_TABLE}] glyph code 0x{too_large[0]:X} collides with "
            f"the break flag 0x{_BREAK_FLAG:X}"
        )

    return {
        (code if char in nobreak_chars else code | _BREAK_FLAG): char
        for code, char in code_to_char.items()
    }


def _read_nobreak_chars(table: Any) -> frozenset[str] | None:
    """Return the `[nobreak]` characters, or None if the table is absent."""
    if table is None:
        return None
    if not isinstance(table, dict) or table.keys() != {_NOBREAK_CHARS_KEY}:
        raise ValueError(
            f"[{_NOBREAK_TABLE}] must contain only the key "
            f"{_NOBREAK_CHARS_KEY!r}"
        )

    chars = table[_NOBREAK_CHARS_KEY]
    if not isinstance(chars, list) or not all(
        isinstance(char, str) and len(char) == 1 for char in chars
    ):
        raise ValueError(
            f"[{_NOBREAK_TABLE}] {_NOBREAK_CHARS_KEY!r} must be a list of "
            "single characters"
        )
    if len(set(chars)) != len(chars):
        duplicated = sorted({char for char in chars if chars.count(char) > 1})
        raise ValueError(
            f"[{_NOBREAK_TABLE}] {_NOBREAK_CHARS_KEY!r} repeats characters: "
            f"{duplicated}"
        )
    return frozenset(chars)


ASCII_GLYPH_CHARMAP = GlyphCharmap(
    {
        code: chr(code)
        for code in range(
            _constants.ASCII_GLYPH_MIN_CODE, _constants.ASCII_GLYPH_MAX_CODE + 1
        )
    }
)
