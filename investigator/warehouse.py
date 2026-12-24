"""Build a per-request, read-only analysis database and run bounded aggregates."""

import math
import re
from contextlib import closing, contextmanager
from datetime import date
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock, Timer

import duckdb
import sqlglot
from sqlglot import exp

from .index import LOCAL
from .planning import Unsupported, scope

BUILD = Lock()
ROW_LIMIT = 100
TABLES = {"orders", "items", "payments"}
# Accept a small analytical subset. Re-emit the parsed statement, never the input.
NODES = {
    "select",
    "from",
    "table",
    "identifier",
    "alias",
    "column",
    "literal",
    "star",
    "where",
    "group",
    "having",
    "order",
    "ordered",
    "limit",
    "distinct",
    "filter",
    "case",
    "if",
    "nullif",
    "coalesce",
    "cast",
    "datatype",
    "null",
    "boolean",
    "paren",
    "eq",
    "neq",
    "gt",
    "gte",
    "lt",
    "lte",
    "is",
    "between",
    "in",
    "like",
    "ilike",
    "and",
    "or",
    "not",
    "add",
    "sub",
    "mul",
    "div",
    "mod",
    "neg",
    "abs",
    "round",
    "ceil",
    "floor",
    "count",
    "countif",
    "sum",
    "avg",
    "min",
    "max",
    "median",
    "stddev",
    "percentilecont",
    "year",
    "month",
    "week",
    "day",
    "quarter",
    "dayofweek",
    "dayofmonth",
    "dayofyear",
    "monthname",
    "dayname",
    "timestamptrunc",
    "datetrunc",
    "extract",
    "var",
    "timetostr",
    "lower",
    "upper",
}


class QueryError(ValueError):
    """A tool observation that can be used to correct the next proposal."""


def checked(sql, *, cohort=False):
    if not sql or len(sql) > 1800 or sql.count("(") > 60:
        raise QueryError("Use a shorter statement.")
    try:
        trees = sqlglot.parse(sql, read="duckdb")
    except (sqlglot.errors.SqlglotError, RecursionError, ValueError) as exc:
        raise QueryError("Invalid DuckDB syntax. Rewrite as a simple SELECT.") from exc
    if len(trees) != 1 or not isinstance(trees[0], exp.Select):
        raise QueryError("Only one SELECT is allowed.")
    tree = trees[0]
    nodes = list(tree.walk())
    if len(nodes) > 240 or any(n.depth > 30 for n in nodes):
        raise QueryError("Simplify this query.")
    if (
        tree.find(exp.Join)
        or tree.find(exp.Subquery)
        or len(list(tree.find_all(exp.Select))) > 1
    ):
        raise QueryError(
            "Remove all joins and nested SELECTs. items already includes purchased, state, status, score, category, seller_id and delivered sales. payments also has purchased. Apply date filters directly on the chosen table with YEAR(purchased)."
        )
    for node in nodes:
        if node.key not in NODES or node.comments:
            raise QueryError(
                f"Unsupported syntax ({node.key}). Use one table and basic SQL."
            )
        if isinstance(node, exp.Identifier) and not re.fullmatch(
            r"[A-Za-z_][A-Za-z0-9_ ]{0,63}", node.name
        ):
            raise QueryError("Use short, simple identifiers.")
        if isinstance(node, exp.Star) and not isinstance(node.parent, exp.Count):
            raise QueryError("Use COUNT(*) or name the columns.")
        if isinstance(node, exp.Literal) and len(node.name) > 100:
            raise QueryError("Use shorter values.")
        if isinstance(node, exp.DataType) and node.sql() not in {
            "INT",
            "BIGINT",
            "DOUBLE",
            "FLOAT",
            "DATE",
            "TIMESTAMP",
            "TEXT",
            "BOOLEAN",
        }:
            raise QueryError("Unsupported cast.")
    tables = list(tree.find_all(exp.Table))
    if (
        len(tables) != 1
        or not isinstance(tables[0].this, exp.Identifier)
        or tables[0].name.lower() not in TABLES
        or tables[0].db
        or tables[0].catalog
        or len(list(tree.find_all(exp.Select))) != 1
    ):
        raise QueryError(
            "Query one of orders, items or payments without joins or subqueries."
        )
    if cohort:
        if {k for k, v in tree.args.items() if v} - {
            "expressions",
            "from_",
            "where",
        } or tree.find(exp.AggFunc):
            raise QueryError("Give only a WHERE condition for review search.")
    else:
        if len(tree.expressions) > 9 or not any(
            e.find(exp.AggFunc) for e in tree.expressions
        ):
            raise QueryError(
                "Select up to nine columns including an aggregate such as COUNT(*)."
            )
        if tree.find(exp.Column) is None and not tree.find(exp.Count):
            raise QueryError("Measure a column in the archive.")
        if tree.args.get("limit"):
            literal = tree.args["limit"].expression
            if (
                not isinstance(literal, exp.Literal)
                or not literal.is_int
                or not 1 <= int(literal.name) <= ROW_LIMIT
            ):
                raise QueryError(f"LIMIT must be between 1 and {ROW_LIMIT}.")
        else:
            tree = tree.limit(ROW_LIMIT + 1)
    return tree.sql(dialect="duckdb", comments=False)


