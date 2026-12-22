# GXT Source Syntax

`gtatext` reads and writes GXT source files as plain text.

## Example

```text
start
TABLE1
TABLE2
end

[HELLO]
Hello, ~r~world~w~.

[ENTRY1:TABLE1]
First entry

[ENTRY2:TABLE2]
Second entry

[DUMMY]
THIS LABEL NEEDS TO BE HERE!!!
AS THE LAST LABEL DOES NOT GET COMPILED
```

## Tables

Table lists are optional and must appear at the beginning of the file. A `start ... end` sequence anywhere else is ordinary entry text. They are delimited by the lowercase keywords `start` and `end` and may contain only table names, separated by whitespace or comments. `MAIN` is implicit and must not be declared. Table names must be unique, and each declared table must contain at least one entry. Entries may belong to a table other than `MAIN` only if that table is declared.

## Entry Labels

Entry labels, for example, `[HELLO]` and `[ENTRY1:TABLE1]`, are enclosed in square brackets (`[` and `]`) and must occupy a single line. A label without a table name denotes an entry in `MAIN`. A label with a table name, separated from the key by a colon (`:`), denotes an entry in that table. Whitespace around the key, the colon, and the table name is ignored.

Keys and table names may contain only ASCII letters (`A-Z`, `a-z`), digits (`0-9`), underscores (`_`), at signs (`@`), and hyphens (`-`). They must contain between 1 and 7 characters and are normalized to uppercase, making them case-insensitive.

## Entry Text

Entry text follows its label and continues until the next unescaped `[` or the end of the file. It may be empty, but must not contain null characters. An unescaped `]` or `}` in entry text is an error.

### Whitespace

Whitespace in entry text, including line breaks, is collapsed. Each sequence of spaces, tabs, and line breaks becomes a single space, and leading and trailing whitespace is removed. For example, `Hello,   \n  world` becomes `Hello, world`. Comments are removed first, so `a {note} b` becomes `a b`.

### Comments

Comments are enclosed in `{` and `}`. They may appear in entry text, table lists, or between entries. Comments cannot nest or appear inside labels or format tokens. A comment in the middle of a word does not split it: `ab{x}cd` reads as `abcd`. Inside a comment, `\{` and `\}` are escaped (see Escaping), so they neither nest nor close it.

### Format Tokens

Format tokens, for example, `~r~Warning`, are enclosed in ASCII tildes (`~`) and may contain only ASCII letters (`A-Z`, `a-z`), digits (`0-9`), underscores (`_`), and spaces (` `). They must not be empty or contain line breaks.

### Escaping

The special characters `[`, `]`, `{`, and `}` can be escaped with a backslash (`\`) to be interpreted literally. Backslashes are processed from left to right: a backslash escapes the immediately following character only if it is one of these four special characters. Otherwise, it is treated literally. Backslashes are not escaped.

## Duplicate Entries

Keys must be unique across tables. A key defined in two different tables is an error. A subsequent definition of a key in the same table replaces its previous definition, even when the new text is empty. Keys are compared after normalization, so `[a]` and `[A]` are the same key.

## The last entry

The last entry is always discarded, whatever its name. It is not stored, its key does not count as defined, and it does not count as an entry of its table. Its text is still parsed, so syntax errors in it are reported. The writer always appends a `[DUMMY]` entry.
