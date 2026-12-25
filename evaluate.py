"""Fixed editorial judgments. Grade 2 answers the topic, 1 mentions it, 0 unrelated."""

from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory

from ranked import search_ranked
from storage import Store

# Freeze judgments independently of scores. Grade 2 alone counts as relevant.
JUDGMENTS = {
    "backup": {"backup": 2, "restore": 2, "catalog": 1, "travel": 1},
    "network security": {"network": 2, "firewall": 2, "catalog": 1, "travel": 1},
    '"solar power"': {"solar": 2, "panels": 2, "catalog": 1, "travel": 1},
}
DOCUMENTS = {
    "backup": "Backup guide. Schedule a daily encrypted copy and test recovery monthly.",
    "restore": "How to restore a backup. Verify checksums before importing the files.",
    "network": "Network security checklist. Isolate guest devices and update routers.",
    "firewall": "Improve network security by blocking incoming traffic on unused ports.",
    "solar": "Solar power guide. Size panels for daily energy demand and winter sunlight.",
    "panels": "Solar power installation. Angle panels toward the equator and avoid shade.",
    "catalog": "Index: backup, backup, backup, network security, network security, solar power. "
               + "See the separate reference volume for these topics. " * 12,
    "travel": "Conference itinerary: backup, network security, solar power. Lunch at noon.",
    "garden": "When planting potatoes, leave space for new growth.",
}


def evaluate() -> None:
    with TemporaryDirectory() as folder:
        root = Path(folder)
        for name, body in DOCUMENTS.items():
            (root / f"{name}.txt").write_text(body, encoding="utf-8")
        with Store(root, root / "eval.db") as store:
            store.rebuild()
            for method in ("tfidf", "bm25"):
                metrics = []
                for query, grades in JUDGMENTS.items():
                    hits = search_ranked(store, query, method).hits
                    names = [hit.path.stem for hit in hits]
                    ranks = [i for i, name in enumerate(names, 1) if grades.get(name) == 2]
                    row = (int(1 in ranks), sum(i <= 5 for i in ranks) / 5,
                           1 / ranks[0] if ranks else 0)
                    metrics.append(row)
                    print(method, query, names, row)
                print(method, "mean", list(map(mean, zip(*metrics))))


if __name__ == "__main__":
    evaluate()
