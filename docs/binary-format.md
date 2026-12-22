# GXT Binary Format

`gtatext` reads and writes the binary `.gxt` files of GTA III, Vice City, Liberty City Stories, and Vice City Stories. All integers are little-endian.

## Identifiers

Table names and key names are `uint8[8]` fields: 1 to 7 characters from `A-Z`, `0-9`, `_`, `@`, and `-`, followed by `0x00` bytes up to the end of the field. Lowercase letters are invalid on disk. `MAIN` is the reserved name of the first table.

## Chunks

`TABL`, `TKEY`, and `TDAT` chunks share an 8-byte header followed by the payload:

```text
Offset  Size  Type      Field
0x00    4     uint8[4]  magic    "TABL", "TKEY", or "TDAT"
0x04    4     uint32    size     Payload size in bytes
0x08    size  uint8[]   payload  Array of entries
```

The payload must not be empty, and `size` must be a multiple of the entry size of the chunk type (`12` for `TABL` and `TKEY`, `2` for `TDAT`).

## Layouts

A file starts with either a `TKEY` or a `TABL` chunk.

An unindexed file starts with the `TKEY` chunk and holds only `MAIN`:

```text
TKEY, TDAT
```

An indexed file starts with the `TABL` chunk:

```text
TABL
TKEY, TDAT                      MAIN, no name header
(padding) name TKEY, TDAT       subtable 1
(padding) name TKEY, TDAT       subtable 2
...
```

GTA III uses the unindexed layout. Vice City, Liberty City Stories, and Vice City Stories accept both.

Every subtable begins with an 8-byte name header, identical to its `TABL` name, immediately before its `TKEY` chunk. `MAIN` has no name header. Every table starts at an offset that is a multiple of 4, so zero bytes pad the end of the previous table. The reader ignores the bytes between the end of a table's `TDAT` chunk and the next table. Nothing follows the last `TDAT` chunk when writing.

Each table must lie within the range from its own offset to the offset of the next table, or to the end of the file for the last table.

## TABL

Each entry is 12 bytes:

```text
Offset  Size  Type      Field
0x00    8     uint8[8]  name    Table name
0x08    4     uint32    offset  Offset of the table from the start of the file
```

The first entry is `MAIN`, and its offset is the end of the `TABL` chunk, `8 + size`. Names must be unique. Offsets must be multiples of 4, strictly increasing, and smaller than the file size.

## TKEY

Each entry is 12 bytes:

```text
Offset  Size  Type      Field
0x00    4     uint32    offset  Offset of the string in the TDAT payload
0x04    8     uint8[8]  name    Key name
```

Entries are strictly sorted by key name in ASCII order, which also forbids duplicate keys within a table. Offsets must be unique and multiples of 2. Key names must be unique across all tables of the file.

## TDAT

The payload is an array of null-terminated strings of `uint16` glyph codes. Each string has at least one non-zero code, followed by `0x0000`. The last unit of the payload is a terminator. `TDAT` stores the strings in definition order, while `TKEY` is sorted by name.

Every `TKEY` offset must be the start of a string, and every string must be referenced by a `TKEY` entry. Empty strings are not stored: the reader rejects them, and the writer omits empty entries.

A glyph code is an index into the font of the game, not a Unicode value. The mapping between glyph codes and characters is supplied by a `GlyphCharmap`. The default maps `0x20-0x7F` to ASCII.

In the standard versions, any code in `0x0001-0xFFFF` is a glyph. In the Japanese versions, bit 15 (`0x8000`) is a flag instead: when set, a line break is allowed before the glyph. The glyph index then uses the low 15 bits, so the maximum is `0x7FFF`.

The reader keeps the order of `TDAT` for the entries of a table. Text decoding rules for whitespace and format tokens are described in the source syntax document.

## Writing

`MAIN` must be the first table of the collection. A table without non-empty entries is skipped, but `MAIN` must have at least one. A collection that is reduced to `MAIN` is written in the unindexed layout. Table offsets are padded with zero bytes.
