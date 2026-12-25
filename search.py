"""Search local UTF-8 text files without modifying them."""

import argparse
import os
import re
import sys
from pathlib import Path
from time import perf_counter

from core import (DEFAULT_DIRECTORY, LineMatch, SearchResult, discover_files,
                  make_excerpt, validate_directory)
from engine import Index, brute_force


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


def main() -> int:
    """Run an interactive search session in one directory."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", nargs="?", type=Path, default=DEFAULT_DIRECTORY,
                        help="folder to search (default: documents next to search.py)")
    parser.add_argument("--mode", choices=["indexed", "brute", "literal"], default="indexed")
    args = parser.parse_args()
    root = args.directory
    try:
        validate_directory(root)
    except OSError as error:
        print(error, file=sys.stderr)
        return 1
    mode = args.mode
    index = None

    def rebuild():
        snapshot = Index(root)
        print(f"Indexed {len(snapshot.documents)} files, {len(snapshot.postings)} terms, "
              f"{snapshot.tokens} tokens in {snapshot.elapsed:.6f} seconds")
        for error in snapshot.errors:
            print(f"Warning: {error}", file=sys.stderr)
        return snapshot

    print(f"Searching {root} [{mode}] | :indexed :brute :literal :rebuild :quit")
    try:
        if mode == "indexed":
            index = rebuild()
    except OSError as error:
        print(error, file=sys.stderr)
        return 1
    try:
        while True:
            query = input("Search for: ").strip()
            if query == ":quit":
                return 0
            try:
                if query in (":indexed", ":brute", ":literal", ":rebuild"):
                    if query in (":indexed", ":rebuild"):
                        index = rebuild()
                    mode = "indexed" if query == ":rebuild" else query[1:]
                    print(f"Mode: {mode}")
                    continue
                if mode == "indexed":
                    result = index.search(query)
                elif mode == "brute":
                    result = brute_force(query, root)
                else:
                    result = search(query, root)
                display_results(result)
            except ValueError as error:
                print(error, file=sys.stderr)
            except OSError as error:
                print(error, file=sys.stderr)
                return 1
    except (EOFError, KeyboardInterrupt):
        print()
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
