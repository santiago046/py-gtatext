"""Read and write GTA text files using TABL, TKEY, and TDAT chunks.

Text is ASCII-only unless a `GlyphCharmap` supplies the glyph codes of a game
font:

    glyph_charmap = GlyphCharmap({**ASCII_GLYPH_CHARMAP, 0xA9: "é"})

    with open("FRENCH.GXT", "rb") as input_file:
        text = GTAText.from_file(input_file, glyph_charmap)

    text["MAIN"]["HELLO"] = "Café"

    with open("OUTPUT.GXT", "wb") as output_file:
        text.to_file(output_file, glyph_charmap)

`GTAText` also reads and writes the plain-text GTA Text Source format:

    with open("FRENCH.TXT", "r", encoding="utf-8") as source_file:
        text = GTAText.from_source_file(source_file)

    with open("OUTPUT.TXT", "w", encoding="utf-8") as output_source:
        text.to_source_file(output_source)
"""

from gtatext.container import GTAText
from gtatext.errors import GTATextAlignmentError
from gtatext.errors import GTATextError
from gtatext.errors import GTATextParseError
from gtatext.errors import GTATextSourceParseError
from gtatext.errors import GTATextWriteError
from gtatext.glyphs import ASCII_GLYPH_CHARMAP
from gtatext.glyphs import GlyphCharmap
from gtatext.tables import GTATextTable

__all__ = (
    "ASCII_GLYPH_CHARMAP",
    "GTAText",
    "GTATextAlignmentError",
    "GTATextError",
    "GTATextParseError",
    "GTATextSourceParseError",
    "GTATextTable",
    "GTATextWriteError",
    "GlyphCharmap",
)
