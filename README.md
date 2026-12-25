# LocalFind

LocalFind searches UTF-8 TXT files recursively on Windows with Python 3.13
and its standard library. SQLite mode uses the bundled SQLite JSON functions.
All processing stays local. No service or model is required.

## Run from PowerShell

    python search.py
    python search.py "C:\My Notes" --mode sqlite --db "C:\LocalFind\.localfind\notes.sqlite3"
    python search.py documents --mode indexed
    python search.py documents --mode brute
    python search.py documents --mode literal
    python search.py --help

The default root is documents beside search.py. SQLite is the default mode.
First launch creates a database and saves a snapshot. Later launches check the
schema and resolved directory, then reuse that snapshot without opening source
documents. The root directory must still exist. A different root gets a separate
default database. An explicitly selected file bound to another root is rejected.

- :sqlite opens or reuses the saved snapshot. It can show old or removed text
  until refreshed. Use :sqlite then :rebuild after changes.
- :stats shows the active index details, including SQLite file size and UTC
  snapshot timestamp. Open, build and query durations are reported separately.
- :help lists commands.
- :indexed builds a fresh in-memory index.
- :rebuild in any non-SQLite mode builds and selects the RAM index for
  compatibility. Neither snapshot automatically updates the other.
- :brute reads the current files for every query using the same word rules.
- :literal uses Week 1 case-insensitive substring search. Quotes are literal,
  spacing matters and matches do not overlap. The search.search API retains
  this behavior.
- :quit exits. Ctrl+C or end of input also exits at the prompt.

## Queries in sqlite, indexed and brute modes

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

## Local data and recovery

The database is **unencrypted**. It stores original lines, paths, metadata and
searchable terms. Anyone with file access may read them. Keep the project and
database in private local folders outside cloud sync. Terminal scrollback may
retain excerpts. LocalFind saves no query history.

The default is .localfind beside search.py with a filename derived from the
resolved root. Set LOCALFIND_DATA to change that directory, or pass --db with
a .sqlite3, .sqlite or .db filename. These files and SQLite sidecars are ignored
by Git in this project. Only TXT files are discovered.

To remove a snapshot, use :stats in SQLite mode to identify the exact database,
close all LocalFind and SQLite sessions, then remove only that generated file
and its matching -journal, -wal or -shm companions if present. Leave the
document directory intact. This is ordinary deletion, not secure erasure.
Next launch builds again. Switching modes or rebuilding does not erase backups.

On schema, corruption or root errors, keep the database and companions together,
check the selected directory and try a fresh --db path. For locking errors,
close competing writers and retry. A first build with some readable files saves
warnings for skipped files. If every attempted read fails, the build stops.
Any read error on refresh aborts replacement. Correct the source problem and
retry :rebuild. A valid empty directory can produce an empty snapshot.

## Project map

- search.py handles the CLI and literal search.
- core.py discovers and reads files and defines results. tokenizer.py parses queries.
- engine.py implements live token scans, RAM indexing and shared position checks.
- storage.py owns schema, writes and SQL lookups. persistent.py runs saved queries.
- test_search.py, test_engine.py and test_storage.py cover all four modes.
- benchmark.py compares token engines. DEVELOPMENT_LOG.md explains the schema
  and measurements. documents/ holds private input, .localfind/ generated data.

## Verification

    python -B -m unittest -v
    python -B benchmark.py

Both commands use temporary fixtures. See DEVELOPMENT_LOG.md for the design,
performance measurements and limitations.
