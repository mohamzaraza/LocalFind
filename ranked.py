"""Limited ranked results with original-text excerpts and highlight ranges."""

import heapq
import json
import math
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter

from engine import verify
from ranking import expression, scores, vocabulary
from storage import Store
from tokenizer import parse_ranked


@dataclass(frozen=True)
class DocumentHit:
    path: Path
    size: int
    mtime_ns: int
    score: float
    occurrences: int
    line: int
    excerpt: str
    highlights: tuple[tuple[int, int], ...]


@dataclass(frozen=True)
class RankedResult:
    total: int
    hits: list[DocumentHit]
    elapsed: float
    warnings: list[str]


def excerpt(line: str, spans: list) -> tuple[str, tuple]:
    """Center on the first match, merging overlapping visible spans."""
    start, end = min(spans)
    left, right = max(0, start - 50), min(len(line), end + 50)
    prefix = "..." if left else ""
    text = prefix + line[left:right] + ("..." if right < len(line) else "")
    shift = len(prefix) - left
    ranges = []
    for a, b in sorted(spans):
        if a >= right:
            break
        a, b = a + shift, min(b, right) + shift
        if ranges and ranges[-1][1] >= a:
            a, b = ranges[-1][0], max(ranges[-1][1], b)
            ranges.pop()
        ranges.append((a, b))
    return text, tuple(ranges)


def materialize(store: Store, doc: int, score: float, terms: str,
                clauses: tuple, prefixes: tuple) -> DocumentHit:
    postings = {}
    extra = {}
    for word, line, pos, start, end in store.positions(doc, terms):
        postings.setdefault(word, {}).setdefault(line, {})[pos] = (start, end)
        for prefix in prefixes:
            if word.startswith(prefix):
                extra.setdefault(line, []).append((start, end))
    hits = verify(postings, clauses)
    for line, spans in extra.items():
        hits.setdefault(line, []).extend(spans)
    if not hits:
        raise ValueError("FTS and positions disagree. Check the index.")
    number = min(hits)
    path, size, mtime, lines = store.db.execute(
        "SELECT path,size,mtime_ns,lines FROM documents WHERE id=?", (doc,)).fetchone()
    text, ranges = excerpt(json.loads(lines)[number - 1], hits[number])
    return DocumentHit(Path(path), size, mtime, score, sum(map(len, hits.values())),
                       number, text, ranges)


def search_ranked(store: Store, query: str, method: str = "bm25",
                  limit: int = 20, boost: float = 3.0) -> RankedResult:
    started = perf_counter()
    if method not in ("tfidf", "bm25") or limit < 1 or not math.isfinite(boost) or not 0 <= boost <= 100:
        raise ValueError("Use bm25 or tfidf, a positive limit and a filename weight from 0 to 100.")
    clauses, prefixes = parse_ranked(query)
    with store.db:
        store.db.execute("BEGIN")
        if store.version != 2 or not store.ready:
            raise ValueError("Build a saved FTS5 snapshot first.")
        terms = vocabulary(store.db, clauses, prefixes)
        candidates = scores(store.db, expression(clauses, prefixes), terms, method, boost)
        top = heapq.nsmallest(limit, candidates, key=lambda pair: (-pair[1], pair[0]))
        hits = [materialize(store, doc, score, terms, clauses, prefixes) for doc, score in top]
        warnings = store.warnings()
    return RankedResult(len(candidates), hits, perf_counter() - started, warnings)
