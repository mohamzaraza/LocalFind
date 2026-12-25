"""Search local UTF-8 text files without modifying them."""

import argparse
import math
import os
import re
import sys
import sqlite3
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter

import fulltext
from core import (DEFAULT_DIRECTORY, LineMatch, SearchResult, discover_files,
                  make_excerpt, validate_directory)
from engine import Index, brute_force
from persistent import sqlite_search
from ranked import DocumentHit, RankedResult, search_ranked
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


def highlighted(hit: DocumentHit, color: bool) -> str:
    opening, closing = ("\033[1;33m", "\033[0m") if color else ("[[", "]]")
    text = hit.excerpt.replace("\033", "?")
    for start, end in reversed(hit.highlights):
        text = text[:start] + opening + text[start:end] + closing + text[end:]
    return text


def display_ranked(result: RankedResult) -> None:
    color = sys.stdout.isatty() and "NO_COLOR" not in os.environ and (
        os.name != "nt" or "WT_SESSION" in os.environ)
    if result.warnings:
        print("Incomplete snapshot. See :stats for warnings.")
    for rank, hit in enumerate(result.hits, 1):
        modified = datetime.fromtimestamp(hit.mtime_ns / 1e9, timezone.utc)
        print(f"{rank}. {hit.path.name} | {hit.path} | score {hit.score:.7g}")
        print(f"   {hit.path.suffix} | {hit.size} bytes | {modified:%Y-%m-%d %H:%M:%S} UTC")
        print(f"   line {hit.line} | Occurrences: {hit.occurrences} | {highlighted(hit, color)}")
    if not result.total:
        print("No matches found.")
    print(f"Matching files: {result.total} | Displayed: {len(result.hits)}")
    print(f"Search time: {result.elapsed:.6f} seconds")


HELP = """Modes: :fts (ranked, supports word*), :sqlite (saved snapshot), :indexed (fresh RAM index), :brute, :literal
:ranking bm25 or :ranking tfidf selects FTS scoring. :limit 20 sets the result cap.
:rebuild refreshes both saved indexes in fts/sqlite, otherwise builds RAM.
:check verifies a saved database.
:stats shows index details. :help repeats this message. :quit exits.
Use words for AND and double quotes for phrases outside literal mode."""


def show_stats(store: Store) -> None:
    built, files, terms, tokens = store.stats()
    print(f"Database: {store.path} ({store.path.stat().st_size} bytes)")
    print(f"Last saved snapshot: {built} UTC | {files} files, {terms} terms, {tokens} tokens")
    print(f"Schema {store.version}. Refresh saved data with :rebuild in fts or sqlite.")
    if store.version == 2 and fulltext.available():
        print("FTS5 entries:", store.db.execute("SELECT count(*) FROM ft").fetchone()[0])
    for warning in store.warnings():
        print(f"Warning: {warning}", file=sys.stderr)


def session(args: argparse.Namespace, stack: ExitStack) -> int:
    root = args.directory
    mode = args.mode
    index = store = None

    def select(target: str, refresh: bool = False) -> None:
        nonlocal index, store, mode
        if target in ("fts", "sqlite"):
            supported = fulltext.available()
            if target == "fts" and not supported:
                raise ValueError("SQLite FTS5 unavailable. Use --mode sqlite for positional search.")
            if store is None:
                store = stack.enter_context(Store(root, args.db, fts=supported))
                print(f"Database open: {store.open_time:.6f} seconds")
                if store.migration_time:
                    print(f"Migrated saved index to v2 in {store.migration_time:.6f} seconds")
            if refresh and store.version == 2 and not supported:
                raise ValueError("Rebuilding v2 requires FTS5. Use --mode sqlite with a new --db.")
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
        if mode == "fts":
            print(f"Ranking: {args.ranking} | Limit: {args.limit} | BM25 filename weight: {args.filename_boost}")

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
            elif query.split()[:1] == [":ranking"]:
                value = query[8:].strip()
                if value not in ("bm25", "tfidf"):
                    raise ValueError("Use :ranking bm25 or :ranking tfidf")
                args.ranking = value
                print("FTS ranking:", value)
            elif query.split()[:1] == [":limit"]:
                value = query[6:].strip()
                if not value.isdecimal() or int(value) < 1:
                    raise ValueError("Use :limit followed by a positive integer")
                args.limit = int(value)
                print("FTS limit:", args.limit)
            elif query == ":check":
                if mode not in ("fts", "sqlite"):
                    raise ValueError("Select :sqlite or :fts first.")
                if store.version == 2 and not fulltext.available():
                    raise ValueError("Checking both indexes requires FTS5.")
                with store.db:
                    store.db.execute("BEGIN")
                    store.check_base()
                    if store.version == 2:
                        fulltext.check(store.db)
                print("Index integrity OK")
            elif query == ":stats":
                if mode in ("fts", "sqlite"):
                    show_stats(store)
                elif mode == "indexed":
                    memory_stats()
                else:
                    print("Live scan. No active index.")
            elif query in (":indexed", ":brute", ":literal", ":sqlite", ":fts"):
                select(query[1:])
            elif query == ":rebuild":
                select(mode if mode in ("fts", "sqlite") else "indexed", True)
            elif mode == "fts":
                display_ranked(search_ranked(store, query, args.ranking, args.limit, args.filename_boost))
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
    parser.add_argument("--mode", choices=["fts", "sqlite", "indexed", "brute", "literal"],
                        default="fts")
    parser.add_argument("--ranking", choices=["bm25", "tfidf"], default="bm25")
    parser.add_argument("--filename-boost", type=float, default=3.0)
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--db", type=Path, help="LocalFind .sqlite3, .sqlite or .db path")
    args = parser.parse_args()
    if args.limit < 1 or not math.isfinite(args.filename_boost) or not 0 <= args.filename_boost <= 100:
        parser.error("Use a positive limit and a filename weight from 0 to 100.")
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
