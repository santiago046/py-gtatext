# SPDX-License-Identifier: MIT

"""Validate, normalize, and encode GTA text identifiers."""

from typing import Any, NoReturn

from gtatext import _constants
from gtatext import errors

_MAX_LENGTH_BY_KIND = {
    "key": _constants.MAX_KEY_NAME_LENGTH,
    "table": _constants.MAX_TABLE_NAME_LENGTH,
}

_BUFFER_SIZE_BY_KIND = {
    "key": _constants.KEY_NAME_BUFFER_SIZE,
    "table": _constants.TABLE_NAME_BUFFER_SIZE,
}

__all__ = (
    "encode_identifier",
    "normalize_identifier",
    "validate_raw_identifier",
)


def encode_identifier(name: str, kind: str = "key") -> bytes:
    """Encode an identifier into null-padded ASCII bytes.

    Args:
        name: Identifier to encode.
        kind: Identifier kind, either `"key"` or `"table"`.

    Returns:
        `name` as ASCII, padded with null bytes to the size of its buffer.

    Raises:
        ValueError: If `kind` is unsupported.
        errors.GTATextWriteError: If the name is not valid ASCII or leaves no
            room for the null terminator in its fixed-size buffer.
    """
    buffer_size = _BUFFER_SIZE_BY_KIND.get(kind)
    if buffer_size is None:
        raise ValueError(f"unsupported identifier kind: {kind!r}")

    try:
        encoded = name.encode(_constants.IDENTIFIER_ENCODING)
    except UnicodeEncodeError as error:
        raise errors.GTATextWriteError(
            f"{kind} name {name!r} is not valid "
            f"{_constants.IDENTIFIER_ENCODING}: {error}"
        ) from error
    if len(encoded) >= buffer_size:
        raise errors.GTATextWriteError(
            f"{kind} name {name!r} does not fit in {buffer_size - 1} bytes"
        )
    return encoded.ljust(buffer_size, b"\0")


def normalize_identifier(name: Any, kind: str) -> str:
    """Validate a string identifier and return its uppercase form.

    Args:
        name: Candidate identifier.
        kind: Identifier kind, either `"key"` or `"table"`.

    Returns:
        Normalized uppercase identifier.

    Raises:
        TypeError: If `name` is not a string.
        ValueError: If `kind` is unsupported, or if `name` is empty,
            exceeds the maximum length, or contains disallowed characters.
    """
    maximum = _MAX_LENGTH_BY_KIND.get(kind)
    if maximum is None:
        raise ValueError(f"unsupported identifier kind: {kind!r}")

    if (
        isinstance(name, str)
        and 0 < len(name) <= maximum
        and _constants.ALLOWED_NAME_CHARS.issuperset(name)
    ):
        return name.upper()

    _raise_invalid_identifier(name, kind, maximum)


def _raise_invalid_identifier(name: Any, kind: str, maximum: int) -> NoReturn:
    """Raise the error that describes why `name` is not a valid identifier."""
    label = f"{kind.capitalize()} name"
    if not isinstance(name, str):
        raise TypeError(f"{label} must be str, not {type(name).__name__}")
    if not name:
        raise ValueError(f"{label} cannot be empty")
    if len(name) > maximum:
        raise ValueError(
            f"{label} {name!r} exceeds maximum length of {maximum} characters"
        )
    invalid = set(name) - _constants.ALLOWED_NAME_CHARS
    raise ValueError(f"{label} {name!r} contains invalid characters: {invalid}")


def validate_raw_identifier(raw_name: bytes, context: str) -> str:
    """Validate and decode a null-terminated uppercase ASCII identifier.

    Args:
        raw_name: Fixed-size raw identifier buffer.
        context: Descriptive label used in error messages.

    Returns:
        Validated uppercase identifier string.

    Raises:
        errors.GTATextParseError: If the buffer lacks a null terminator, is
            empty, has non-zero padding after the terminator, fails decoding,
            contains disallowed characters, or includes lowercase letters.
    """
    null_index = raw_name.find(b"\0")
    if null_index == -1:
        _fail(context, "is not null-terminated")
    if null_index == 0:
        _fail(context, "is empty")

    if raw_name[null_index:].count(0) != len(raw_name) - null_index:
        _fail(context, "contains non-null data after null terminator")

    raw_prefix = raw_name[:null_index]
    try:
        name = raw_prefix.decode(_constants.IDENTIFIER_ENCODING)
    except UnicodeDecodeError as error:
        _fail(
            context,
            f"is not valid {_constants.IDENTIFIER_ENCODING}: {error}",
            cause=error,
        )

    if not _constants.ALLOWED_NAME_CHARS.issuperset(name):
        disallowed = sorted(set(name) - _constants.ALLOWED_NAME_CHARS)
        plural = "s" if len(disallowed) > 1 else ""
        _fail(context, f"contains forbidden character{plural}: {disallowed}")

    if name != name.upper():
        _fail(context, f"{name!r} contains lowercase characters")

    return name


def _fail(
    context: str, message: str, cause: BaseException | None = None
) -> NoReturn:
    raise errors.GTATextParseError(f"{context}: name {message}") from cause
