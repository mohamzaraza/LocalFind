"""Search local UTF-8 text files without modifying them."""

import argparse
import os
import re
import sys
import sqlite3
from contextlib import ExitStack
from pathlib import Path
from time import perf_counter

from core import (DEFAULT_DIRECTORY, LineMatch, SearchResult, discover_files,
                  make_excerpt, validate_directory)
from engine import Index, brute_force
from persistent import sqlite_search
from storage import Store


def search_file(path: Path, root: Path, pattern: re.Pattern[str]) -> list[LineMatch]:
    """Buffer hits per file so a late decoding failure discards partial results."""
    matches = []
    relative = path.relative_to(root)
    with path.open("r", encoding="utf-8-sig") as stream:
        for number, line in enumerate(stream, start=1):
            line = line.rstrip("\r\n")
            hits = pattern.finditer(line)
            first = next(hits, None)
            if first:
                excerpt = make_excerpt(line, first.start(), first.end())
                count = 1 + sum(1 for _ in hits)
                matches.append(LineMatch(relative, number, excerpt, count))
    return matches


def search(query: str, root: Path = DEFAULT_DIRECTORY) -> SearchResult:
    """Search for a literal phrase. Raise ValueError or OSError for invalid input."""
    started = perf_counter()
    query = query.strip()
    if not query:
        raise ValueError("Enter a non-empty search phrase.")
    validate_directory(root)
    result = SearchResult()
    pattern = re.compile(re.escape(query), re.IGNORECASE)

    def report_error(error: OSError) -> None:
        result.errors.append(str(error))

    for path in discover_files(root, report_error):
        try:
            result.matches.extend(search_file(path, root, pattern))
        except UnicodeDecodeError:
            result.errors.append(f"{path.relative_to(root)}: invalid UTF-8")
        except OSError as error:
            report_error(error)
    result.elapsed = perf_counter() - started
    return result


def display_results(result: SearchResult) -> None:
    """Show line excerpts and totals, distinguishing incomplete searches."""
    for error in result.errors:
        print(f"Warning: {error}", file=sys.stderr)
    if result.errors:
        print("Search incomplete. Totals cover successfully read files only.")
    if not result.matches:
        print("No matches found." if not result.errors else "No matches in readable files.")
    for match in result.matches:
        print(f"{match.path.name} | {match.path} | line {match.number} "
              f"| hits: {match.occurrences} | {match.excerpt}")
    print(f"Matching files: {result.file_count}")
    print(f"Occurrences: {result.occurrences}")
    print(f"Search time: {result.elapsed:.6f} seconds")


HELP = """Modes: :sqlite (saved snapshot), :indexed (fresh RAM index), :brute, :literal
:rebuild refreshes SQLite in sqlite mode, otherwise builds the RAM index.
:stats shows index details. :help repeats this message. :quit exits.
Use words for AND and double quotes for phrases outside literal mode."""


def show_stats(store: Store) -> None:
    built, files, terms, tokens = store.stats()
    print(f"Database: {store.path} ({store.path.stat().st_size} bytes)")
    print(f"Last saved snapshot: {built} UTC | {files} files, {terms} terms, {tokens} tokens")
    print("Changes require :rebuild in SQLite mode.")
    for warning in store.warnings():
        print(f"Warning: {warning}", file=sys.stderr)


def session(args: argparse.Namespace, stack: ExitStack) -> int:
    root = args.directory
    mode = args.mode
    index = store = None

    def select(target: str, refresh: bool = False) -> None:
        nonlocal index, store, mode
        if target == "sqlite":
            if store is None:
                store = stack.enter_context(Store(root, args.db))
                print(f"Database open: {store.open_time:.6f} seconds")
            if refresh or not store.ready:
                print(f"SQLite build: {store.rebuild():.6f} seconds")
            else:
                print("Reusing saved index.")
            show_stats(store)
        elif target == "indexed":
            index = Index(root)
            for error in index.errors:
                print(f"Warning: {error}", file=sys.stderr)
            memory_stats()
        mode = target
        print(f"Mode: {mode}")

    def memory_stats():
        print(f"Indexed {len(index.documents)} files, {len(index.postings)} terms, "
              f"{index.tokens} tokens in {index.elapsed:.6f} seconds")

    print(f"Searching {root}")
    print(HELP)
    select(mode)
    while True:
        query = input("Search for: ").strip()
        try:
            if query == ":quit":
                return 0
            if query == ":help":
                print(HELP)
            elif query == ":stats":
                if mode == "sqlite":
                    show_stats(store)
                elif mode == "indexed":
                    memory_stats()
                else:
                    print("Live scan. No active index.")
            elif query in (":indexed", ":brute", ":literal", ":sqlite"):
                select(query[1:])
            elif query == ":rebuild":
                select("sqlite" if mode == "sqlite" else "indexed", True)
            elif mode == "sqlite":
                display_results(sqlite_search(store, query))
            elif mode == "indexed":
                display_results(index.search(query))
            elif mode == "brute":
                display_results(brute_force(query, root))
            else:
                display_results(search(query, root))
        except (ValueError, OSError) as error:
            print(error, file=sys.stderr)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", nargs="?", type=Path, default=DEFAULT_DIRECTORY,
                        help="folder to search (default: documents next to search.py)")
    parser.add_argument("--mode", choices=["sqlite", "indexed", "brute", "literal"],
                        default="sqlite")
    parser.add_argument("--db", type=Path, help="LocalFind .sqlite3, .sqlite or .db path")
    args = parser.parse_args()
    try:
        validate_directory(args.directory)
        with ExitStack() as stack:
            return session(args, stack)
    except sqlite3.Error as error:
        print(f"Database error: {error}. Close other writers, preserve the file and "
              "use --db with a new local .sqlite3 path if necessary.", file=sys.stderr)
        return 1
    except (ValueError, OSError) as error:
        print(error, file=sys.stderr)
        return 1
    except (EOFError, KeyboardInterrupt):
        print()
        return 0


if __name__ == "__main__":
    # Redirected Windows output can use a code page missing source characters.
    sys.stdout.reconfigure(errors="backslashreplace")
    raise SystemExit(main())
