# LocalFind

LocalFind is a local-first document search project. Week 1 provides an interactive
TXT search tool using only the Python standard library. It opens documents for
reading and sends nothing over the network. It saves no queries, results or index.

## Run

Use Python 3.10 or newer. From the project directory in PowerShell, run

    python search.py

The default folder is documents beside search.py, even if you launch the script
from another working directory. To select another folder, pass its path at startup.
Quote paths containing spaces.

    python search.py documents/college
    python search.py "C:\My Notes"

At the prompt, type a word or phrase without quotes and press Enter. Try
computer network with the default samples. It matches networking.txt on lines
1 and 3, including the substring in networks. Enter another query to search again.
Type :quit or press Ctrl+C to exit.

## Reading results

- Each row shows filename, path relative to the selected folder, one-based line
  number, hit count and original text around the first hit. Dots mark clipped text.
- Totals count unique matching paths and all non-overlapping occurrences.
  Search time includes discovery and reading, excluding input and display.
- Matching ignores case and trims outer query whitespace. Internal spacing and
  punctuation are literal. Phrases must fit on one line.
- Search descends through subfolders and accepts any capitalization of .txt.
  Use UTF-8 with or without a byte order mark. Unreadable entries and invalid
  UTF-8 produce warnings. Incomplete totals exclude skipped files.
- Empty input prompts again. No matches produce zero totals. A missing directory
  or a file supplied as the root exits with status 1.

## Test

    python -B -m unittest -v

Tests use temporary fixtures. See DEVELOPMENT_LOG.md for design and limitations.
