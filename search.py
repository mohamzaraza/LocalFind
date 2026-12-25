"""Search local UTF-8 text files without modifying them."""

import argparse
import os
import re
import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from time import perf_counter

DEFAULT_DIRECTORY = Path(__file__).resolve().parent / "documents"


@dataclass(frozen=True)
class LineMatch:
    """One matching line, with a path relative to the search root."""

    path: Path
    number: int
    excerpt: str
    occurrences: int


@dataclass
class SearchResult:
    """Matches and any errors that limited search coverage."""

    matches: list[LineMatch] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    elapsed: float = 0.0

    @property
    def file_count(self) -> int:
        return len({match.path for match in self.matches})

    @property
    def occurrences(self) -> int:
        return sum(match.occurrences for match in self.matches)


def discover_files(root: Path, on_error: Callable[[OSError], None]) -> Iterator[Path]:
    """Walk in stable order and report inaccessible directories."""
    for directory, folders, files in os.walk(root, onerror=on_error):
        folders.sort()
        for name in sorted(files):
            if name.lower().endswith(".txt"):
                path = Path(directory) / name
                try:
                    if not path.is_symlink() and path.is_file():
                        yield path
                except OSError as error:
                    on_error(error)


def make_excerpt(line: str, start: int, end: int, context: int = 50) -> str:
    """Keep the full first match and nearby text, marking clipped edges."""
    left = max(0, start - context)
    right = min(len(line), end + context)
    return ("..." if left else "") + line[left:right] + ("..." if right < len(line) else "")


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


def validate_directory(root: Path) -> None:
    """Reject missing roots and individual files before scanning."""
    if not root.exists():
        raise FileNotFoundError(f"Directory does not exist: {root}")
    if not root.is_dir():
        raise NotADirectoryError(f"Not a directory: {root}")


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
    root = parser.parse_args().directory
    try:
        validate_directory(root)
    except OSError as error:
        print(error, file=sys.stderr)
        return 1
    print(f"Searching {root} (type :quit to exit)")
    try:
        while True:
            query = input("Search for: ").strip()
            if query == ":quit":
                return 0
            try:
                display_results(search(query, root))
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
