"""Candidate selection, native BM25 and independent posting-based TF-IDF."""

import json
import math
import sqlite3

from fulltext import key


def expression(clauses: tuple, prefixes: tuple) -> str:
    """Only generated ASCII keys and fixed syntax ever enter MATCH."""
    parts = ['"' + " ".join(map(key, clause)) + '"' for clause in clauses]
    parts.extend(f'"{key(prefix)}"*' for prefix in prefixes)
    return " AND ".join(parts)


def vocabulary(db: sqlite3.Connection, clauses: tuple, prefixes: tuple) -> str:
    terms = {word for clause in clauses for word in clause}
    for prefix in prefixes:
        # Normalized prefixes end in a letter, number or combining mark.
        upper = prefix[:-1] + chr(ord(prefix[-1]) + 1)
        terms.update(word for word, in db.execute(
            "SELECT word FROM terms WHERE word>=? AND word<?", (prefix, upper)))
    return json.dumps(sorted(terms))


def tfidf(tf: int, df: int, count: int) -> float:
    if not tf or not count:
        return 0.0
    return (1 + math.log(tf)) * (1 + math.log((count + 1) / (df + 1)))


def scores(db: sqlite3.Connection, match: str, terms: str, method: str,
           boost: float) -> list[tuple[int, float]]:
    """Return lightweight document IDs and higher-is-better scores."""
    body = f"body : ({match})"
    if method == "bm25":
        # Two sequential MATCH scans avoid a separate FTS seek per candidate.
        eligible = {doc for doc, in db.execute("SELECT rowid FROM ft WHERE ft MATCH ?", (body,))}
        rows = db.execute("SELECT rowid, -bm25(ft, 1.0, ?) FROM ft WHERE ft MATCH ?",
                          (boost, match))
        return [(doc, score) for doc, score in rows if doc in eligible]
    count = db.execute("SELECT count(*) FROM documents").fetchone()[0]
    values = {doc: 0.0 for doc, in db.execute("SELECT rowid FROM ft WHERE ft MATCH ?", (body,))}
    if values:
        rows = db.execute("""
            SELECT p.doc,p.frequency,count(*) OVER (PARTITION BY p.term)
            FROM json_each(?) q JOIN terms t ON t.word=q.value
            JOIN postings p ON p.term=t.id ORDER BY p.term,p.doc
        """, (terms,))
        for doc, frequency, df in rows:
            if doc in values:
                values[doc] += tfidf(frequency, df, count)
    return list(values.items())
