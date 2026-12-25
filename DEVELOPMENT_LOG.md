# Development log

## 2026-12-25 | Week 1

Replaced the single-query script with an interactive CLI and reusable search
functions. Added directory selection, recursive TXT discovery, line excerpts,
counts, timing, error reporting, documentation and nine regression tests.

### Decisions and concepts

- os.walk provides a directory error callback. Sorting gives repeatable output.
  The walker leaves directory symlinks unfollowed and discovery skips file symlinks.
- A context manager closes each read-only stream, including after a decoding
  error. Buffering matches until the file finishes prevents partial counts.
- re.escape keeps user input literal. IGNORECASE matches against original text,
  and finditer yields non-overlapping spans for counting and excerpt selection.
- Dataclasses separate result data from terminal output. The main guard allows
  imports without prompting. perf_counter measures elapsed scan time.
- TemporaryDirectory isolates tests. Mocks simulate permission failures
  independently of the privileges of the test runner.

### Limits

Each query scans every eligible file. Memory grows with the longest line and
the number of matching lines. One excerpt per line may omit later hits.
Only UTF-8 TXT and single-line substring queries are supported. No Unicode
normalization, whole-word mode, ranking, index, database or GUI is included.
The terminal may retain excerpts in scrollback.

### Verification

Python 3.13.7 on Windows passed nine unittest cases. Interactive checks covered
sample searches, repeated prompts, no results, a custom root, blank input and
a missing directory. The three sample documents retained their original hashes.

## 2026-12-25 | Week 2

The existing working tree contained Week 1 and local data exclusions. Committed
that baseline after nine passing tests. Added eleven tests for the engines,
Unicode, invalid input, errors, snapshot behavior and mode switching.

### Design

- core.py shares traversal, validation, excerpts and result types. search.py
  owns the CLI and preserves the original literal API.
- tokenizer.py retains source offsets before normalizing words. parse converts
  input into unique required token sequences.
- engine.py reads each file completely before publishing hits. Brute force
  checks token slices directly. Index maps each term to document IDs, then
  line numbers and zero-based positions with original character spans.
  Search intersects document IDs starting with the rarest term, verifies
  adjacent positions on the same line, then emits results in traversal order.
- The snapshot stores text and postings in RAM proportional to input and
  token count. Rebuilding can briefly hold two snapshots. Brute force buffers
  one document plus results. No file watcher, ranking, stemming or language
  segmentation is provided. Terminal scrollback may retain excerpts.

### Benchmark on Windows, Python 3.13.7

Run python -B benchmark.py. Deterministic temporary TXT files have eight
base lines plus network and security lines selected by divisibility by 2
and 3. Median of three builds and five timed calls per query. Times in ms
include query parsing and result construction. Scan includes discovery and
reading. Lookup excludes building. No display, fixture generation or forced
OS cache flush. Every run compared full match lists and checked for errors.

| Files | Tokens | Build |
| ---: | ---: | ---: |
| 100 | 5,886 | 60.958 |
| 1,000 | 58,836 | 465.315 |

| Files | Query | Matching files | Scan | Lookup | Scan / lookup |
| ---: | --- | ---: | ---: | ---: | ---: |
| 100 | network | 67 | 40.610 | 0.3498 | 116.1x |
| 100 | network security | 34 | 40.810 | 0.2756 | 148.1x |
| 100 | "computer network" | 50 | 37.767 | 0.2764 | 136.6x |
| 100 | absent | 0 | 37.315 | 0.0203 | 1838.2x |
| 1000 | network | 667 | 370.387 | 3.0112 | 123.0x |
| 1000 | network security | 334 | 392.625 | 2.4621 | 159.5x |
| 1000 | "computer network" | 500 | 440.122 | 2.5392 | 173.3x |
| 1000 | absent | 0 | 389.328 | 0.0206 | 18899.4x |

One scan was cheaper than building for a single query in these measurements.
Repeated queries amortized the cost by the second search. Missing terms
require no document inspection in the index. Small synthetic files emphasize
file-open overhead. Results vary with storage, cache state and corpus size.

## 2026-12-25 | Week 3

Added a default SQLite mode with explicit refresh, directory binding, statistics,
restart reuse and a separate query module. All three older engines remain.
Shared extraction now lives in core.py. The original interactive test supplies
a temporary database path to keep the default mode isolated.

### Relational design (schema version 1)

One file represents one root. This keeps deletion, portability and collection
isolation simple. PRAGMA user_version and the stored schema definitions are
checked on open. The connection enforces foreign keys and disables trusted
schema features.

