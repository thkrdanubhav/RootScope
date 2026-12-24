"""Download Olist once, verify its contents and prepare local SQL and RAG inputs."""

import hashlib
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import duckdb

ROOT = Path(__file__).resolve().parent
RAW = ROOT / "raw"
OUTPUT = ROOT / "processed"
SOURCE = "https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce"
DOWNLOAD = "https://www.kaggle.com/api/v1/datasets/download/olistbr/brazilian-ecommerce"
CHECKSUMS = json.loads((ROOT / "olist_checksums.json").read_text())
MONEY = {"price", "freight_value", "payment_value"}


def extract_verified(archive: Path, folder: Path) -> None:
    """Accept only the nine known files, even if Kaggle repackages the ZIP."""
    with ZipFile(archive) as bundle:
        if sorted(bundle.namelist()) != sorted(CHECKSUMS):
            raise ValueError("Olist file list changed. Review the new release first.")
        for name, expected in CHECKSUMS.items():
            content = bundle.read(name)
            if hashlib.sha256(content).hexdigest() != expected:
                raise ValueError(f"Unexpected contents in {name}. Check the source.")
            (folder / name).write_bytes(content)


def get_csvs() -> Path:
    RAW.mkdir(exist_ok=True)
    archive = RAW / "olist.zip"
    csv_dir = RAW / "olist"
    with TemporaryDirectory(dir=RAW) as tmp:
        stage = Path(tmp)
        download = stage / "olist.zip"
        if not archive.exists():
            print("Downloading the Olist archive from Kaggle…", flush=True)
            subprocess.run(
                [
                    "curl",
                    "-fLsS",
                    "--retry",
                    "2",
                    "--max-time",
                    "180",
                    DOWNLOAD,
                    "-o",
                    str(download),
                ],
                check=True,
            )
        extract_verified(archive if archive.exists() else download, stage)
        if download.exists():
            download.replace(archive)
        csv_dir.mkdir(exist_ok=True)
        for name in CHECKSUMS:
            (stage / name).replace(csv_dir / name)
    return csv_dir


def prepare_tables(db, folder: Path, stage: Path) -> dict:
    """Keep each table at its original level, including orders with several items."""
    counts = {}
    for name in CHECKSUMS:
        table = (
            name.removeprefix("olist_")
            .removesuffix("_dataset.csv")
            .removesuffix(".csv")
        )
        source = db.read_csv(str(folder / name), sample_size=-1, parallel=False)
        # Monetary values need exact cents. ZIP prefixes can start with zero.
        types = {c: "DECIMAL(18,2)" for c in source.columns if c in MONEY}
        types.update(
            {c: "VARCHAR" for c in source.columns if c.endswith("zip_code_prefix")}
        )
        if types:
            source = db.read_csv(
                str(folder / name), dtype=types, sample_size=-1, parallel=False
            )
        source.write_parquet(str(stage / f"{table}.parquet"), compression="zstd")
        db.read_parquet(str(stage / f"{table}.parquet")).create_view(table)
        counts[table] = db.sql(f"SELECT count(*) FROM {table}").fetchone()[0]
    return counts


def prepare_documents(db, stage: Path) -> int:
    """Each short review becomes a single document with a stable citation ID."""
    query = (ROOT / "review_documents.sql").read_text()
    path = stage / "review_documents.parquet"
    db.sql(query).write_parquet(str(path), compression="zstd")
    db.read_parquet(str(path)).create_view("documents")
    count, unique, empty = db.sql("""
        SELECT count(*), count(DISTINCT doc_id), countif(length(text) = 0)
        FROM documents
    """).fetchone()
    if not count or count != unique or empty:
        raise ValueError("Review documents must be nonempty and have unique IDs.")
    return count


def collect() -> dict:
    folder = get_csvs()
    OUTPUT.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=OUTPUT) as tmp, duckdb.connect() as db:
        stage = Path(tmp)
        counts = prepare_tables(db, folder, stage)
        documents = prepare_documents(db, stage)
        if (
            db.sql("SELECT count(DISTINCT order_id) FROM orders").fetchone()[0]
            != counts["orders"]
        ):
            raise ValueError("Missing or duplicate order IDs.")
        if db.sql(
            "SELECT count(*) FROM order_reviews ANTI JOIN orders USING (order_id)"
        ).fetchone()[0]:
            raise ValueError("Unmatched review order IDs.")
        profile = {
            "source": SOURCE,
            "license": "CC BY-NC-SA 4.0",
            "source_rows": counts,
            "total_source_rows": sum(counts.values()),
            "review_documents": documents,
            "reviews_without_text": counts["order_reviews"] - documents,
            "distinct_customers": db.sql(
                "SELECT count(DISTINCT customer_unique_id) FROM customers"
            ).fetchone()[0],
            "purchase_date_range": list(
                db.sql("""
                SELECT min(order_purchase_timestamp)::DATE::VARCHAR,
                       max(order_purchase_timestamp)::DATE::VARCHAR FROM orders
            """).fetchone()
            ),
        }
        (stage / "profile.json").write_text(json.dumps(profile, indent=2) + "\n")
        for file in stage.iterdir():
            file.replace(OUTPUT / file.name)
    return profile


if __name__ == "__main__":
    print(json.dumps(collect(), indent=2))
