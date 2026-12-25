"""Reproducible local benchmark. No user documents are read."""

from pathlib import Path
from statistics import mean, median
from tempfile import TemporaryDirectory

from engine import Index, brute_force
from persistent import sqlite_search
from storage import Store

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
        ram_times, builds = [], []
        for run in range(4):
            path = root / f"benchmark{run}.sqlite3"
            for mode in (("ram", "sqlite") if run % 2 == 0 else ("sqlite", "ram")):
                if mode == "ram":
                    index = Index(root)
                    ram_times.append(index.elapsed)
                else:
                    with Store(root, path) as initial:
                        builds.append(initial.rebuild())
        with Store(root, path) as saved:
            if not saved.ready:
                raise RuntimeError("Missing saved snapshot")
            print(count, "files, bytes", path.stat().st_size,
                  "RAM build, SQLite build, reopen (ms)",
                  *(round(t * 1000, 4) for t in (median(ram_times), median(builds), saved.open_time)))
            samples = [[], [], []]
            for iteration in range(6):
                for query in QUERIES:
                    results = (brute_force(query, root), index.search(query),
                               sqlite_search(saved, query))
                    if any(r.errors or r.matches != results[0].matches for r in results):
                        raise RuntimeError(f"Mismatch or read error for {query}")
                    times = [r.elapsed * 1000 for r in results]
                    if iteration == 0:
                        print("first pass", query, *(round(t, 5) for t in times))
                    else:
                        for series, value in zip(samples, times):
                            series.append(value)
            for name, series in zip(("scan", "RAM", "SQLite"), samples):
                print(name, f"mean {mean(series):.5f} median {median(series):.5f} ms")
            print("24 equivalent result sets")


if __name__ == "__main__":
    for size in (100, 1000):
        benchmark(size)
