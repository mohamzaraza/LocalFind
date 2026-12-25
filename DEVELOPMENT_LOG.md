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
