"""Regression tests using disposable documents only."""

import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import search


class SearchTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.file = self.root / "sample.txt"
        self.file.write_bytes(b"header\nRed Fox RED FOX\nred fox")

    def test_recursive_phrase_and_counts(self) -> None:
        child = self.root / "nested"
        child.mkdir()
        (child / "sample.TXT").write_bytes(b"red fox")
        (child / "ignore.md").write_bytes(b"red fox")
        result = search.search(" red FOX ", self.root)
        self.assertEqual((result.file_count, result.occurrences), (2, 4))
        self.assertEqual(result.matches[0], search.LineMatch(
            Path("sample.txt"), 2, "Red Fox RED FOX", 2))
        self.assertEqual(result.matches[-1].path, Path("nested/sample.TXT"))
        self.assertGreaterEqual(result.elapsed, 0)
        self.assertEqual(self.file.read_bytes(), b"header\nRed Fox RED FOX\nred fox")

    def test_literal_and_non_overlapping(self) -> None:
        self.file.write_bytes(b"a.b axb aaaaa")
        self.assertEqual(search.search("a.b", self.root).occurrences, 1)
        self.assertEqual(search.search("aa", self.root).occurrences, 2)

    def test_excerpt_and_unicode(self) -> None:
        self.file.write_text("x" * 100 + "caf\xe9" + "y" * 100, encoding="utf-8-sig")
        hit = search.search("CAF\xc9", self.root).matches[0]
        self.assertEqual(hit.excerpt, "..." + "x" * 50 + "caf\xe9" + "y" * 50 + "...")

    def test_empty_query(self) -> None:
        with self.assertRaises(ValueError):
            search.search("  ", self.root)

    def test_invalid_roots(self) -> None:
        with self.assertRaises(FileNotFoundError):
            search.search("fox", self.root / "missing")
        with self.assertRaises(NotADirectoryError):
            search.search("fox", self.file)

    def test_bad_encoding_discards_partial_hits(self) -> None:
        (self.root / "bad.txt").write_bytes(b"fox\n" + b"x" * 20000 + b"\xff")
        result = search.search("fox", self.root)
        self.assertEqual(result.occurrences, 3)
        self.assertIn("bad.txt", result.errors[0])

    def test_denied_file(self) -> None:
        with patch.object(Path, "open", side_effect=PermissionError("denied")):
            result = search.search("fox", self.root)
        self.assertEqual(result.errors, ["denied"])
        self.assertEqual(result.file_count, 0)

    def test_denied_subdirectory(self) -> None:
        (self.root / "private").mkdir()
        original = search.os.scandir

        def scan(path):
            if Path(path).name == "private":
                raise PermissionError("private folder")
            return original(path)

        with patch("search.os.scandir", side_effect=scan):
            result = search.search("fox", self.root)
        self.assertEqual(result.errors, ["private folder"])
        self.assertEqual(result.occurrences, 3)

    def test_interactive_session(self) -> None:
        out, err = io.StringIO(), io.StringIO()
        args = ["search.py", "--mode", "sqlite", str(self.root), "--db", str(self.root / "test.db")]
        with patch("sys.argv", args), redirect_stdout(out), redirect_stderr(err):
            with patch("builtins.input", side_effect=["", "FOX", "absent", ":quit"]):
                self.assertEqual(search.main(), 0)
        self.assertIn("non-empty", err.getvalue())
        self.assertIn("sample.txt | sample.txt | line 2", out.getvalue())
        self.assertIn("Occurrences: 3", out.getvalue())
        self.assertIn("No matches found.", out.getvalue())
        self.assertIn("Matching files: 0", out.getvalue())
        self.assertEqual(out.getvalue().count("Search time:"), 2)


if __name__ == "__main__":
    unittest.main()
