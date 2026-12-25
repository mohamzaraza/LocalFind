"""FTS5 projection. ASCII keys preserve Python's Unicode boundaries exactly."""

import hashlib
import json
import sqlite3
from contextlib import closing

from tokenizer import tokenize

DDL = "CREATE VIRTUAL TABLE ft USING fts5(body, filename, content='', tokenize='ascii')"
SHADOWS = {"ft_data", "ft_idx", "ft_docsize", "ft_config"}


def available() -> bool:
    with closing(sqlite3.connect(":memory:")) as db:
        try:
            db.execute(DDL)
        except sqlite3.OperationalError:
            return False
    return True


def key(word: str) -> str:
    data = word.encode()
    # Keep below SQLite's token truncation threshold even for very long runs.
    suffix = "h" + hashlib.sha256(data).hexdigest() if len(data) > 16000 else ""
    return "x" + data[:16000].hex() + suffix


def stream(text: str) -> str:
    return " ".join(map(key, tokenize(text)))


def insert(db: sqlite3.Connection, doc: int, name: str, lines: list[str]) -> None:
    # A reserved, unqueryable token blocks phrases crossing a line break.
    body = " z ".join(map(stream, lines))
    db.execute("INSERT INTO ft(rowid,body,filename) VALUES(?,?,?)", (doc, body, stream(name)))


def check(db: sqlite3.Connection) -> None:
    db.execute("INSERT INTO ft(ft) VALUES('integrity-check')")
    for left, right in (("ft", "documents"), ("documents", "ft")):
        if db.execute(f"SELECT rowid FROM {left} EXCEPT SELECT rowid FROM {right} LIMIT 1").fetchone():
            raise sqlite3.DatabaseError("FTS5 document IDs disagree with the snapshot")


def upgrade(db: sqlite3.Connection) -> None:
    """Called only inside the caller's schema transaction."""
    db.execute(DDL)
    for doc, name, lines in db.execute("SELECT id,filename,lines FROM documents"):
        insert(db, doc, name, json.loads(lines))
    check(db)
