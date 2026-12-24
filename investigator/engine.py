"""Coordinate measurements, evidence searches and source-linked synthesis."""

from contextlib import closing
from threading import Lock
from time import perf_counter

from .checks import check_topic
from .diagnosis import sales_change
from .generation import synthesize
from .metrics import database, measure, records
from .planning import TITLES, plan, scope
from .retrieval import Search

EXAMPLES = [
    "How do late deliveries affect customer ratings?",
    "How did sales change over time?",
    "Which categories have the highest share of low ratings?",
    "What do customers say about damaged products?",
    "Which states have the highest late delivery rates?",
    "How often were orders canceled?",
    "Which payment methods were used?",
    "Which sellers have the highest low-rating rates?",
    "How many orders were placed in July 2018?",
]


class Engine:
    def __init__(self):
        self.db = database()
        self.orders = self.db.sql("SELECT count(*) FROM facts").fetchone()[0]
        self.search = Search()
        self.categories = [
            row[0]
            for row in self.db.sql(
                "SELECT DISTINCT unnest(categories) AS category FROM facts ORDER BY category"
            ).fetchall()
        ]
        self.lock = Lock()

    def find(self, db, req, query, condition="TRUE", limit=8, method="hybrid"):
        where, args = scope(req)
        # Only keys enter the search filter. Read text and metadata for finalists.
        sql = f"SELECT doc_id FROM feedback WHERE ({where}) AND ({condition})"
        allowed = [r[0] for r in db.execute(sql, args).fetchall()]
        return self.rank(db, query, allowed, limit, method), len(allowed), sql

    def rank(self, db, query, allowed, limit=6, method="hybrid"):
        with self.lock:
            matches = self.search.rank(query, allowed, limit, method)
        if matches:
            detail = records(
                db,
                """SELECT doc_id, state, score, reviewed::VARCHAR AS reviewed,
                   purchased::VARCHAR AS purchased,days_late,status, order_id
                   FROM feedback WHERE doc_id IN (SELECT unnest(?))""",
                [[m["id"] for m in matches]],
            )
            meta = {r.pop("doc_id"): r for r in detail}
            for m in matches:
                m.update(meta[m["id"]])
        return matches

    def lookup(self, req, method="hybrid"):
        with closing(self.db.cursor()) as db:
            matches, count, _ = self.find(
                db, req, req.question, limit=16, method=method
            )
        return {"reviews": matches, "pool": count, "method": method}

    def investigate(self, req):
        from .agent import events

        return next(event["report"] for event in events(self, req) if "report" in event)

    def standard(self, req, force=False):
        start = perf_counter()
        req, mode, topic = plan(req, self.categories)
        with closing(self.db.cursor()) as db:
            data, cohort, default = measure(db, req, mode)
            if mode == "sales":
                sales_change(db, req, data)
            timed = perf_counter()
            term = topic or default
            if mode == "feedback":
                cohort = "TRUE" if req.rating else "score<=2"
                if "ahead of schedule" in term:
                    cohort = "score>=4"
            # Use the exact rated order from the metric where the comparison depends on a rating.
            if mode in (
                "delivery",
                "delay",
                "ratings",
                "feedback",
                "state",
                "seller",
                "category",
            ):
                cohort = f"({cohort}) AND latest"
            matches, pool, sql = self.find(db, req, term, cohort, 12)
            if len(matches) >= 7:
                # Short stock phrases tend to match strongly. Keep room for detailed accounts.
                rich = [m for m in matches if len(m["text"]) >= 50]
                winner = matches[0]
                matches = (
                    [winner]
                    + [m for m in rich if m != winner]
                    + [m for m in matches[1:] if m not in rich]
                )[:6]
            matches = matches[:6]
            data["sql"].append(sql)
            contrast = []
            # Explicitly test whether the complaint also occurs under another condition.
            if (
                mode in ("delivery", "delay", "ratings", "feedback")
                and not req.rating
                and "ahead of schedule" not in term
            ):
                other = (
                    "days_late<=0 AND score<=2"
                    if mode in ("delivery", "delay")
                    else "score>=4"
                )
                contrast, _, query = self.find(
                    db,
                    req,
                    term
                    if mode not in ("delivery", "delay")
                    else "product arrived damaged or broken",
                    "(" + other + ") AND latest",
                    2,
                )
                data["sql"].append(query)
            if (
                mode in ("delivery", "ratings", "feedback", "delay")
                and contrast
                and matches
            ):
                matches = matches[:4] + contrast
            else:
                contrast = []
            for i, row in enumerate(matches):
                row["contrast"] = bool(contrast and i >= len(matches) - len(contrast))
            retrieved = perf_counter()
            check_topic(db, req, matches, data, force)
        if mode == "feedback" and data.get("topic_check"):
            check = data["topic_check"]
            hits = sum(g["mentions"] for g in check["groups"])
            total = sum(g["n"] for g in check["groups"])
            data["headline"] = f"{hits:,} written reviews mention {check['topic']}"
            data["description"] = (
                f"That’s {100 * hits / total:.1f}% of {total:,} latest written reviews in this selection. The chart shows low ratings across all rated orders."
            )
            data["note"] = (
                "The count includes positive and negative mentions. Read the examples below to see what customers experienced."
            )
        findings, stage = synthesize(matches, self.search, term, force)
        data.update(
            question=req.question,
            filters=req.model_dump(exclude={"question"}),
            mode=mode,
            title=TITLES[mode],
            reviews=matches,
            findings=findings,
            generation=stage,
            term=term,
            pool=pool,
            timings={
                "metrics": round((timed - start) * 1000),
                "retrieval": round((retrieved - timed) * 1000),
                "synthesis": round((perf_counter() - retrieved) * 1000),
            },
        )
        return data
