# LocalFind

Search local UTF-8 TXT files recursively with Python 3.10+ and the standard
library. No network, persistent index or query history is needed.

    python search.py
    python search.py "C:\My Notes" --mode brute
    python search.py documents/college --mode literal

The default root is documents beside search.py. Indexed mode builds a snapshot
at startup and reports files, vocabulary size, token count and build time.
Switch modes at the prompt with these commands.

- :indexed builds a fresh in-memory index and searches it.
- :rebuild refreshes the snapshot and selects indexed mode. Use after edits,
  additions, deletions or permission changes. Old text remains searchable until
  refreshed or the process exits.
- :brute reads the current files for every query using the same word rules.
- :literal uses Week 1 case-insensitive substring search. Quotes are literal,
  spacing matters and matches do not overlap. The search.search API retains
  this behavior.
- :quit exits. Ctrl+C or end of input also exits at the prompt.

## Queries in indexed and brute modes

| Input | Meaning |
| --- | --- |
| network | Whole word, excluding networks |
| computer network | Both words anywhere in one document, in either order |
| "computer network" | Adjacent words in order on one line |
| "computer network" security | Phrase plus a required word anywhere in the file |

Use spaces for AND. The word AND itself is a search term. Double quotes group
phrases. Empty clauses in quotes, unmatched quotes and queries without words
produce a prompt to try again. Distinct clauses are counted once each, including
all their occurrences in qualifying files. Overlapping phrases count.

Tokens start with Unicode letters or numbers and may include combining marks.
Punctuation, underscores and whitespace separate tokens. NFKC normalization
and case folding preserve accents but allow STRASSE to match Straße. Quoted
phrases compare tokens, so computer-network matches "computer network".

Each matching line shows its filename, relative path, one-based line number,
hit count and original text around the first hit. Dots mark clipping. Totals
show unique files and occurrences. Timing excludes display and input.
Invalid UTF-8 or unreadable files produce warnings and contribute no partial
hits. UTF-8 BOMs and mixed-case TXT extensions are supported. Symlink files
and nested symlink directories are skipped. Invalid roots exit with status 1.

## Verification

    python -B -m unittest -v
    python -B benchmark.py

Both commands use temporary fixtures. See DEVELOPMENT_LOG.md for the design,
performance measurements and limitations.
