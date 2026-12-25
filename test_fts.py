"""Ranked retrieval, migration and failure recovery on disposable fixtures."""

import io
import math
import sqlite3
import subprocess
import sys
import unittest
from contextlib import closing, redirect_stdout, redirect_stderr
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import fulltext
from engine import Index, brute_force
from persistent import sqlite_search
from ranked import search_ranked
from ranking import expression, tfidf
from search import highlighted, main
from storage import Store
from tokenizer import parse_ranked


class RankedTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.path = self.root / "index.db"

    def build(self, files, fts=True):
        for name, text in files.items():
            path = self.root / (name + ".txt")
            path.parent.mkdir(exist_ok=True)
            path.write_text(text, encoding="utf-8")
        with Store(self.root, self.path, fts=fts) as store:
            store.rebuild()

    def open(self):
        return Store(self.root, self.path)

    def test_available_and_table(self):
        self.assertTrue(fulltext.available())
        self.build({"a": "a", "empty": ""})
        with self.open() as store:
            self.assertEqual(store.db.execute("SELECT rowid FROM ft").fetchall(), [(1,), (2,)])
            with store.db:
                fulltext.check(store.db)
            self.assertEqual(search_ranked(store, "a", "tfidf").total, 1)

    def test_no_module(self):
        with patch("fulltext.sqlite3.connect") as connect:
            connect.return_value.execute.side_effect = sqlite3.OperationalError("no fts5")
            self.assertFalse(fulltext.available())

    def test_migration_no_io(self):
        self.build({"a": "fox fox", "b": "red"}, False)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone(), (1,))
            tables = ["documents", "terms", "positions", "postings", "collection"]
            before = [db.execute("SELECT * FROM " + t).fetchall() for t in tables]
        with patch.object(Path, "open", side_effect=AssertionError), self.open() as store:
            self.assertGreater(store.migration_time, 0)
            self.assertEqual(store.version, 2)
            self.assertEqual(before, [store.db.execute("SELECT * FROM " + t).fetchall()
                                      for t in tables])
            self.assertEqual(search_ranked(store, "fox").hits[0].occurrences, 2)
        with patch("fulltext.upgrade", side_effect=AssertionError), self.open() as store:
            self.assertEqual(store.migration_time, 0)
            self.assertEqual(sqlite_search(store, "red").file_count, 1)

    def test_migration_rollback(self):
        self.build({"a": "old"}, False)
        with patch("fulltext.check", side_effect=sqlite3.DatabaseError), \
                self.assertRaises(sqlite3.DatabaseError):
            self.open()
        with Store(self.root, self.path, fts=False) as store:
            self.assertEqual(store.version, 1)
            self.assertEqual(sqlite_search(store, "old").occurrences, 1)
            self.assertFalse(store.db.execute("SELECT 1 FROM sqlite_schema WHERE name='ft'").fetchone())

    def test_rebuild_failure(self):
        self.build({"a": "old"})
        (self.root / "a.txt").write_bytes(b"new")
        with self.open() as store:
            with patch("fulltext.insert", side_effect=sqlite3.DatabaseError), \
                    self.assertRaises(sqlite3.DatabaseError):
                store.rebuild()
        with self.open() as store:
            self.assertEqual(search_ranked(store, "old").total, 1)
            store.rebuild()
            self.assertEqual(search_ranked(store, "new").total, 1)
            self.assertEqual(search_ranked(store, "old").total, 0)

    def test_check_mismatch(self):
        self.build({"a": "old"})
        with self.open() as store:
            fulltext.insert(store.db, 8, "fake", ["orphan"])
            with self.assertRaises(sqlite3.DatabaseError):
                fulltext.check(store.db)

    def test_shared_grammar(self):
        self.build({"a": "red fox\nblue sky", "sub/a": "RED\nfox blue sky",
                    "c": "red-fox blue cloud", "d": "foxy", "e": "red fox fox"})
        with self.open() as store:
            index = Index(self.root)
            for query in ("fox", "red blue", '"red fox"', '"red fox" blue',
                          '"red fox" "blue sky"', "absent", '"fox blue"', "fox,sky"):
                expected = {m.path for m in brute_force(query, self.root).matches}
                for result in (index.search(query), sqlite_search(store, query)):
                    self.assertEqual({m.path for m in result.matches}, expected)
                for method in ("bm25", "tfidf"):
                    result = search_ranked(store, query, method)
                    self.assertEqual({hit.path for hit in result.hits}, expected)

    def test_prefix_and_unicode(self):
        self.build({"one": "Stra\u00dfe \u732b Caf\u00e9 database", "two": "cafeteria databank"})
        with self.open() as store:
            for method in ("tfidf", "bm25"):
                self.assertEqual(search_ranked(store, "datab*", method).total, 2)
                self.assertEqual(search_ranked(store, 'datab* "STRASSE \u732b" cafe\u0301', method).total, 1)
                self.assertEqual(search_ranked(store, "cafe*", method).total, 1)
                self.assertEqual(search_ranked(store, "none*", method).total, 0)

    def test_invalid(self):
        for query in ("", "!", '"', "*", "**", "fo*x", "fox**", '"red*"', '""', "x"*32769):
            with self.subTest(query=query), self.assertRaises(ValueError):
                parse_ranked(query)

    def test_literal_operators_and_sql(self):
        self.build({"a": "red OR blue", "b": "blue"})
        with self.open() as store:
            self.assertEqual(search_ranked(store, "red OR blue").total, 1)
            attack = "fox'); DROP TABLE documents; --"
            self.assertNotIn("DROP", expression(*parse_ranked(attack)))
            self.assertEqual(search_ranked(store, attack).total, 0)
            self.assertEqual(store.stats()[1], 2)

    def test_empty(self):
        self.build({})
        with self.open() as store:
            self.assertEqual(search_ranked(store, "x", "tfidf").total, 0)
            self.assertEqual(search_ranked(store, "x").total, 0)
            self.assertEqual(tfidf(0, 0, 0), 0)

    def test_tfidf(self):
        self.build({"a": "red red red", "b": "red", "c": "blue"})
        with self.open() as store:
            result = search_ranked(store, "red red", "tfidf")
            self.assertEqual([hit.path.stem for hit in result.hits], ["a", "b"])
            self.assertAlmostEqual(result.hits[0].score, (1+math.log(3))*(1+math.log(4/3)))
            self.assertAlmostEqual(result.hits[1].score, 1+math.log(4/3))

    def test_length_normalization(self):
        self.build({"a": "red red " + "filler " * 100, "b": "red"})
        with self.open() as store:
            self.assertEqual(search_ranked(store, "red", "tfidf").hits[0].path.stem, "a")
            self.assertEqual(search_ranked(store, "red").hits[0].path.stem, "b")

    def test_boost_and_content_gate(self):
        self.build({"a": "fox", "fox": "fox", "sub/fox": "dog"})
        with self.open() as store:
            self.assertEqual(search_ranked(store, "fox", boost=0).hits[0].path.stem, "a")
            result = search_ranked(store, "fox")
            self.assertEqual(result.total, 2)
            self.assertEqual(result.hits[0].path, Path("fox.txt"))
            self.assertGreater(result.hits[0].score, result.hits[1].score)

    def test_limited_hydration_and_ties(self):
        self.build({str(i): "same" for i in range(25)})
        with self.open() as store, patch.object(store, "positions", wraps=store.positions) as lookups:
            result = search_ranked(store, "same", limit=2)
            self.assertEqual(lookups.call_count, 2)
            self.assertEqual(result.total, 25)
            self.assertEqual([h.path.stem for h in result.hits], ["0", "1"])
            self.assertEqual(len(search_ranked(store, "same").hits), 20)
            with self.assertRaises(ValueError):
                search_ranked(store, "same", limit=0)

    def test_original_highlights_without_source(self):
        self.build({"a": "header\n" + "x " * 40 + "Stra\u00dfe FOX Fox Fox"})
        with patch.object(Path, "open", side_effect=AssertionError), self.open() as store:
            hit = search_ranked(store, 'STRASSE "fox fox"').hits[0]
            self.assertEqual((hit.line, hit.occurrences), (2, 3))
            self.assertIn("[[Stra\u00dfe]] [[FOX Fox Fox]]", highlighted(hit, False))
            self.assertIn("\033[", highlighted(hit, True))

    def test_excluded(self):
        self.build({".localfind/private": "secret", ".git/private": "secret", "public": "ok"})
        with self.open() as store:
            self.assertEqual(store.stats()[1], 1)

    def test_interactive(self):
        self.build({"a": "test", "b": "test"})
        args = [sys.executable, "-B", str(Path(__file__).with_name("search.py")),
                str(self.root), "--db", str(self.path)]
        result = subprocess.run(args, input=":sqlite\n:fts\n:ranking tfidf\n:limit 1\nte*\n:check\n:quit\n",
                                text=True, capture_output=True, check=True, timeout=20)
        for text in ("Mode: sqlite", "Mode: fts", "FTS ranking: tfidf", "Displayed: 1",
                     "Index integrity OK", "[[test]]"):
            self.assertIn(text, result.stdout)

    def test_explicit_fallback(self):
        self.build({"a": "red"}, False)
        args = ["search.py", str(self.root), "--db", str(self.path)]
        output = io.StringIO()
        with patch("fulltext.available", return_value=False), redirect_stdout(output), \
                redirect_stderr(output), patch("sys.argv", args):
            self.assertEqual(main(), 1)
            self.assertIn("--mode sqlite", output.getvalue())
            args.extend(["--mode", "sqlite"])
            with patch("builtins.input", side_effect=["red", ":quit"]):
                self.assertEqual(main(), 0)
        self.assertIn("Occurrences: 1", output.getvalue())

    def test_all_modes_same_session(self):
        self.build({"a": "red"})
        output = io.StringIO()
        args = ["search.py", str(self.root), "--db", str(self.path)]
        commands = ["red", ":sqlite", "red", ":indexed", "red", ":literal", "red",
                    ":brute", "red", ":fts", ":quit"]
        with patch("sys.argv", args), redirect_stdout(output), \
                patch("builtins.input", side_effect=commands):
            self.assertEqual(main(), 0)
        self.assertEqual(output.getvalue().count("Matching files: 1"), 5)
