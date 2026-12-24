"""Build a portable, exact vector index over the short review documents."""

import hashlib
import json
import subprocess
from pathlib import Path

import duckdb
import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

from data.collect import OUTPUT, ROOT

LOCAL = ROOT.parent / ".local"
ENCODER = LOCAL / "encoder"
INDEX = LOCAL / "index"
CORPUS = OUTPUT / "review_documents.parquet"
REVISION = "2c4055b12046f11709e9df2c122e59ffbdc2f900"
BASE = "https://huggingface.co/Xenova/paraphrase-multilingual-MiniLM-L12-v2/resolve/"
FILES = {
    "tokenizer.json": "b60b6b43406a48bf3638526314f3d232d97058bc93472ff2de930d43686fa441",
    "onnx/model_quantized.onnx": "66fc00f5f29afcaff34092e1bdd20008ca3918265a82fb9695a551e510cc4ebc",
}


def checksum(file):
    with file.open("rb") as fp:
        return hashlib.file_digest(fp, "sha256").hexdigest()


def download():
    ENCODER.mkdir(parents=True, exist_ok=True)
    for name, digest in FILES.items():
        path = ENCODER / Path(name).name
        if path.exists() and checksum(path) == digest:
            continue
        temp = path.with_suffix(".part")
        subprocess.run(
            [
                "curl",
                "-fsSL",
                "--retry",
                "3",
                BASE + REVISION + "/" + name,
                "-o",
                str(temp),
            ],
            check=True,
        )
        if checksum(temp) != digest:
            raise ValueError("Unexpected encoder file. Check the download.")
        temp.replace(path)


class Encoder:
    def __init__(self, threads=2):
        self.tokenizer = Tokenizer.from_file(str(ENCODER / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=128)
        self.tokenizer.enable_padding(pad_id=1, pad_token="<pad>")
        options = ort.SessionOptions()
        options.intra_op_num_threads = threads
        options.inter_op_num_threads = 1
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        self.session = ort.InferenceSession(
            str(ENCODER / "model_quantized.onnx"),
            options,
            providers=["CPUExecutionProvider"],
        )

    def encode(self, texts):
        tokens = self.tokenizer.encode_batch(texts)
        ids = np.array([t.ids for t in tokens], dtype=np.int64)
        mask = np.array([t.attention_mask for t in tokens], dtype=np.int64)
        inputs = {
            "input_ids": ids,
            "attention_mask": mask,
            "token_type_ids": np.zeros_like(ids),
        }
        hidden = self.session.run(
            None, {i.name: inputs[i.name] for i in self.session.get_inputs()}
        )[0]
        weights = mask[:, :, None].astype(np.float32)
        pooled = (hidden * weights).sum(axis=1) / weights.sum(axis=1)
        return pooled / np.maximum(np.linalg.norm(pooled, axis=1, keepdims=True), 1e-8)


def documents():
    with duckdb.connect() as db:
        db.read_parquet(str(CORPUS)).create_view("docs")
        return db.sql("SELECT doc_id, text FROM docs ORDER BY doc_id").fetchall()


def fingerprint(rows):
    digest = hashlib.sha256(REVISION.encode())
    for doc_id, text in rows:
        digest.update(f"{doc_id}\0{text}\0".encode())
    return digest.hexdigest()


def load_vectors(rows):
    path = INDEX / "vectors.npy"
    meta = json.loads((INDEX / "manifest.json").read_text())
    if meta["corpus"] != fingerprint(rows) or meta["vectors"] != checksum(path):
        raise ValueError(
            "The review index has changed. Run python -m investigator.index"
        )
    vectors = np.load(path, mmap_mode="r")
    if vectors.shape != (len(rows), 384):
        raise ValueError("Unexpected embedding dimensions.")
    return vectors


def build():
    download()
    INDEX.mkdir(exist_ok=True)
    rows = documents()
    try:
        return load_vectors(rows).shape
    except (FileNotFoundError, ValueError):
        pass
    encoder = Encoder(4)
    # Bucket by length to avoid padding every short review to a long review.
    texts = sorted({t for _, t in rows}, key=lambda t: (len(t), t))
    vectors = {}
    for start in range(0, len(texts), 64):
        batch = texts[start : start + 64]
        vectors.update(zip(batch, encoder.encode(batch), strict=True))
        if start % 2048 == 0:
            print(f"{start + len(batch):,} / {len(texts):,} unique texts", flush=True)
    array = np.stack([vectors[text] for _, text in rows])
    if not np.allclose(np.linalg.norm(array, axis=1), 1, atol=1e-4):
        raise ValueError("Invalid vector norms.")
    path = INDEX / "vectors.npy"
    np.save(INDEX / "building.npy", array)
    (INDEX / "building.npy").replace(path)
    (INDEX / "manifest.json").write_text(
        json.dumps(
            {
                "corpus": fingerprint(rows),
                "vectors": checksum(path),
                "revision": REVISION,
                "documents": len(rows),
            },
            indent=2,
        )
    )
    return load_vectors(rows).shape


if __name__ == "__main__":
    print("Index ready", build())
