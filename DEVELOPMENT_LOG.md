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
