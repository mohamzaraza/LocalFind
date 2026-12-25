# LocalFind

LocalFind searches UTF-8 TXT files recursively on Windows with Python 3.13
and its standard library. SQLite mode uses the bundled SQLite JSON functions.
All processing stays local. No service or model is required.

## Run from PowerShell

    python search.py
    python search.py --mode fts --ranking bm25 --limit 10
    python search.py --mode fts --ranking tfidf
    python search.py --filename-boost 5
    python search.py "C:\My Notes" --mode sqlite --db "C:\LocalFind\.localfind\notes.sqlite3"
    python search.py documents --mode indexed
    python search.py documents --mode brute
    python search.py documents --mode literal
    python search.py --help

The default root is documents beside search.py. FTS5 with BM25 is the default.
First launch creates a database and saves a snapshot. Later launches check the
schema and resolved directory, then reuse that snapshot without opening source
documents. The root directory must still exist. A different root gets a separate
default database. An explicitly selected file bound to another root is rejected.

- :fts selects ranked retrieval. :ranking bm25 or :ranking tfidf switches scoring.
  :limit 10 changes how many documents are shown (default 20).
- :check verifies database integrity, foreign keys, FTS structure and document IDs.
- :sqlite opens or reuses the saved snapshot. It can show old or removed text
  until refreshed. Use :sqlite then :rebuild after changes.
- :stats shows the active index details, including SQLite file size and UTC
  snapshot timestamp. Open, build and query durations are reported separately.
- :help lists commands.
- :indexed builds a fresh in-memory index.
- :rebuild in fts or sqlite refreshes both saved indexes transactionally.
  In live or RAM modes it builds and selects the RAM index for compatibility.
  RAM and disk snapshots are independent.
- :brute reads the current files for every query using the same word rules.
- :literal uses Week 1 case-insensitive substring search. Quotes are literal,
  spacing matters and matches do not overlap. The search.search API retains
  this behavior.
- :quit exits. Ctrl+C or end of input also exits at the prompt.

## Queries in fts, sqlite, indexed and brute modes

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

Only fts adds prefix syntax. Use datab* or "computer network" sec*.
A prefix is one unquoted word with one trailing star, separated by whitespace.
Malformed stars and quoted prefixes are rejected. Other punctuation separates
tokens. FTS limits input to 32768 characters, 128 distinct-clause tokens and
16000 UTF-8 bytes per normalized prefix. OR, AND and NEAR are ordinary words.
Raw SQLite query syntax is never executed. Earlier modes keep their star behavior.

### Reading ranked results

Each FTS row represents one document. Higher scores rank first, with ties in
discovery order. Scores are relative to the query and ranking method, without
probability units. All clauses must match content. A filename alone cannot
qualify a file. BM25 gives the filename a default weight of 3 against body
weight 1. Set --filename-boost from 0 to 100. Zero removes its frequency
contribution. Native corpus statistics still include the filename field.
TF-IDF uses only body posting counts and ignores that option.

The display gives rank, path, extension, bytes, UTC modification time, score,
total matching documents and displayed count. Occurrences count all matches
of each distinct clause across the document, including overlapping matches
and separate prefix clauses. One excerpt shows the first matching line.
Overlapping highlight ranges merge. Redirected output and plain terminals
use [[brackets]]. Set NO_COLOR to disable ANSI highlighting.

In the older modes each matching line shows its filename, relative path, one-based line number,
hit count and original text around the first hit. Dots mark clipping. Totals
show unique files and occurrences. Timing excludes display and input.
Invalid UTF-8 or unreadable files produce warnings and contribute no partial
hits. UTF-8 BOMs and mixed-case TXT extensions are supported. Symlink files
and nested symlink directories are skipped. Invalid roots exit with status 1.

## Migration and recovery

With FTS5 available, opening either saved mode automatically upgrades a
recognized version 1 database to version 2 once, using stored lines and names.
The upgrade preserves IDs, metadata and positional data. No source files are
read. Allow space for the new index and transaction journal. Back up important
snapshots with all connections closed before upgrading. Older LocalFind code
rejects version 2. On failure the schema transaction rolls back. Keep the
original database and companions, check free space and permissions, and use
a new --db path if recovery requires a fresh build. Unknown versions and
different roots are rejected.

If SQLite lacks FTS5, select --mode sqlite explicitly. It can query positional
data or build a version 1 database at a fresh path. Refreshing a version 2
snapshot requires FTS5. No automatic synchronization, extra formats or GUI.

## Local data and recovery

The database is **unencrypted**. It stores original lines, paths, metadata and
searchable terms. Anyone with file access may read them. Keep the project and
database in private local folders outside cloud sync. Terminal scrollback may
retain excerpts. LocalFind saves no query history.

The default is .localfind beside search.py with a filename derived from the
resolved root. Set LOCALFIND_DATA to change that directory, or pass --db with
a .sqlite3, .sqlite or .db filename. These files and SQLite sidecars are ignored
by Git in this project. Only TXT files are discovered.
Discovery skips nested .localfind, .git, __pycache__ and LOCALFIND_DATA
directories. Keep custom databases in a dedicated private local directory.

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
- fulltext.py builds the contentless FTS5 projection. ranking.py scores candidates.
  ranked.py retrieves limited original-text results. evaluate.py measures relevance.
- test_search.py, test_engine.py, test_storage.py and test_fts.py cover five modes.
- benchmark.py compares token engines. DEVELOPMENT_LOG.md explains the schema
  and measurements. documents/ holds private input, .localfind/ generated data.

## Verification

    python -B -m unittest -v
    python -B benchmark.py
    python -B evaluate.py

All three commands use temporary fixtures. See DEVELOPMENT_LOG.md for the design,
performance measurements and limitations.
