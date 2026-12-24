"""Compile supported measurements into read-only, parameterized DuckDB queries."""

import re
from pathlib import Path

import duckdb

from data.collect import OUTPUT

from .planning import STATES, Unsupported, scope

TABLES = "orders customers order_items order_reviews order_payments products product_category_name_translation review_documents"
FACTS = Path(__file__).with_name("facts.sql").read_text()


def database():
    db = duckdb.connect(config={"threads": 2, "memory_limit": "512MB"})
    for table in TABLES.split():
        db.read_parquet(str(OUTPUT / f"{table}.parquet")).create_view(table)
    db.execute(FACTS)
    return db


def records(db, sql, args):
    cursor = db.execute(sql, args)
    names = [c[0] for c in cursor.description]
    return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]


def cash(n):
    return f"R$ {n:,.2f}"


def pct(n, d):
    return round(100 * n / d, 1) if d else None


def measure(db, req, mode):
    where, args = scope(req)
    by_day = len(req.period) > 4
    period = "purchased" if by_day else "date_trunc('month', purchased)"
    base = f"WITH scoped AS (SELECT * FROM facts WHERE {where})\n"
    sql = []

    def query(body):
        sql.append(base + body)
        return records(db, base + body, args)

    stats = query("""SELECT count(*) AS n, count(score) AS rated, countif(score<=2) AS low,
      count(days_late) AS delivered, countif(days_late>0) AS late,
      countif(status='canceled') AS canceled, countif(status='delivered' AND goods IS NOT NULL) AS sold,
      sum(goods) FILTER (status='delivered')::DOUBLE AS sales,
      avg(score)::DOUBLE AS average FROM scoped""")[0]
    if not stats["n"]:
        raise Unsupported(
            "No orders match these filters. Try a wider date range or another state."
        )
    n = stats["n"]
    description = f"{n:,} orders in the selected purchase period."
    metric = "Orders"
    unit = "count"
    series = ["Orders"]
    formula = "count(*)"
    selected = "TRUE"
    group = "state"
    headline = f"{n:,} orders"
    note = "Order volume includes all statuses. Compare cancellations before interpreting volume as completed sales."
    check = "Compare delivered sales with purchase volume for the same period."
    cohort = "score <= 2"
    term = "problem with my order"
    compare = []

    def require(value):
        if not value:
            raise Unsupported(
                "There are too few matching records for this comparison. Broaden your filters."
            )

    if mode == "delivery":
        selected = "score IS NOT NULL AND days_late IS NOT NULL"
        rows = query(f"""SELECT days_late>0 AS delayed, count(*) AS n, countif(score<=2) AS low
          FROM scoped WHERE {selected} GROUP BY 1 ORDER BY 1 DESC""")
        require(len(rows) == 2)
        a, b = rows
        x, y = pct(a["low"], a["n"]), pct(b["low"], b["n"])
        metric = "Low-rating rate"
        unit = "percent"
        series = ["Late", "On time or early"]
        formula = "100.0*avg((score<=2)::INT) FILTER (days_late>0), 100.0*avg((score<=2)::INT) FILTER (days_late<=0)"
        compare = [
            {"label": name, "value": v, "n": r["n"], "count": r["low"]}
            for name, v, r in zip(series, [x, y], rows, strict=True)
        ]
        headline = f"{x:.1f}% of late deliveries received low ratings"
        description = f"{a['low']:,} of {a['n']:,} late orders received one or two stars, compared with {b['low']:,} of {b['n']:,} on-time or early orders ({y:.1f}%)."
        note = "The comparison uses each order’s latest rating and calendar delivery date. The gap is an association. Products, sellers and review timing may also affect ratings."
        check = "Compare complaints on orders delivered on time to look for other explanations."
        cohort = "days_late>0 AND score<=2"
        term = "late delivery"
    elif mode == "delay":
        require(stats["delivered"])
        metric = "Late deliveries"
        unit = "percent"
        series = ["Late delivery rate"]
        selected = "days_late IS NOT NULL"
        formula = "100.0*avg((days_late>0)::INT)"
        rate = pct(stats["late"], stats["delivered"])
        headline = f"{rate}% arrived after the promised date"
        description = f"{stats['late']:,} of {stats['delivered']:,} delivered orders with known dates arrived late."
        note = "Delivery on the estimated calendar day counts as on time. The records do not attribute responsibility to a particular carrier."
        cohort = "days_late>0"
        term = "late delivery"
        check = "Check whether delays concentrate in a particular state or product category."
    elif mode in ("ratings", "feedback"):
        require(stats["rated"])
        metric = "Low-rating rate"
        unit = "percent"
        series = ["One or two stars"]
        formula = "100.0*avg((score<=2)::INT)"
        selected = "score IS NOT NULL"
        headline = f"{pct(stats['low'], stats['rated'])}% gave one or two stars"
        description = f"The latest ratings on {stats['rated']:,} orders averaged {stats['average']:.2f} out of 5. {stats['low']:,} orders received a low rating."
        note = "Rates cover all rated orders in the filters. Retrieved comments illustrate the search topic and cannot measure its frequency."
        term = "bad product quality"
        check = "Compare low ratings for late deliveries with those for on-time orders."
    elif mode == "sales":
        require(stats["sold"])
        metric = "Delivered merchandise"
        series = ["Item sales"]
        unit = "currency"
        formula = "sum(goods)"
        selected = "status='delivered' AND goods IS NOT NULL"
        headline = f"{cash(stats['sales'])} in delivered sales"
        description = f"{stats['sold']:,} delivered orders averaged {cash(stats['sales'] / stats['sold'])} in merchandise per order."
        note = "The total uses item prices by purchase date, excluding freight and undelivered orders. It measures merchandise value before refunds, not net revenue."
        check = "Compare order count and value per order to separate changes in volume from basket size."
        cohort = "status='delivered' AND score<=2"
        term = "expensive price shipping cost"
    elif mode == "cancellation":
        metric = "Cancellation rate"
        series = ["Canceled orders"]
        unit = "percent"
        formula = "100.0*avg((status='canceled')::INT)"
        headline = f"{pct(stats['canceled'], n)}% of orders were canceled"
        description = f"{stats['canceled']:,} of {n:,} purchases ended in cancellation."
        note = "Unavailable items have a separate status. Comments describe individual experiences and cannot establish a cancellation reason for every order."
        check = (
            "Compare cancellation rates across states with similar purchase volumes."
        )
        cohort = "status='canceled'"
        term = "order cancellation refund"
    elif mode in ("seller", "category", "state", "payment"):
        dim = {
            "seller": "unnest(merchants)",
            "category": "unnest(categories)",
            "state": "state",
            "payment": "payment_type",
        }[mode]
        title = {
            "seller": "seller",
            "category": "category",
            "state": "state",
            "payment": "payment method",
        }[mode]
        q = req.question.lower()
        if mode == "payment":
            rows = query("""SELECT payment_type AS label, count(DISTINCT order_id) AS n,
              sum(payment_value)::DOUBLE AS value FROM scoped JOIN order_payments USING (order_id)
              GROUP BY 1 ORDER BY value DESC, label""")
            unit = "currency"
            metric = "Recorded payment value"
            term = "credit card payment"
            note = "Each payment is counted once. Split payments can put one order in multiple groups. These are recorded amounts, with no attempt or failure log."
            check = "Compare payment value with delivered merchandise, which excludes freight and undelivered orders."
        elif re.search(r"sales|revenue|gmv|vendas|receita|faturamento", q):
            # Attribute the price of each item only once, even on multi-seller orders.
            label = {
                "category": "coalesce(t.product_category_name_english,p.product_category_name,'unknown')",
                "seller": "i.seller_id",
                "state": "s.state",
            }[mode]
            rows = query(f"""SELECT {label} AS label, count(DISTINCT s.order_id) AS n,
                    sum(i.price)::DOUBLE AS value FROM scoped s
                    JOIN order_items i ON s.order_id=i.order_id
                    JOIN products p ON i.product_id=p.product_id
                    LEFT JOIN product_category_name_translation t USING (product_category_name)
                    WHERE s.status='delivered' GROUP BY 1 ORDER BY value DESC,label LIMIT 10""")
            unit = "currency"
            metric = "Delivered merchandise"
            term = "price quality"
            note = "Ranked by the delivered items attributed to each group. Shipping charges are excluded. An order can span multiple groups."
            check = "Compare volume and value per order before interpreting the sales ranking."
            cohort = "status='delivered'"
        elif re.search(
            r"order count|how many orders|most orders|purchase volume|order volume|number of orders",
            q,
        ):
            rows = query(f"""SELECT label, count(*) AS n, count(*) AS value
              FROM (SELECT {dim} AS label FROM scoped) GROUP BY 1 ORDER BY value DESC,label LIMIT 10""")
            unit = "count"
            metric = "Orders"
            term = "order delivery"
            note = "Orders count once per group. An order with multiple sellers or categories can appear in several groups."
            check = "Compare delivered sales with the order count."
            cohort = "TRUE"
        else:
            bad = (
                "days_late>0"
                if any(
                    w in req.question.lower()
                    for w in ("delay", "late", "delivery", "atras")
                )
                else "score<=2"
            )
            event = "late deliveries" if bad == "days_late>0" else "low ratings"
            metric = "Late delivery rate" if bad == "days_late>0" else "Low-rating rate"
            term = "late delivery" if bad == "days_late>0" else "poor quality"
            if "cancel" in q:
                bad = "status='canceled'"
                metric = "Cancellation rate"
                event = "cancellations"
                term = "order cancellation"
            cohort = bad
            unit = "percent"
            threshold = 50 if n >= 5000 else 10 if n >= 200 else 2
            rows = query(f"""SELECT label, count(event) AS n, round(100*avg(event::INT),2) AS value
              FROM (SELECT {dim} AS label, {bad} AS event FROM scoped)
              GROUP BY label HAVING count(event)>={threshold} ORDER BY value DESC,n DESC,label LIMIT 10""")
            note = f"Ranked by {event}, with at least {threshold} eligible orders per {title}. Each order counts once per group. Multi-item orders may belong to multiple groups."
            check = f"Check whether different product mixes or order counts explain the gap between {title} groups."
        require(rows)
        for row in rows:
            row["key"] = row["label"]
            row["label"] = STATES.get(
                row["label"], row["label"].replace("_", " ").title()
            )
            if mode == "seller":
                row["label"] = "Seller " + row["key"][:8]
        leader = rows[0]
        headline = f"{leader['label']} leads at " + (
            cash(leader["value"])
            if unit == "currency"
            else f"{leader['value']:,} orders"
            if unit == "count"
            else f"{leader['value']:.1f}%"
        )
        description = (
            f"The leading {title} covers {leader['n']:,} eligible orders. " + note
        )
        note = "Comments below are individual examples linked to this group."
        key = leader["key"].replace("'", "''")
        group = {
            "seller": f"list_contains(merchants,'{key}')",
            "category": f"list_contains(categories,'{key}')",
            "state": f"state='{key}'",
            "payment": f"order_id IN (SELECT order_id FROM order_payments WHERE payment_type='{key}')",
        }[mode]
        cohort = f"({cohort}) AND {group}"
        series = [metric]
    if mode not in ("seller", "category", "state", "payment"):
        # Ignore extremely sparse boundary months on the trend only.
        rows = query(f"""SELECT {period}::DATE::VARCHAR AS label, count(*) AS n, {formula}
              FROM scoped WHERE {selected} GROUP BY 1 ORDER BY 1""")
        points = [
            {
                "label": r["label"],
                "n": r["n"],
                "values": [
                    round(float(v), 2) if v is not None else None
                    for v in list(r.values())[2:]
                ],
            }
            for r in rows
        ]
        if not req.period or len(req.period) == 4:
            trimmed = [r for r in points if "2017-01" <= r["label"][:7] <= "2018-08"]
            if len(trimmed) >= 2:
                points = trimmed
        if mode in ("sales", "orders") and len(points) > 1:
            best = max(points, key=lambda p: p["values"][0])
            description += f" The highest plotted {'day' if by_day else 'month'} was {best['label'][: 10 if by_day else 7]} ({cash(best['values'][0]) if mode == 'sales' else format(best['values'][0], ',.0f')})."
        kind = "trend"
    else:
        kind = "ranking"
        points = [
            {"label": r["label"], "n": r["n"], "values": [r["value"]], "key": r["key"]}
            for r in rows
        ]
    return (
        {
            "headline": headline,
            "description": description,
            "note": note,
            "check": check,
            "orders": n,
            "compare": compare,
            "chart": {
                "kind": kind,
                "metric": metric,
                "unit": unit,
                "series": series,
                "points": points,
                "by_day": by_day,
            },
            "sql": sql,
            "parameters": [str(a) for a in args],
        },
        cohort,
        term,
    )