def build(source, req, path):
    where, args = scope(req)
    # ATTACH/DETACH operate across cursors. Keep this short section serialized.
    with BUILD, closing(source.cursor()) as db:
        db.execute("ATTACH '" + str(path).replace("'", "''") + "' AS snapshot")
        try:
            db.execute(
                f"""CREATE TEMP TABLE selected AS
                SELECT order_id, purchased,state,status,score,days_late,doc_id,
                goods,freight, CASE WHEN status='delivered' THEN goods END AS sales
                FROM facts WHERE {where}""",
                args,
            )
            n = db.execute("SELECT count(*) FROM selected").fetchone()[0]
            if not n:
                raise Unsupported("No purchases match the selected filters.")
            db.execute("""CREATE TABLE snapshot.orders AS
                SELECT s.*, o.order_delivered_customer_date::DATE - s.purchased AS delivery_days,
                CASE WHEN days_late>0 THEN 'late'
                     WHEN days_late<=0 THEN 'on_time' END AS delivery_group
                FROM selected s JOIN orders o USING(order_id)""")
            db.execute("""CREATE TABLE snapshot.items AS
                SELECT s.order_id,purchased,state,status,score,days_late,
                coalesce(t.product_category_name_english,p.product_category_name,'unknown') AS category,
                i.seller_id, i.price, i.freight_value AS freight,
                CASE WHEN status='delivered' THEN i.price END AS sales
                FROM selected s JOIN order_items i USING(order_id)
                JOIN products p USING(product_id)
                LEFT JOIN product_category_name_translation t USING(product_category_name)""")
            db.execute("""CREATE TABLE snapshot.payments AS
                SELECT s.order_id,purchased,state,status,score,days_late,
                payment_type,payment_value,payment_installments
                FROM selected s JOIN order_payments USING(order_id)""")
            return n
        finally:
            db.execute("DETACH snapshot")


@contextmanager
def warehouse(source, req):
    with TemporaryDirectory(dir=LOCAL) as folder:
        path = Path(folder) / "archive.db"
        count = build(source, req, path)
        with closing(
            duckdb.connect(
                str(path),
                read_only=True,
                config={
                    "enable_external_access": "false",
                    "threads": 1,
                    "memory_limit": "128MB",
                    "temp_directory": "",
                    "lock_configuration": "true",
                },
            )
        ) as db:
            yield db, count


def execute(db, statement):
    timer = Timer(4, db.interrupt)
    timer.start()
    try:
        return db.execute(statement).fetchall()
    except duckdb.Error as exc:
        raise QueryError(str(exc).splitlines()[0][:180]) from exc
    finally:
        timer.cancel()
        timer.join()


def scalar(value):
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, (float, Decimal)):
        if not math.isfinite(value):
            raise QueryError("Non-finite result. Check the denominator or use NULLIF.")
        return round(float(value), 6)
    return value


def measure(db, sql):
    statement = checked(sql)
    rows = execute(db, statement)
    columns = [item[0] for item in db.description]
    return {
        "sql": statement,
        "columns": columns,
        "rows": [[scalar(v) for v in row] for row in rows[:ROW_LIMIT]],
        "truncated": len(rows) > ROW_LIMIT,
    }


def eligible(db, condition):
    expression = condition.strip() or "TRUE"
    statement = checked(
        f"SELECT doc_id FROM orders WHERE doc_id IS NOT NULL AND ({expression})",
        cohort=True,
    )
    return [r[0] for r in execute(db, statement) if r[0]], statement
