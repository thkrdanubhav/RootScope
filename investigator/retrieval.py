"""Exact cosine search, BM25, rank fusion and diversity-aware reranking."""

import math
import re
import unicodedata
from collections import Counter, defaultdict

import numpy as np

from .index import Encoder, documents, load_vectors

STOP = {
    "a",
    "o",
    "os",
    "as",
    "do",
    "da",
    "de",
    "das",
    "dos",
    "na",
    "nos",
    "no",
    "nas",
    "e",
    "em",
    "que",
    "para",
    "com",
    "por",
    "um",
    "uma",
    "the",
    "and",
    "is",
    "to",
    "of",
    "in",
    "for",
    "did",
    "how",
    "what",
    "why",
    "were",
    "was",
    "on",
    "are",
    "this",
    "these",
    "customers",
    "reviews",
}
EXPAND = [
    (
        "late delay delayed shipping entrega atraso demora prazo",
        "atraso atrasado atrasada demorou prazo entrega",
    ),
    (
        "broken damaged defective defect avaria defeito quebrado",
        "quebrado quebrada defeito danificado avariado estragado",
    ),
    (
        "missing incomplete item faltou incompleto",
        "faltando faltou incompleto incompleta",
    ),
    ("refund money return reembolso devolucao", "reembolso devolucao dinheiro estorno"),
    ("wrong incorrect different errado diferente", "errado errada diferente trocado"),
    ("packaging package box embalagem", "embalagem caixa embalada embalado"),
    (
        "cancelled canceled cancellation cancelamento",
        "cancelamento cancelado cancelada",
    ),
    ("support service atendimento", "atendimento contato resposta"),
    ("fast early ahead rapido antes", "rapido rapida antes antecipado"),
    ("quality qualidade", "qualidade pessima ruim"),
    ("payment charge charged pagamento", "pagamento cobrado cobranca cartao"),
    ("expensive freight cost frete", "frete caro preco"),
    ("arrived received delivered chegou recebi", "chegou recebi entregue"),
]


def plain(text):
    return "".join(
        c
        for c in unicodedata.normalize("NFKD", text.lower())
        if not unicodedata.combining(c)
    )


def words(text):
    return [
        w for w in re.findall(r"[a-z0-9]+", plain(text)) if w not in STOP and len(w) > 1
    ]


def redact(text):
    text = re.sub(
        r"[\w.+-]+@[\w.-]+|https?://\S+|(?:\+?\d[\s.()/-]*){7,}",
        "[redacted] ",
        text,
        flags=re.IGNORECASE,
    )
    return "".join(ch for ch in text if ch.isprintable()).strip()


def top(scores, possible, k):
    if len(possible) == 0:
        return possible
    selected = possible[
        np.argpartition(-scores[possible], min(k, len(possible)) - 1)[:k]
    ]
    return selected[np.lexsort((selected, -scores[selected]))]


class Search:
    def __init__(self):
        rows = documents()
        self.vectors = load_vectors(rows)
        self.encoder = Encoder()
        self.ids = {doc: i for i, (doc, _) in enumerate(rows)}
        self.rows = rows
        posts = defaultdict(list)
        lengths = []
        for i, (_, text) in enumerate(rows):
            terms = words(text)
            lengths.append(len(terms))
            for term, n in Counter(terms).items():
                posts[term].append((i, n))
        norm = 1.2 * (0.25 + 0.75 * np.array(lengths) / np.mean(lengths))
        self.bm25 = {}
        for term, items in posts.items():
            idx, tf = np.array(items).T
            idf = math.log(1 + (len(rows) - len(idx) + 0.5) / (len(idx) + 0.5))
            self.bm25[term] = (idx, idf * tf * 2.2 / (tf + norm[idx]))

    def lexical(self, q, expand=True):
        original = set(words(q))
        terms = set(original)
        if expand:
            for group, extra in EXPAND:
                if original.intersection(group.split()):
                    terms.update(extra.split())
        scores = np.zeros(len(self.rows), np.float32)
        for term in sorted(terms):
            if term in self.bm25:
                idx, weight = self.bm25[term]
                scores[idx] += weight * (1 if term in original else 0.55)
        return scores

    def rank(self, q, allowed=None, k=8, method="hybrid"):
        """Only rank candidates in the requested cohort. Suppress duplicate text."""
        possible = (
            np.arange(len(self.rows))
            if allowed is None
            else np.array([self.ids[d] for d in allowed], dtype=int)
        )
        if not len(possible) or not words(q):
            return []
        lexical = self.lexical(q, method == "hybrid")
        semantic = self.vectors @ self.encoder.encode([q])[0]
        dense = top(semantic, possible, 120)
        sparse = top(lexical, possible[lexical[possible] > 0], 120)
        if method == "bm25":
            ranked = sparse
        elif method == "dense":
            ranked = dense
        else:
            # Reciprocal rank fusion is independent of each retriever's score scale.
            fusion = np.zeros(len(self.rows))
            for candidates in (dense, sparse):
                fusion[candidates] += 1 / (45 + np.arange(len(candidates)))
            pool = np.union1d(dense, sparse)
            rel = (
                0.48 * semantic
                + 0.34 * fusion * 22.5
                + 0.18 * lexical / max(1, lexical[pool].max())
            )
            ranked = top(rel, pool, 100)
        result = []
        seen = set()
        remaining = list(ranked)
        while remaining and len(result) < k:
            if method == "hybrid" and result:
                # Favor distinct accounts over near copies of the first review.
                first = remaining[:32]
                sims = self.vectors[first] @ self.vectors[result].T
                pick = int(np.argmax(rel[first] - 0.12 * sims.max(axis=1)))
            else:
                pick = 0
            idx = remaining.pop(pick)
            _doc, text = self.rows[idx]
            key = plain(text)
            if key in seen or (
                method == "hybrid"
                and semantic[idx] < 0.23
                and (lexical[idx] < 2 or semantic[idx] < 0.10)
            ):
                continue
            seen.add(key)
            result.append(idx)
        return [
            {
                "id": self.rows[i][0],
                "text": redact(self.rows[i][1]),
                "similarity": round(float(semantic[i]), 3),
                "bm25": round(float(lexical[i]), 2),
            }
            for i in result
        ]
