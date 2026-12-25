"""Query only the relevant part of a committed SQLite snapshot."""

import json
from time import perf_counter

from core import SearchResult
from engine import append_hits, verify
from storage import Store
from tokenizer import parse


def sqlite_search(store: Store, query: str) -> SearchResult:
    started = perf_counter()
    clauses = parse(query)
    terms = json.dumps(sorted({term for clause in clauses for term in clause}))
    # Hold one read snapshot across candidate, position and text lookups.
    with store.db:
        store.db.execute("BEGIN")
        if not store.ready:
            raise ValueError("Build the index before searching.")
        result = SearchResult(errors=store.warnings())
        for (doc,) in store.candidates(terms):
            postings = {}
            for word, line, offset, start, end in store.positions(doc, terms):
                postings.setdefault(word, {}).setdefault(line, {})[offset] = (start, end)
            hits = verify(postings, clauses)
            if hits:
                path, lines = store.document(doc)
                append_hits(result, path, lines, hits)
    result.elapsed = perf_counter() - started
    return result