| Table | Keys and responsibility |
| --- | --- |
| collection | Singleton primary key, unique resolved root, UTC build start and read warnings |
| documents | Integer ID in traversal order, collection FK, unique relative path, filename, extension, byte size, nanosecond mtime and JSON array of original lines |
| terms | Integer ID and unique normalized word |
| postings | Composite term and document primary key, both foreign keys, positive frequency |
| positions | Composite posting FK plus one-based line and zero-based token offset form the key. Start and end are original character offsets |

Documents and terms have a many-to-many relationship through postings. A
posting has one position row per occurrence. The term-first primary key
supports vocabulary lookups. A reverse index supports document cascades.
The two composite-key tables use WITHOUT ROWID to avoid extra row identifiers.
Storing lines as one payload keeps excerpt retrieval simple and preserves empty
lines. A match loads the whole matching document. The document ID can later
serve as a full-text row ID without changing the CLI or result model.

### Writes, reads and failure handling

Schema initialization is transactional. A collection row marks a completed
build only after commit. BEGIN IMMEDIATE reserves the writer before replacement.
Integrity and foreign-key checks precede removal of the old collection inside
the transaction. Cascades remove documents, postings and positions. New rows
and vocabulary commit together. Exceptions including Ctrl+C roll back. Failed
initial builds leave no ready snapshot. First builds may retain partial coverage
with persistent warnings. Rebuilds reject read errors to protect prior results.

A read transaction spans each query. A bound JSON array supplies distinct words
to json_each without interpolating query text into SQL. Unique vocabulary and
posting keys let GROUP BY and HAVING count matching terms per document. Ordered
candidate IDs preserve Week 2 traversal order. Indexed lookups retrieve only
requested positions for one candidate at a time. Shared Python logic checks
adjacency and counts overlaps before fetching original lines for excerpts.

### Validation and problems resolved

Windows Python 3.13.7 with SQLite 3.50.4 passed 20 baseline and 19 new tests.
A fresh process found a stored term after the source was renamed out of TXT
discovery. A separate test blocked Python source opens and traversal. An
interruption after inserting replacement data preserved the old snapshot.
Redirected Windows output originally failed on combining marks. The CLI now
escapes characters unsupported by the output encoding. The sandbox permits
workspace writes but reserves Git metadata writes for approved Git commands.

### Benchmark on Windows

Run python -B benchmark.py. Same synthetic datasets and query order as Week 2.
The initial trial highlighted file cache variability. Four fresh builds per
engine alternate construction order. Build figures are medians. SQLite build
excludes opening and schema setup. Reopen includes connection and validation
after closing the fourth file. Size is the main database in bytes. Times are ms.

| Files | RAM build | SQLite build | SQLite reopen | Bytes |
| ---: | ---: | ---: | ---: | ---: |
| 100 | 42.2917 | 68.0875 | 2.4487 | 212992 |
| 1000 | 511.5718 | 709.5912 | 3.8031 | 1814528 |

First pass after reopen, with no forced operating system cache flush.

| Files | Query | Scan | RAM | SQLite |
| ---: | --- | ---: | ---: | ---: |
| 100 | network | 41.4223 | 0.3812 | 1.7411 |
| 100 | network security | 35.4368 | 0.3342 | 0.8528 |
| 100 | "computer network" | 35.1197 | 0.2972 | 1.4894 |
| 100 | absent | 34.7382 | 0.0205 | 0.2329 |
| 1000 | network | 441.2141 | 4.1262 | 14.5756 |
| 1000 | network security | 438.9534 | 5.5621 | 8.1732 |
| 1000 | "computer network" | 378.6807 | 2.9552 | 11.4024 |
| 1000 | absent | 405.8749 | 0.0178 | 0.2593 |

Repeated latency across five more passes, 20 observations per engine per size.

| Files | Engine | Mean | Median |
| ---: | --- | ---: | ---: |
| 100 | Scan | 38.53911 | 37.16655 |
| 100 | RAM | 0.28233 | 0.28710 |
| 100 | SQLite | 1.22797 | 1.27540 |
| 1000 | Scan | 450.62502 | 452.31480 |
| 1000 | RAM | 3.14947 | 3.81165 |
| 1000 | SQLite | 11.60101 | 14.59430 |

All 48 result sets agreed across three engines, including paths, excerpts,
line numbers and counts. RAM had the lowest repeated latency. SQLite pays for
SQL, position retrieval and text decoding but reopens much faster than a RAM
rebuild. File size includes original text and positional data. Opening excludes
CLI statistics and output. These small synthetic fixtures do not measure
large-document memory use or cold disk access.

### Limits

Snapshots are unencrypted, manual and TXT-only. Keep generated data private.
RAM during construction includes the vocabulary and current document. The CLI
requires an existing root. No automatic synchronization, ranking or FTS.
