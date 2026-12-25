"""One versioned, transactional SQLite snapshot per resolved directory."""

import hashlib
import json
import os
import sqlite3
from pathlib import Path
from time import perf_counter

import fulltext
from core import read_documents, validate_directory
from tokenizer import words

VERSION = 2
SCHEMA = (
    """CREATE TABLE collection(
        id INTEGER PRIMARY KEY CHECK(id=1), root TEXT UNIQUE NOT NULL,
        built_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, warnings TEXT NOT NULL)""",
    """CREATE TABLE documents(
        id INTEGER PRIMARY KEY, collection_id INTEGER NOT NULL REFERENCES collection ON DELETE CASCADE,
        path TEXT NOT NULL UNIQUE, filename TEXT NOT NULL, extension TEXT NOT NULL,
        size INTEGER NOT NULL, mtime_ns INTEGER NOT NULL, lines TEXT NOT NULL)""",
    "CREATE TABLE terms(id INTEGER PRIMARY KEY, word TEXT NOT NULL UNIQUE)",
    """CREATE TABLE postings(
        term INTEGER NOT NULL REFERENCES terms, doc INTEGER NOT NULL REFERENCES documents ON DELETE CASCADE,
        frequency INTEGER NOT NULL CHECK(frequency>0), PRIMARY KEY(term,doc)) WITHOUT ROWID""",
    "CREATE INDEX by_document ON postings(doc,term)",
    """CREATE TABLE positions(
        term INTEGER NOT NULL, doc INTEGER NOT NULL, line INTEGER NOT NULL,
        offset INTEGER NOT NULL, start INTEGER NOT NULL, end INTEGER NOT NULL,
        PRIMARY KEY(term,doc,line,offset),
        FOREIGN KEY(term,doc) REFERENCES postings ON DELETE CASCADE) WITHOUT ROWID""",
)


def default_path(root: Path) -> Path:
    directory = Path(os.environ.get("LOCALFIND_DATA", Path(__file__).parent / ".localfind"))
    key = hashlib.sha256(str(root.resolve()).encode()).hexdigest()
    return directory / f"{key}.sqlite3"


