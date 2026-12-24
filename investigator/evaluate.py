"""Check multilingual retrieval on a small, fixed set of known relevant reviews."""

import json
from pathlib import Path
from statistics import mean

from .retrieval import Search

# Prefixes resolve uniquely to specific reviewed records. Other relevant records
# are unjudged, so report known-item hit rate rather than full-corpus recall.
QUERIES = [
    ("The delivery was overdue", ["7eaac748", "f6cdef6e", "4ca57be7"]),
    (
        "My order was delivered in the wrong colour",
        ["dc2faf05", "6083a0b5", "f82ff4f3"],
    ),
    ("Some pieces were missing", ["fdde7e08", "f82331c7", "0de61db8"]),
    ("I want my money back", ["eead5d4c", "37abb732", "fbe56206"]),
    ("I received damaged goods", ["4a404516", "97aa31bf", "24fe4ba2"]),
    ("Freight charges were too high", ["0ae08f5e", "7030ebd1", "ebb30518"]),
    ("I paid with a credit card", ["5d629ac0", "f1f7c913", "7ee0b28d"]),
    ("Produto de péssima qualidade", ["2c953461", "b217a216", "2d4eb0f8"]),
    ("Entrega rápida", ["5f492814", "38d85762", "067b7c9c"]),
    ("O produto veio na cor errada", ["dc2faf05", "6083a0b5", "f82ff4f3"]),
    ("Faltou uma peça", ["fdde7e08", "f82331c7", "0de61db8"]),
    ("Frete muito caro", ["0ae08f5e", "7030ebd1", "ebb30518"]),
]


def evaluate():
    search = Search()
    ids = [doc[6:14] for doc, _ in search.rows]
    for _, targets in QUERIES:
        assert all(ids.count(t) == 1 for t in targets)
    results = {}
    for method in ("bm25", "dense", "hybrid"):
        ranks = []
        for query, targets in QUERIES:
            rows = search.rank(query, k=10, method=method)
            rank = next(
                (i + 1 for i, r in enumerate(rows) if r["id"][6:14] in targets), None
            )
            ranks.append(rank)
        results[method] = {
            "hit_at_10": round(mean(int(r is not None) for r in ranks), 3),
            "mrr_at_10": round(mean(1 / r if r else 0 for r in ranks), 3),
            "ranks": ranks,
        }
    return {"questions": len(QUERIES), "results": results}


if __name__ == "__main__":
    results = evaluate()
    print(json.dumps(results, indent=2))
    (Path(__file__).parents[1] / "docs" / "retrieval-results.json").write_text(
        json.dumps(results, indent=2) + "\n"
    )
