"""Local Week 4 timings in milliseconds. Each fixture lives in a temporary directory."""

import platform
from math import ceil
from pathlib import Path
from statistics import mean, median
from tempfile import TemporaryDirectory
from time import perf_counter

from engine import Index, brute_force
from persistent import sqlite_search
from ranked import search_ranked
from storage import Store
from tokenizer import tokenize

QUERIES = ("network", "0", "network security", '"computer network"', "absent", "net*")


def summary(series):
    return tuple(round(x, 4) for x in (mean(series), median(series),
                                      sorted(series)[ceil(.95 * len(series))-1]))


def benchmark(count: int) -> None:
    with TemporaryDirectory() as folder:
        root = Path(folder)
        prefix = set()
        for i in range(count):
            body = f"Document {i} covers local data and storage.\n" * 8
            if i % 2 == 0:
                body += "Computer network design\n"
            if i % 3 == 0:
                body += "Security and network operations\n"
            path = Path(f"{i}.txt")
            (root / path).write_text(body, encoding="utf-8")
            if any(term.startswith("net") for term in tokenize(body)):
                prefix.add(path)
        # Warm file access equally before timing construction.
        for source in root.glob("*.txt"):
            source.read_bytes()
        ram = Index(root)
        old, new = root / "old.db", root / "new.db"
        with Store(root, old, fts=False) as v1:
            base = v1.rebuild()
        before = old.stat().st_size
        start = perf_counter()
        with Store(root, old) as converted:
            migration = perf_counter() - start
            if not converted.migration_time:
                raise RuntimeError("Expected v1 upgrade")
        with Store(root, new) as fresh:
            build = fresh.rebuild()
        with Store(root, old) as saved:
            print(count, "RAM/v1/v2 build, migration incl open, reopen ms",
                  *(round(t*1000, 4) for t in (ram.elapsed, base, build, migration, saved.open_time)))
            print("bytes v1/migrated/fresh", before, old.stat().st_size, new.stat().st_size)
            timings = {}
            for iteration in range(6):
                for query in QUERIES:
                    durations = {}
                    expected = prefix
                    if query != "net*":
                        scan = brute_force(query, root)
                        expected = {hit.path for hit in scan.matches}
                        live = (scan, ram.search(query), sqlite_search(saved, query))
                        for name, result in zip(("scan", "ram", "sql"), live):
                            if result.errors or result.matches != scan.matches:
                                raise RuntimeError(f"Live mismatch {query}")
                            durations[name] = result.elapsed
                    for method in ("tfidf", "bm25"):
                        full = search_ranked(saved, query, method, count)
                        top = search_ranked(saved, query, method, 10)
                        if (full.warnings or {hit.path for hit in full.hits} != expected
                                or top.hits != full.hits[:10] or top.total != len(expected)):
                            raise RuntimeError(f"Ranking mismatch {method} {query}")
                        durations[method] = full.elapsed
                        durations[method+"10"] = top.elapsed
                    if not iteration:
                        print("initial", query, *(round(t*1000, 4) for t in durations.values()))
                    else:
                        for name, seconds in durations.items():
                            group = "prefix" if query == "net*" else "shared"
                            timings.setdefault((group, name), []).append(seconds*1000)
            for label, series in timings.items():
                print(*label, len(series), *summary(series))
            print("36 equivalent query rounds")


if __name__ == "__main__":
    print(platform.platform(), platform.processor(), platform.python_version())
    print("First pass scan RAM SQL TF TF10 BM BM10 (prefix only TF TF10 BM BM10)")
    print("Repeated group, engine, n, mean, median, nearest-rank p95")
    for size in (100, 1000):
        benchmark(size)