class Store:
    """Use as a context manager. Opening never triggers document extraction."""

    def __init__(self, root: Path, path: Path | None = None, *, fts: bool = True):
        started = perf_counter()
        self.migration_time = 0.0
        self.root = root.resolve()
        self.path = (path or default_path(self.root)).resolve()
        if self.path.suffix.lower() not in (".db", ".sqlite", ".sqlite3"):
            raise ValueError("Choose a .db, .sqlite or .sqlite3 file with --db.")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        existing = self.path.exists()
        self.db = sqlite3.connect(self.path)
        try:
            self.db.execute("PRAGMA foreign_keys=ON")
            self.db.execute("PRAGMA trusted_schema=OFF")
            with self.db:
                self.db.execute("BEGIN IMMEDIATE" if not existing else "BEGIN")
                if not existing:
                    for statement in SCHEMA:
                        self.db.execute(statement)
                    self.db.execute("PRAGMA user_version=1")
                self.validate()
                if self.version == 1 and fts:
                    migration = perf_counter()
                    self.check_base()
                    fulltext.upgrade(self.db)
                    self.db.execute(f"PRAGMA user_version={VERSION}")
                    self.validate()
                    if existing:
                        self.migration_time = perf_counter() - migration
        except BaseException:
            self.db.close()
            raise
        self.open_time = perf_counter() - started - self.migration_time

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.db.close()

    def validate(self) -> None:
        version = self.db.execute("PRAGMA user_version").fetchone()[0]
        objects = dict(self.db.execute(
            "SELECT name,sql FROM sqlite_schema WHERE sql IS NOT NULL"))
        if version == VERSION:
            if objects.pop("ft", None) != fulltext.DDL or not fulltext.SHADOWS <= objects.keys():
                raise sqlite3.DatabaseError("Invalid FTS5 schema")
            for name in fulltext.SHADOWS:
                objects.pop(name)
        if version not in (1, VERSION) or set(objects.values()) != set(SCHEMA):
            raise sqlite3.DatabaseError("Incompatible LocalFind schema or version")
        self.version = version
        row = self.db.execute("SELECT root FROM collection").fetchone()
        if row and row[0] != str(self.root):
            raise sqlite3.DatabaseError("Database belongs to another directory")

    @property
    def ready(self) -> bool:
        return self.db.execute("SELECT 1 FROM collection").fetchone() is not None

    def warnings(self) -> list[str]:
        return json.loads(self.db.execute("SELECT warnings FROM collection").fetchone()[0])

    def check_base(self) -> None:
        if (self.db.execute("PRAGMA integrity_check").fetchone() != ("ok",)
                or self.db.execute("PRAGMA foreign_key_check").fetchone()):
            raise sqlite3.DatabaseError("Snapshot failed integrity checks")

    def rebuild(self) -> float:
        """Commit a complete replacement or roll back on any exception."""
        started = perf_counter()
        validate_directory(self.root)
        errors = []
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            self.validate()
            replacing = self.ready
            if replacing:
                self.check_base()
                if self.version == VERSION:
                    fulltext.check(self.db)
                    self.db.execute("INSERT INTO ft(ft) VALUES('delete-all')")
                self.db.execute("DELETE FROM collection")
                self.db.execute("DELETE FROM terms")
            self.db.execute("INSERT INTO collection(id,root,warnings) VALUES(1,?,?)",
                            (str(self.root), "[]"))
            vocabulary = {}
            for path, lines in read_documents(self.root, errors):
                self._insert(path, lines, vocabulary)
            if errors and (replacing or not self.db.execute("SELECT 1 FROM documents").fetchone()):
                raise OSError(f"Build cancelled due to read errors. {errors[0]}")
            self.db.execute("UPDATE collection SET warnings=?", (json.dumps(errors),))
            if self.version == VERSION:
                fulltext.check(self.db)
        return perf_counter() - started

    def _insert(self, path: Path, lines: list[str], vocabulary: dict[str, int]) -> None:
        stat = (self.root / path).stat()
        doc = self.db.execute(
            """INSERT INTO documents(collection_id,path,filename,extension,size,mtime_ns,lines)
               VALUES(1,?,?,?,?,?,?)""",
            (str(path), path.name, path.suffix, stat.st_size, stat.st_mtime_ns,
             json.dumps(lines, ensure_ascii=False))).lastrowid
        if self.version == VERSION:
            fulltext.insert(self.db, doc, path.name, lines)
        groups = {}
        for number, line in enumerate(lines, 1):
            for offset, (word, start, end) in enumerate(words(line)):
                if word not in vocabulary:
                    vocabulary[word] = self.db.execute(
                        "INSERT INTO terms(word) VALUES(?)", (word,)).lastrowid
                term = vocabulary[word]
                groups.setdefault(term, []).append((term, doc, number, offset, start, end))
        self.db.executemany("INSERT INTO postings VALUES(?,?,?)",
                            ((term, doc, len(rows)) for term, rows in groups.items()))
        self.db.executemany("INSERT INTO positions VALUES(?,?,?,?,?,?)",
                            (row for rows in groups.values() for row in rows))

    def stats(self) -> tuple:
        return self.db.execute("""
            SELECT built_utc, (SELECT count(*) FROM documents), (SELECT count(*) FROM terms),
                   (SELECT coalesce(sum(frequency),0) FROM postings) FROM collection
        """).fetchone()

    def candidates(self, terms: str) -> sqlite3.Cursor:
        """Bound JSON array avoids SQL parameter limits on long queries."""
        return self.db.execute("""
            SELECT p.doc FROM json_each(?) q
            JOIN terms t ON t.word=q.value JOIN postings p ON p.term=t.id
            GROUP BY p.doc HAVING count(*)=json_array_length(?) ORDER BY p.doc
        """, (terms, terms))

    def positions(self, doc: int, terms: str) -> sqlite3.Cursor:
        return self.db.execute("""
            SELECT t.word,x.line,x.offset,x.start,x.end FROM json_each(?) q
            CROSS JOIN terms t ON t.word=q.value
            CROSS JOIN positions x ON x.term=t.id AND x.doc=?
        """, (terms, doc))

    def document(self, doc: int) -> tuple[Path, list[str]]:
        path, lines = self.db.execute(
            "SELECT path,lines FROM documents WHERE id=?", (doc,)).fetchone()
        return Path(path), json.loads(lines)
