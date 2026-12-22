# gtatext

Read and write Grand Theft Auto text (GXT) files from Python or the command line, and convert them to and from a plain-text source format.

It requires Python 3.12 or newer. There are no runtime dependencies.

## Install

`gtatext` is not published on PyPI. Install it from GitHub or from a release file.

From the repository:

```sh
pip install git+https://github.com/santiago046/py-gtatext
```

From a release, using the wheel attached to the [latest release](https://github.com/santiago046/py-gtatext/releases/latest):

```sh
pip install gtatext-1.0.0-py3-none-any.whl
```

From a local checkout:

```sh
git clone https://github.com/santiago046/py-gtatext
cd py-gtatext
pip install .
```

Each of these installs the `gtatext` package and the `gtatext-tool` command. The tool can also be run as `python -m gtatext`.

## Supported files

A binary GXT file is either:

- **Unindexed:** used by GTA III and also supported on Vice City, Liberty City Stories and Vice City Stories. It starts with a `TKEY` chunk and holds only the `MAIN` table.
- **Indexed:** used by Vice City, Liberty City Stories and Vice City Stories. It starts with a `TABL` chunk that lists `MAIN` and named subtables.

Both layouts use the standard 12-byte `TKEY` entries and little-endian 16-bit glyph codes. Files with other entry layouts or byte order are not supported. The binary layouts are documented in [`docs/binary-format.md`](docs/binary-format.md).

Text is ASCII unless a [character map](#character-maps) supplies the glyph codes of the game's font.

## Command line

```sh
gtatext-tool gxt2txt [-c MAP] [-f] INPUT.gxt [OUTPUT.txt]
gtatext-tool txt2gxt [-c MAP] [-f] INPUT.txt [OUTPUT.gxt]
```

| Option | Meaning |
|---|---|
| `-c`, `--charmap MAP` | Character map that replaces the ASCII default: a built-in name or `file:PATH` |
| `-f`, `--force` | Overwrite `OUTPUT` if it exists |

Without `OUTPUT`, the input name with the extension replaced by `.txt` or `.gxt` is used. Source files are read as UTF-8 (a BOM is accepted) and written as UTF-8. Errors in a source file are reported with the file name, line and column. The output file is written only after the whole conversion succeeds.

### Character maps

Built-in maps:

| Name | Font |
|---|---|
| `lcs-psp` | Grand Theft Auto: Liberty City Stories (PSP), standard |
| `lcs-psp-jp` | Grand Theft Auto: Liberty City Stories (PSP), Japanese |

A map file is TOML. `[charmap]` maps hexadecimal glyph codes to characters. The optional `[nobreak]` table lists the characters before which the game never breaks a line. When it is present, every other character is stored with the `0x8000` break flag.

Only the Japanese version of the game honors the break flag. Do not use `[nobreak]` for other versions: the flagged glyph codes cause issues there.

```toml
[charmap]
"0x0020" = " "
"0x0041" = "A"
"0x0093" = "あ"

[nobreak]
chars = [" ", "A"]
```

Use it with `-c file:MYMAP.toml`.

## Library

`GTAText` maps table names to `GTATextTable` objects, and `GTATextTable` maps keys to text. Both behave like dictionaries.

### Reading and writing files

```python
import gtatext

# Binary GXT
with open("FRENCH.GXT", "rb") as input_file:
    text = gtatext.GTAText.from_file(input_file)

with open("OUTPUT.GXT", "wb") as output_file:
    text.to_file(output_file)

# Plain-text source
with open("FRENCH.TXT", "r", encoding="utf-8") as source_file:
    text = gtatext.GTAText.from_source_file(source_file)

with open("OUTPUT.TXT", "w", encoding="utf-8") as output_source:
    text.to_source_file(output_source)
```

`to_file` writes an unindexed file when the collection holds only `MAIN`, and an indexed file otherwise.

For non-ASCII text, pass a `GlyphCharmap` as the second argument of `from_file` and `to_file`:

```python
glyph_charmap = gtatext.GlyphCharmap({**gtatext.ASCII_GLYPH_CHARMAP, 0xA9: "é"})
```

`GlyphCharmap.from_file` loads the same TOML format as the command line tool, including the `[nobreak]` break flag handling:

```python
with open("map.toml", encoding="utf-8") as map_file:
    glyph_charmap = gtatext.GlyphCharmap.from_file(map_file)
```

### Working with tables

```python
text = gtatext.GTAText(
    {"MAIN": gtatext.GTATextTable({"hello": "Hello,   world"})}
)

text["MAIN"]["BYE"] = "Goodbye"
text.setdefault("MISSION")["TITLE"] = "First mission"

print(text["main"]["HELLO"])  # Hello, world
print("NOPE" in text["MAIN"])  # False
print(text["MAIN"].get("NOPE", "missing"))  # missing

for table_name, table in text.items():
    for key, value in table.items():
        print(table_name, key, value)

del text["MAIN"]["BYE"]

text["MAIN"]["TOO_LONG_KEY"] = "x"  # ValueError: exceeds 7 characters
text["MAIN"]["BAD"] = "~r"  # ValueError: unclosed format token
```

Keys and table names are case-insensitive and normalized to upper case, with at most 7 characters. Text is validated and has its whitespace collapsed when stored. Read, write and source errors derive from `GTATextError`.

## Source format

The plain-text source format is described in [`docs/source-syntax.md`](docs/source-syntax.md).

## Development

```sh
PYTHONPATH=src python -m unittest discover -s tests
```

## AI-assisted development

LLMs were used as development tools during this project's development, primarily to help maintain code organization and consistency. Generated code was reviewed before being incorporated into the project.

## To Do

* Add more builtin character maps.

## License

MIT. See `LICENSE`.
