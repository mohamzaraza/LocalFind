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

## 2026-12-25 | Week 4 and Phase 1

### Architecture and migration

The default CLI now selects ranked FTS5 with native BM25. fulltext.py builds
a contentless virtual table ft(body, filename) with rowid equal to documents.id.
A regular FTS table would duplicate normalized text. External content would
require a view or extra columns to project JSON lines into compatible token
streams and keep them synchronized. Contentless FTS needs only the index and
SQLite shadow tables. The current whole-snapshot refresh can use delete-all.
Future per-file updates will need deliberate deletion semantics.

Opening a supported v1 snapshot checks schema, root, database integrity and
foreign keys, projects stored text, checks FTS integrity and compares IDs in
both directions before committing user_version 2. Existing tables are untouched.
Creation, migration and rebuild each use transactions. A failed index write
rolls back both representations. Reopening v2 validates definitions without
replaying migration. :check performs deeper checks on demand. Unknown versions
are rejected. The ID check does not prove every token is correct.

An independent migration check used storage.py, tokenizer.py and core.py
from commit be3163a to build a real v1 fixture. With both TXT sources moved
out of the temporary root, v2 retrieved two phrase hits and a new process
returned both saved documents for network. Automated tests also force rollback
and compare all five original tables before and after migration.

### Tokens and query grammar

The FTS projection uses ASCII x plus hexadecimal UTF-8 for each Python
normalized token. This preserves combining marks, compatibility forms and
prefixes across SQLite tokenizer versions. Tokens over 16000 bytes retain
that prefix plus a SHA-256 suffix to avoid FTS token truncation. A reserved z
between lines prevents cross-line phrases. Filenames include extension tokens.
Encoded lengths increase dictionary space. Line markers affect BM25 length.
The shared Python parser supplies distinct AND clauses and quoted phrases.
The ranked parser adds standalone trailing-star prefixes. Generated quoted
keys, fixed syntax and bound MATCH parameters prevent operator injection.

The bundled SQLite successfully ran snippet(), highlight() and bm25() in a
probe. Contentless columns cannot supply readable original text to snippet
or highlight. Stored character offsets instead give original spelling and
line references. ranked.py selects top IDs before loading their documents,
then returns metadata, highlight spans and an excerpt separate from terminal
presentation. One hit per document uses its first matching line. core.extract_lines
is the TXT extraction boundary for future readers.

### Scoring

For N documents, df documents containing term t, and tf body occurrences in d,
TF-IDF sums (1 + ln(tf)) * (1 + ln((N+1)/(df+1))) over distinct matching
normalized query terms. Zero frequency contributes zero. The logarithm dampens
repetition, smoothing avoids division by zero and the offset keeps ubiquitous
terms useful. A window count over one posting per term/document provides df.
Phrase terms score individually after filtering. Prefixes expand to distinct
vocabulary words. Repeating query words adds no extra weight. No length
normalization or filename weighting is applied.

For red in two of three files, IDF is 1 + ln(4/3) = 1.28768. One occurrence
scores 1.28768 and three score about 2.70235. A long catalog can win even
if a short guide is more useful.

Native SQLite bm25(ft,1.0,3.0) uses frequency saturation and document length
normalization. Lower native values are better, so the displayed score is
negated. Filename weight is configurable. A body-only MATCH gates eligibility.
A second MATCH scores both columns. Thus a name can help a qualifying document
but cannot qualify it alone. In a test a one-word document containing red
beats two reds plus 100 filler words under BM25. TF-IDF reverses that order.
Ties use document IDs. Scores are query-specific, never probabilities.

An early IN subquery caused expensive FTS row lookups. Two sequential MATCH
scans and a Python ID set reduced repeated seeks. Limits bound excerpt work.
Scores and candidate IDs still scale with match count. Broad prefixes can
expand many terms. The first test of integrity checking left an implicit
transaction open, fixed by enclosing the check in a connection context.

### Performance

Windows 11 build 26300, AMD64 Family 25 Model 68, 12 logical processors,
Python 3.13.7, SQLite 3.50.4. Run python -B benchmark.py. Deterministic
Week 3 TXT corpus, warmed file reads, one build per configuration, no forced
cache flush. All times in ms. Construction excludes schema opening. Migration
includes open and commit. Queries use the closed then reopened migrated DB.
Database sizes in bytes exclude transient journals.

| Files | RAM build | v1 build | v2 dual build | Migration | Reopen | v1 bytes | v2 fresh or migrated | Extra |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 100 | 49.2207 | 75.997 | 94.0921 | 29.4711 | 2.6761 | 212992 | 245760 | 32768 |
| 1000 | 395.8285 | 590.7318 | 782.6291 | 134.7905 | 2.535 | 1814528 | 1949696 | 135168 |

First pass in execution order. TF and BM are all matching documents, TF10
and BM10 cap displayed documents at ten. Older modes return all matching
lines. Prefix is ranked-only and uses an independent Python token reference.

