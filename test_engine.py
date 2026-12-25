"""Week 2 behavioral and engine equivalence tests."""

import io
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import search
from engine import Index, brute_force
from tokenizer import tokenize


class EngineTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.file = self.root / "one.txt"
        self.file.write_bytes(b"Red fox fox fox\nBlue hare\n")
        sub = self.root / "dir"
        sub.mkdir()
        (sub / "two.TXT").write_bytes(b"red foxes\nblue fox")
        (sub / "skip.md").write_bytes(b"red fox")

    def check(self, query, files, count):
        result = Index(self.root).search(query)
        scan = brute_force(query, self.root)
        self.assertEqual(result.matches, scan.matches)
        self.assertEqual(result.errors, scan.errors)
        self.assertEqual((result.file_count, result.occurrences), (files, count))
        return result

    def test_and_across_lines(self):
        self.check("Blue RED red", 2, 4)
        self.check("foxes hare", 0, 0)

    def test_phrase_order_and_boundaries(self):
        self.check('"red fox"', 1, 1)
        self.check('"fox blue"', 0, 0)
        self.check('"fox red"', 0, 0)

    def test_mixed(self):
        self.check('"red fox" hare', 1, 2)
        self.check('"red fox" "blue fox"', 0, 0)

    def test_positions_and_overlap(self):
        index = Index(self.root)
        self.assertEqual(list(index.postings["fox"][0][1]), [1, 2, 3])
        self.check('"fox fox"', 1, 2)

    def test_unicode(self):
        self.file.write_text("Straße Cafe\u0301-１２", encoding="utf-8-sig")
        result = self.check('"STRASSE CAFÉ 12"', 1, 1)
        self.assertEqual(result.matches[0].excerpt, "Straße Cafe\u0301-１２")
        self.assertEqual(tokenize("a_b...猫 42"), ["a", "b", "猫", "42"])

    def test_invalid_queries(self):
        index = Index(self.root)
        for query in [" ", "...", '"red', '""', 'fox "!"']:
            with self.assertRaises(ValueError):
                index.search(query)
            with self.assertRaises(ValueError):
                brute_force(query, self.root)

    def test_bad_file(self):
        self.file.write_bytes(b"fox\n" * 5000 + b"\xff")
        self.assertEqual(len(self.check("fox", 1, 1).errors), 1)

    def test_inaccessible(self):
        with patch.object(Path, "open", side_effect=PermissionError("denied")):
            self.assertEqual(len(self.check("red", 0, 0).errors), 2)

    def test_snapshot(self):
        index = Index(self.root)
        self.file.write_bytes(b"new")
        with patch.object(Path, "open", side_effect=AssertionError):
            self.assertEqual(index.search("hare").occurrences, 1)
        self.check("new", 1, 1)
        self.check("hare", 0, 0)

    def test_empty(self):
        with TemporaryDirectory() as folder:
            self.assertEqual(Index(Path(folder)).search("foo").matches, [])

    def test_cli(self):
        out = io.StringIO()
        queries = iter(["fox", ":indexed", "fox", ":rebuild", "fox", ":literal", "oxe", ":quit"])

        def prompt(_):
            query = next(queries)
            if query == ":rebuild":
                self.file.write_bytes(b"changed")
            return query

        with patch("sys.argv", ["search.py", str(self.root), "--mode", "brute"]), \
                patch("builtins.input", side_effect=prompt), redirect_stdout(out):
            self.assertEqual(search.main(), 0)
        totals = [line for line in out.getvalue().splitlines() if line.startswith("Occurrences")]
        self.assertEqual(totals, ["Occurrences: 4"] * 2 + ["Occurrences: 1"] * 2)
