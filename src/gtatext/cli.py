"""Convert Grand Theft Auto text files between GXT and TXT formats."""

import argparse
from collections.abc import Sequence
import importlib.resources
import io
import pathlib
import sys
import traceback
from typing import Final

import gtatext

PROG_NAME: Final = "gtatext-tool"
GXT2TXT: Final = "gxt2txt"
TXT2GXT: Final = "txt2gxt"
FILE_PREFIX: Final = "file:"
CHARMAP_SUFFIX: Final = ".toml"


def validate_input(file_path: pathlib.Path) -> pathlib.Path:
    """Return `file_path` if it is an existing regular file.

    Args:
        file_path: Path to check.

    Raises:
        FileNotFoundError: If the path does not exist.
        ValueError: If the path is not a regular file.
    """
    if not file_path.exists():
        raise FileNotFoundError(f"{str(file_path)!r} does not exist")
    if not file_path.is_file():
        raise ValueError(f"{str(file_path)!r} is not a regular file")

    return file_path


def _builtin_directory() -> importlib.resources.abc.Traversable:
    """Return the package directory that holds the built-in maps."""
    return importlib.resources.files("gtatext") / "builtin_maps"


def builtin_names() -> list[str]:
    """Return the sorted names of the built-in character maps."""
    return sorted(
        entry.name.removesuffix(CHARMAP_SUFFIX)
        for entry in _builtin_directory().iterdir()
        if entry.name.endswith(CHARMAP_SUFFIX)
    )


def load_builtin(name: str) -> gtatext.GlyphCharmap:
    """Load a built-in character map by name.

    Args:
        name: Name of a built-in map, as listed by `builtin_names()`.

    Returns:
        The parsed character map.

    Raises:
        ValueError: If the name is unknown.
        gtatext.GTATextError: If the map is invalid.
    """
    names = builtin_names()
    if name not in names:
        raise ValueError(
            f"unknown charmap {name!r} (built-in: {', '.join(names)}. "
            f"Use {FILE_PREFIX}PATH for a file)"
        )

    resource = _builtin_directory() / f"{name}{CHARMAP_SUFFIX}"
    with io.TextIOWrapper(resource.open("rb"), encoding="utf-8") as file_obj:
        return gtatext.GlyphCharmap.from_file(
            file_obj, file_name=f"built-in charmap {name!r}"
        )


def resolve_charmap(spec: str) -> gtatext.GlyphCharmap:
    """Return the character map named by `spec`.

    Args:
        spec: A built-in map name, or `file:PATH` for a TOML file.

    Returns:
        The loaded character map.

    Raises:
        ValueError: If the map is unknown or the path is not a regular file.
        gtatext.GTATextError: If the map is invalid.
    """
    if not spec.startswith(FILE_PREFIX):
        return load_builtin(spec)

    path_text = spec.removeprefix(FILE_PREFIX)
    if not path_text:
        raise ValueError(f"{FILE_PREFIX!r} must be followed by a path")
    file_path = validate_input(pathlib.Path(path_text))
    with file_path.open(encoding="utf-8-sig") as file_obj:
        return gtatext.GlyphCharmap.from_file(
            file_obj, file_name=str(file_path)
        )


def validate_output(
    file_path: pathlib.Path,
    allow_overwrite: bool = False,
) -> pathlib.Path:
    """Return `file_path` if it can be written.

    Args:
        file_path: Path to check.
        allow_overwrite: Accept a path that already exists as a regular file.

    Raises:
        FileExistsError: If the file exists and `allow_overwrite` is False.
        ValueError: If the path exists and is not a regular file.
    """
    if file_path.exists():
        if not file_path.is_file():
            raise ValueError(
                f"{str(file_path)!r} exists and is not a regular file"
            )
        if not allow_overwrite:
            raise FileExistsError(
                f"{str(file_path)!r} already exists. Use '-f' to overwrite"
            )

    return file_path


def convert_gxt2txt(
    gxt_path: pathlib.Path,
    txt_path: pathlib.Path,
    charmap: gtatext.GlyphCharmap,
) -> None:
    """Convert a GXT file to a GTA text source file.

    The output file is written only after the whole conversion succeeds.

    Args:
        gxt_path: GXT file to read.
        txt_path: Source file to write, encoded as UTF-8.
        charmap: Glyph mapping for the character codes of the GXT file.

    Raises:
        OSError: If a file cannot be read or written.
        errors.GTATextError: If the GXT file is malformed or cannot be
            converted.
    """
    with gxt_path.open("rb") as input_file:
        container = gtatext.GTAText.from_file(input_file, charmap)

    # Build the output first, so a failure cannot leave an empty file.
    output_text = io.StringIO()
    container.to_source_file(output_text)

    with txt_path.open("wt", encoding="utf-8", newline="\n") as output_file:
        output_file.write(output_text.getvalue())


