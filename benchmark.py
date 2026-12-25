"""Reproducible local benchmark. No user documents are read."""

from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from engine import Index, brute_force

QUERIES = ("network", "network security", '"computer network"', "absent")


def benchmark(count):
    with TemporaryDirectory() as folder:
        root = Path(folder)
        for i in range(count):
            body = f"Document {i} covers local data and storage.\n" * 8
            if i % 2 == 0:
                body += "Computer network design\n"
            if i % 3 == 0:
                body += "Security and network operations\n"
            (root / f"{i}.txt").write_text(body, encoding="utf-8")
        builds = []
        for _ in range(3):
            index = Index(root)
            builds.append(index.elapsed)
        print(count, "files, tokens", index.tokens, "build ms", round(median(builds)*1000, 3))
        for query in QUERIES:
            scans, lookups = [], []
            for _ in range(5):
                scan = brute_force(query, root)
                lookup = index.search(query)
                if scan.errors or lookup.errors or scan.matches != lookup.matches:
                    raise RuntimeError(f"Mismatch or read error for {query}")
                scans.append(scan.elapsed)
                lookups.append(lookup.elapsed)
            a, b = median(scans), median(lookups)
            print(query, scan.file_count, f"{a*1000:.3f} ms {b*1000:.6f} ms {a/b:.1f}x")


if __name__ == "__main__":
    for size in (100, 1000):
        benchmark(size)
