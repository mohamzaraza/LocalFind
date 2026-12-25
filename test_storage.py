"""Isolated SQLite integration, failure recovery and process restart tests."""

import sqlite3
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from engine import Index, brute_force
from persistent import sqlite_search
from storage import VERSION, Store, default_path


class StorageTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.path = self.root / "private" / "test.sqlite3"
        self.file = self.root / "same.txt"
        self.file.write_text("Red fox fox fox\nBlue Stra\u00dfe cafe\u0301", encoding="utf-8")
        self.other = self.root / "child"
        self.other.mkdir()
        (self.other / "same.txt").write_bytes(b"fox blue\nred foxes")

    def build(self):
        with Store(self.root, self.path) as store:
            store.rebuild()

    def test_creation_and_close(self):
        with Store(self.root, self.path) as store:
            self.assertFalse(store.ready)
            self.assertEqual(store.db.execute("PRAGMA user_version").fetchone(), (VERSION,))
            self.assertEqual(store.db.execute("PRAGMA foreign_keys").fetchone(), (1,))
        with self.assertRaises(sqlite3.ProgrammingError):
            store.db.execute("SELECT 1")

    def test_metadata(self):
        self.build()
        with Store(self.root, self.path) as store:
            info = self.file.stat()
            row = store.db.execute(
                "SELECT path,filename,extension,size,mtime_ns FROM documents WHERE id=1")
            self.assertEqual(row.fetchone(), ("same.txt", "same.txt", ".txt",
                                              info.st_size, info.st_mtime_ns))
            self.assertEqual(store.stats()[1:], (2, 6, 11))

    def test_postings(self):
        self.build()
        with Store(self.root, self.path) as store:
            rows = store.db.execute("""
                SELECT frequency,line,offset FROM postings JOIN positions USING(term,doc)
                JOIN terms ON term=terms.id WHERE word=? AND doc=1 ORDER BY offset
            """, ("fox",))
            self.assertEqual(rows.fetchall(), [(3, 1, i) for i in range(1, 4)])

    def test_integrity_constraints(self):
        self.build()
        with Store(self.root, self.path) as store:
            for statement in ("INSERT INTO terms VALUES(1,'other')",
                              "INSERT INTO terms(word) VALUES('fox')",
                              "INSERT INTO postings VALUES(1,999,1)",
                              "INSERT INTO positions VALUES(999,1,1,0,1,2)"):
                with self.assertRaises(sqlite3.IntegrityError):
                    store.db.execute(statement)

    def test_equivalence(self):
        self.build()
        ram = Index(self.root)
        with Store(self.root, self.path) as store:
            for query in ("FOX", "red blue", '"fox fox"', '"red fox" blue', "missing",
                          '"fox blue"', "STRASSE CAF\u00c9", "red red", '"fox red"',
                          '"red fox" "fox fox"', "foxes", "blue absent"):
                with self.subTest(query=query):
                    matches = sqlite_search(store, query).matches
                    self.assertEqual(matches, brute_force(query, self.root).matches)
                    self.assertEqual(matches, ram.search(query).matches)
            self.assertEqual(sqlite_search(store, "fox").file_count, 2)

    def test_empty_root(self):
        with TemporaryDirectory() as directory:
            with Store(Path(directory), self.path) as store:
                store.rebuild()
                self.assertTrue(store.ready)
                self.assertEqual(store.stats()[1:], (0, 0, 0))
                self.assertFalse(sqlite_search(store, "word").matches)

    def test_invalid_queries(self):
        self.build()
        with Store(self.root, self.path) as store:
            for query in ("", '""', '"bad', "!!!"):
                with self.assertRaises(ValueError):
                    sqlite_search(store, query)

    def test_warning_persists(self):
        self.file.write_bytes(b"fox\n\xff")
        self.build()
        with Store(self.root, self.path) as store:
            result = sqlite_search(store, "fox")
            self.assertEqual(result.occurrences, 1)
            self.assertIn("invalid UTF-8", result.errors[0])

    def test_permission_failure_preserves_snapshot(self):
        self.build()
        with Store(self.root, self.path) as store:
            with patch.object(Path, "open", side_effect=PermissionError("denied")):
                with self.assertRaises(OSError):
                    store.rebuild()
                self.assertEqual(sqlite_search(store, "fox").occurrences, 4)

    def test_manual_rebuild(self):
        self.build()
        self.file.write_bytes(b"changed")
        with Store(self.root, self.path) as store:
            self.assertFalse(sqlite_search(store, "changed").matches)
            store.rebuild()
            self.assertEqual(sqlite_search(store, "changed").occurrences, 1)
            self.assertFalse(sqlite_search(store, "strasse").matches)

    def test_interruption_after_first_insert(self):
        self.build()
        self.file.write_bytes(b"changed")
        with Store(self.root, self.path) as store:
            original = store._insert

            def interrupted(*args):
                original(*args)
                raise KeyboardInterrupt

            with patch.object(store, "_insert", interrupted), self.assertRaises(KeyboardInterrupt):
                store.rebuild()
        with Store(self.root, self.path) as store:
            self.assertEqual(sqlite_search(store, "fox").occurrences, 4)
            self.assertFalse(sqlite_search(store, "changed").matches)

    def test_incompatible_version(self):
        with Store(self.root, self.path) as store:
            store.db.execute("PRAGMA user_version=999")
        self.assert_rejected()

    def test_missing_table(self):
        with Store(self.root, self.path) as store:
            store.db.execute("DROP TABLE positions")
        self.assert_rejected()

    def assert_rejected(self):
        before = self.path.read_bytes()
        with self.assertRaises(sqlite3.DatabaseError):
            Store(self.root, self.path)
        self.assertEqual(before, self.path.read_bytes())

    def test_corrupt_or_empty_file(self):
        for content in (b"not a database", b""):
            self.path.parent.mkdir(exist_ok=True)
            self.path.write_bytes(content)
            self.assert_rejected()

    def test_isolation(self):
        self.build()
        self.assertNotEqual(default_path(self.root), default_path(self.other))
        with self.assertRaisesRegex(sqlite3.DatabaseError, "another directory"):
            Store(self.other, self.path)

    def test_no_txt_database(self):
        with self.assertRaises(ValueError):
            Store(self.root, self.file)

    def test_no_source_io(self):
        self.build()
        with patch.object(Path, "open", side_effect=AssertionError), \
                patch("core.os.walk", side_effect=AssertionError), \
                Store(self.root, self.path) as store:
            self.assertEqual(sqlite_search(store, '"fox fox"').occurrences, 2)

    def cli(self, commands):
        return subprocess.run(
            [sys.executable, "-B", str(Path(__file__).with_name("search.py")),
             str(self.root), "--db", str(self.path)], text=True, input=commands,
            capture_output=True, check=True, timeout=20).stdout

    def test_process_restart(self):
        self.assertIn("SQLite build:", self.cli(":quit\n"))
        self.file.rename(self.root / "hidden.dat")
        output = self.cli("strasse\n:stats\n:quit\n")
        self.assertIn("Reusing saved index", output)
        self.assertNotIn("SQLite build:", output)
        self.assertIn("Occurrences: 1", output)

    def test_modes(self):
        output = self.cli(":help\n:literal\n:brute\n:indexed\n:sqlite\n:rebuild\n:quit\n")
        for mode in ("literal", "brute", "indexed", "sqlite"):
            self.assertIn("Mode: " + mode, output)
        self.assertEqual(output.count("SQLite build:"), 2)
