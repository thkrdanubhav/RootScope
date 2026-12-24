"""Tiny offline checks, plus reconciliation when the optional local data is present."""

import csv
import json
from zipfile import ZipFile

import duckdb
import pytest

from data.collect import CHECKSUMS, OUTPUT, RAW, extract_verified, prepare_documents
from data.explore import compare, load_delivery, search


def test_wrong_archive_rejected(tmp_path):
    archive = tmp_path / "wrong.zip"
    with ZipFile(archive, "w") as bundle:
        bundle.writestr("wrong.csv", "id\n1")
    with pytest.raises(ValueError, match="file list"):
        extract_verified(archive, tmp_path)


def test_document_identity_and_whitespace(tmp_path):
    with duckdb.connect() as db:
        db.execute("""
            CREATE TABLE order_reviews (
                review_id VARCHAR, order_id VARCHAR, review_score INTEGER,
                review_comment_title VARCHAR, review_comment_message VARCHAR,
                review_answer_timestamp TIMESTAMP
            )
        """)
        db.executemany(
            "INSERT INTO order_reviews VALUES (?, ?, 3, ?, ?, NULL)",
            [
                ("same", "a", "Ótimo", "Produto\r\nbom"),
                ("same", "b", "Só título", None),
                ("other", "c", " ", "\t\n"),
                ("empty", "d", None, None),
            ],
        )
        assert prepare_documents(db, tmp_path) == 2
        assert db.sql(
            "SELECT doc_id, text FROM documents ORDER BY doc_id"
        ).fetchall() == [
            ("olist:same:a", "Ótimo Produto bom"),
            ("olist:same:b", "Só título"),
        ]


@pytest.mark.skipif(
    not (OUTPUT / "profile.json").exists(), reason="Run data.collect first"
)
def test_reconcile_local_snapshot():
    profile = json.loads((OUTPUT / "profile.json").read_text())
    with duckdb.connect() as db:
        for name in CHECKSUMS:
            table = (
                name.removeprefix("olist_")
                .removesuffix("_dataset.csv")
                .removesuffix(".csv")
            )
            with (RAW / "olist" / name).open(encoding="utf-8-sig", newline="") as f:
                # Counting lines would overcount comments containing line breaks.
                raw_count = sum(1 for _ in csv.DictReader(f))
            rows = (
                db.read_parquet(str(OUTPUT / f"{table}.parquet"))
                .count("*")
                .fetchone()[0]
            )
            assert rows == raw_count == profile["source_rows"][table]
        assert profile["total_source_rows"] == 1_550_922
        load_delivery(db)
        assert (
            db.sql("SELECT count(DISTINCT doc_id) FROM documents").fetchone()[0]
            == 42_687
        )
        assert (
            db.sql("SELECT count(DISTINCT order_id) FROM deliveries").fetchone()[0]
            == 95_824
        )
        assert compare(db) == [
            ("Late", 6381, 3983, 62.4, 3835),
            ("On time or early", 89443, 8289, 9.3, 36742),
        ]
        assert search(db, "ATRASO")
        assert search(db, "' OR true --") == []