| Files | Query | Scan | RAM | SQL | TF | TF10 | BM | BM10 |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 100 | network | 40.147 | .2725 | 1.5597 | 2.2278 | .8641 | 1.3871 | .5616 |
| 100 | 0 | 48.8207 | .0798 | .4559 | .4765 | .3907 | .4135 | .3555 |
| 100 | network security | 42.5932 | .2518 | 1.0876 | 1.3678 | .8423 | 1.5885 | .6354 |
| 100 | "computer network" | 39.2348 | .248 | 2.8551 | 2.0203 | .8389 | 2.4693 | .5706 |
| 100 | absent | 42.6858 | .0202 | .2394 | .2225 | .2087 | .1917 | .2336 |
| 100 | net* | - | - | - | 3.1845 | 1.1072 | 1.4243 | .5493 |
| 1000 | network | 375.9533 | 3.1114 | 13.952 | 14.7015 | 2.2817 | 14.4123 | 1.8995 |
| 1000 | 0 | 399.5016 | .0568 | .3925 | .4172 | .3151 | .277 | .2601 |
| 1000 | network security | 360.3826 | 2.8758 | 8.7653 | 9.6519 | 2.5495 | 8.0323 | 1.1665 |
| 1000 | "computer network" | 347.0457 | 2.1566 | 11.2734 | 13.3739 | 3.4609 | 11.712 | 1.6655 |
| 1000 | absent | 384.714 | .020 | .2264 | .2259 | .1932 | .1797 | .192 |
| 1000 | net* | - | - | - | 13.7016 | 2.3196 | 12.1018 | 2.2991 |

Five more passes. Each cell gives mean / median / nearest-rank p95 in ms.
Shared queries have 25 observations per engine per size. Prefix has five.

| Retrieval | 100 files | 1000 files |
| --- | --- | --- |
| Scan | 42.2373 / 41.7132 / 46.727 | 368.0409 / 361.2367 / 406.7499 |
| RAM | .2442 / .2731 / .5368 | 1.8434 / 2.2584 / 5.2201 |
| SQL | 1.2283 / 1.4083 / 2.4951 | 7.9091 / 8.0602 / 20.3236 |
| TF | 1.3088 / 1.456 / 2.5943 | 8.3074 / 9.687 / 20.0946 |
| BM | 1.4071 / 1.5978 / 2.76 | 7.7162 / 8.8958 / 18.3477 |
| TF10 | .6679 / .6807 / 1.381 | 1.8634 / 2.2533 / 4.54 |
| BM10 | .6121 / .6254 / 1.085 | 1.1765 / 1.354 / 2.7125 |
| Prefix TF | 2.2591 / 2.2944 / 2.6689 | 15.9134 / 13.8521 / 20.9867 |
| Prefix BM | 2.0085 / 1.7833 / 2.9627 | 15.113 / 13.4937 / 19.4588 |
| Prefix TF10 | .8316 / .7311 / 1.1131 | 2.7939 / 2.2415 / 4.0762 |
| Prefix BM10 | .8701 / .9998 / 1.088 | 1.9191 / 1.8942 / 2.1419 |

All 60 shared query rounds matched by document set. All 12 prefix rounds
matched the reference. Every limited list matched the first ten full hits.
Repeated observations are correlated and ordered. These small warm fixtures
cannot establish cold starts or long-term performance at scale.

### Relevance evaluation

Run python -B evaluate.py. Nine synthetic files, three fixed queries, with
two grade-2 useful guides per query. Grade 1 mentions and grade 0 unrelated
files are nonrelevant for binary metrics. Each cell gives top-one accuracy /
precision at five / reciprocal rank of first useful hit. Empty slots count
against precision. Only four files qualify per query, so 0.4 is the ceiling.

| Query | TF-IDF | BM25 |
| --- | --- | --- |
| backup | 0 / .4 / .5 | 1 / .4 / 1 |
| network security | 0 / .4 / .5 | 1 / .4 / 1 |
| "solar power" | 0 / .4 / .5 | 0 / .4 / .5 |
| Mean | 0 / .4 / .5 | .6667 / .4 / .8333 |

TF-IDF put the repetitive catalog first twice and won a tie for solar power
by traversal order. BM25 favored short topical guides on the first two
queries but ranked a brief itinerary first for solar power. Its exact phrase
did not occur in the filename solar.txt. This fixture checks ranking behavior,
not general real-world relevance.

### Phase 1 retrospective

Week 1 established local traversal, literal matching and safe error handling.
It works well for exact fragments but repeats all file I/O. Week 2 introduced
Unicode tokens, brute-force reference results, dictionaries, intersections and
positional phrases. RAM minimizes repeated full-result latency but needs a
rebuild after exit. Week 3 added keys, joins, transactions and persistent
snapshots, exchanging disk space and SQL overhead for fast reopening. Week 4
adds virtual tables, safe expression compilation, corpus statistics, rank
evaluation and limited excerpt retrieval. Keeping two disk indexes adds
7.45 percent to the 1000-file v1 size and increases construction time.
Manual refresh and unencrypted TXT snapshots remain limitations.

Phase 2 can feed new line extractors through core.extract_lines while keeping
the same query, ranking and presentation interfaces. Large documents, broad
prefixes, incremental updates and real relevance judgments need future work.