def convert_txt2gxt(
    txt_path: pathlib.Path,
    gxt_path: pathlib.Path,
    charmap: gtatext.GlyphCharmap,
) -> None:
    """Convert a GTA text source file to a GXT file.

    The output file is written only after the whole conversion succeeds.

    Args:
        txt_path: Source file to read, encoded as UTF-8 with an optional BOM.
        gxt_path: GXT file to write.
        charmap: Glyph mapping for the character codes of the GXT file.

    Raises:
        OSError: If a file cannot be read or written.
        errors.GTATextError: If the source is malformed or cannot be
            converted.
    """
    with txt_path.open("rt", encoding="utf-8-sig") as input_file:
        container = gtatext.GTAText.from_source_file(input_file)

    # Build the output first, so a failure cannot leave an empty file.
    output_data = io.BytesIO()
    container.to_file(output_data, charmap)

    with gxt_path.open("wb") as output_file:
        output_file.write(output_data.getbuffer())


def format_error(error: Exception) -> str:
    """Format an error for the terminal, keeping source positions.

    Args:
        error: Error to format.

    Returns:
        The message of the error. A syntax error is preceded by a line break
        and shows the offending source line.
    """
    if isinstance(error, SyntaxError):
        return "\n" + "".join(traceback.format_exception_only(error)).rstrip()
    return str(error)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse command line arguments.

    Args:
        argv: Arguments to parse. Defaults to `sys.argv[1:]`.

    Returns:
        The parsed arguments.

    Raises:
        SystemExit: If the arguments are invalid, or help was requested.
    """
    parser = argparse.ArgumentParser(
        prog=PROG_NAME,
        description=(
            "Convert Grand Theft Auto text files between GXT and TXT formats."
        ),
    )
    subparsers = parser.add_subparsers(
        dest="command", required=True, metavar="COMMAND"
    )

    for command, source_label, target_label, suffix in (
        (GXT2TXT, "GXT", "TXT", ".txt"),
        (TXT2GXT, "TXT", "GXT", ".gxt"),
    ):
        subparser = subparsers.add_parser(
            command,
            help=f"convert a {source_label} file to a {target_label} file",
            description=(
                f"Convert a {source_label} file to a {target_label} file."
            ),
        )
        subparser.add_argument(
            "-c",
            "--charmap",
            metavar="MAP",
            help=(
                "character map, replacing the ASCII defaults: a built-in "
                f"name ({', '.join(builtin_names())}) or "
                f"{FILE_PREFIX}PATH for a TOML file with a "
                "[charmap] table and an optional [nobreak] table"
            ),
        )
        subparser.add_argument(
            "-f",
            "--force",
            action="store_true",
            help="overwrite OUTPUT if it already exists",
        )
        subparser.add_argument(
            "input",
            type=pathlib.Path,
            help=f"{source_label} file to read",
        )
        subparser.add_argument(
            "output",
            nargs="?",
            type=pathlib.Path,
            help=(
                f"{target_label} file to write (default: INPUT with the "
                f"extension replaced by {suffix})"
            ),
        )
        subparser.set_defaults(default_suffix=suffix)

    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the tool and return the process exit code.

    Args:
        argv: Command line arguments. Defaults to `sys.argv[1:]`.

    Returns:
        0 on success, or 1 after an error message was printed to stderr.
    """
    try:
        args = parse_args(argv)
        input_path = validate_input(args.input)
        output_path = args.output or input_path.with_suffix(args.default_suffix)
        if input_path.resolve() == output_path.resolve():
            raise ValueError("input and output are the same file")
        output_path = validate_output(output_path, allow_overwrite=args.force)

        charmap = gtatext.ASCII_GLYPH_CHARMAP
        if args.charmap is not None:
            charmap = resolve_charmap(args.charmap)

        if args.command == GXT2TXT:
            convert_gxt2txt(input_path, output_path, charmap)
        else:
            convert_txt2gxt(input_path, output_path, charmap)
    except (OSError, ValueError, gtatext.GTATextError) as error:
        print(f"{PROG_NAME}: error: {format_error(error)}", file=sys.stderr)
        return 1

    return 0
