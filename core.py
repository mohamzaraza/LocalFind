"""Search local UTF-8 text files without modifying them."""

import os
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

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
        folders[:] = sorted(name for name in folders if name.casefold() not in
                            {".git", ".localfind", "__pycache__"} and
                            (not os.getenv("LOCALFIND_DATA") or
                             Path(directory, name).resolve() != Path(os.environ["LOCALFIND_DATA"]).resolve()))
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


def validate_directory(root: Path) -> None:
    """Reject missing roots and individual files before scanning."""
    if not root.exists():
        raise FileNotFoundError(f"Directory does not exist: {root}")
    if not root.is_dir():
        raise NotADirectoryError(f"Not a directory: {root}")


def extract_lines(path: Path) -> list[str]:
    """Return original logical lines for the shared indexing pipeline."""
    with path.open(encoding="utf-8-sig") as stream:
        return [line.rstrip("\n") for line in stream]


def read_documents(root: Path, errors: list[str]) -> Iterator[tuple[Path, list[str]]]:
    """Yield complete UTF-8 documents in discovery order, recording skipped files."""
    validate_directory(root)
    for path in discover_files(root, lambda exc: errors.append(str(exc))):
        relative = path.relative_to(root)
        try:
            lines = extract_lines(path)
        except UnicodeDecodeError:
            errors.append(f"{relative}: invalid UTF-8")
        except OSError as exc:
            errors.append(str(exc))
        else:
            yield relative, lines
