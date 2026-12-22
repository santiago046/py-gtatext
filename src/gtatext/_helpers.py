# SPDX-License-Identifier: MIT

"""Provide small helpers shared across the package."""

from collections.abc import Iterable, Sequence
import io
import re
from typing import Any, Final, Protocol, TypeVar

from gtatext import _constants

__all__ = (
    "claim_keys",
    "collapse_whitespace",
    "format_limited",
    "require_binary_stream",
    "require_text_stream",
)

_KeyT = TypeVar("_KeyT")
_ValueT_co = TypeVar("_ValueT_co", covariant=True)


class BinaryReader(Protocol):
    """Define the read-only subset of a binary stream used by the parsers."""

    def read(self, size: int = -1, /) -> bytes:
        """Read up to `size` bytes, or all remaining bytes if negative."""
        ...


class SupportsKeysAndGetItem(Protocol[_KeyT, _ValueT_co]):
    """Define the mapping-like protocol accepted by `dict.update`."""

    def keys(self) -> Iterable[_KeyT]:
        """Return the keys."""
        ...

    def __getitem__(self, key: _KeyT, /) -> _ValueT_co:
        """Return the value stored under `key`."""
        ...


# Matches exactly the strings that collapsing would change: any ASCII
# whitespace other than a space (a lone tab or line break becomes a space),
# two or more consecutive spaces, and a leading or trailing space.
_NEEDS_COLLAPSE: Final = re.compile(r"[\t\r\n\v\f]| {2}|^ | $")


def require_binary_stream(file_obj: Any) -> None:
    """Reject text streams passed to a binary reader or writer.

    Args:
        file_obj: Object to check.

    Raises:
        TypeError: If `file_obj` is a text stream.
    """
    if isinstance(file_obj, io.TextIOBase):
        raise TypeError(
            "file_obj must be a binary stream (open the file with mode 'rb' "
            f"or 'wb'), got {type(file_obj).__name__}"
        )


def require_text_stream(file_obj: Any) -> None:
    """Reject binary streams passed to a text reader or writer.

    Args:
        file_obj: Object to check.

    Raises:
        TypeError: If `file_obj` is a raw or buffered binary stream.
    """
    if isinstance(file_obj, (io.RawIOBase, io.BufferedIOBase)):
        raise TypeError(
            "file_obj must be a text stream (open the file with mode 'r' "
            f"or 'w'), got {type(file_obj).__name__}"
        )


def claim_keys(
    owner_by_key: dict[str, str],
    table_name: str,
    keys: Iterable[str],
) -> str | None:
    """Record the keys of a table unless another table already owns any.

    Args:
        owner_by_key: Map from each key seen so far to the table that owns it.
            Updated in place when no key is duplicated.
        table_name: Table claiming `keys`.
        keys: Keys of that table.

    Returns:
        A description of the duplicated keys and their owners, or None if there
        were none.
    """
    key_list = list(keys)
    duplicated = sorted(owner_by_key.keys() & set(key_list))
    if duplicated:
        return format_limited(
            [f"{key!r} (also in {owner_by_key[key]!r})" for key in duplicated]
        )

    owner_by_key.update(dict.fromkeys(key_list, table_name))
    return None


def format_limited(items: Sequence[str], limit: int = 5) -> str:
    """Join at most `limit` items, noting how many were left out.

    Args:
        items: Items to join with commas.
        limit: Maximum number of items to show.

    Returns:
        The joined items, followed by "(+N more)" when some were left out.
    """
    shown = ", ".join(items[:limit])
    remaining = len(items) - limit
    return f"{shown} (+{remaining} more)" if remaining > 0 else shown


def collapse_whitespace(value: str) -> str:
    """Collapse runs of ASCII whitespace into single spaces and strip them.

    Only space, tab, CR, LF, VT, and FF count as whitespace. Other Unicode
    whitespace is left untouched. Return `value` itself when it is already
    collapsed.

    Args:
        value: Text to collapse.

    Returns:
        `value` with each run of whitespace replaced by one space and without
        leading or trailing spaces.
    """
    if _NEEDS_COLLAPSE.search(value) is None:
        return value

    return _constants.ASCII_WHITESPACE_RUN.sub(" ", value).strip(" ")
