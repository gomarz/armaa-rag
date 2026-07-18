"""Vector store: FAISS for vectors, SQLite for chunk metadata.

The FAISS row id and the SQLite `rowid` are kept in lockstep: chunk i's vector
is FAISS row i and SQLite rowid i+1. Simple, and plenty fast at this scale
(a 100k-LOC corpus is only a few thousand chunks).
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path

import faiss
import numpy as np

from .chunking import Chunk

_SCHEMA = """
CREATE TABLE IF NOT EXISTS chunks (
    corpus     TEXT NOT NULL,
    path       TEXT NOT NULL,
    symbol     TEXT NOT NULL,
    start_line INTEGER NOT NULL,
    end_line   INTEGER NOT NULL,
    sha256     TEXT NOT NULL,
    text       TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
"""


@dataclass
class Hit:
    score: float
    corpus: str
    path: str
    symbol: str
    start_line: int
    end_line: int
    text: str


class VectorStore:
    def __init__(self, index_path: Path, db_path: Path):
        self.index_path = Path(index_path)
        self.db_path = Path(db_path)
        self.index: faiss.Index | None = None
        self.db: sqlite3.Connection | None = None

    # ------------------------------------------------------------- building

    def build(self, chunks: list[Chunk], vectors: np.ndarray,
              embed_model: str) -> None:
        assert len(chunks) == vectors.shape[0], "chunks/vectors length mismatch"
        self.index_path.parent.mkdir(parents=True, exist_ok=True)

        index = faiss.IndexFlatIP(vectors.shape[1])  # cosine (vectors normalized)
        index.add(vectors)
        faiss.write_index(index, str(self.index_path))

        if self.db_path.exists():
            self.db_path.unlink()
        db = sqlite3.connect(self.db_path)
        db.executescript(_SCHEMA)
        db.executemany(
            "INSERT INTO chunks VALUES (?,?,?,?,?,?,?)",
            [(c.corpus, c.path, c.symbol, c.start_line, c.end_line,
              c.sha256, c.text) for c in chunks],
        )
        db.execute("INSERT INTO meta VALUES ('embed_model', ?)", (embed_model,))
        db.commit()
        db.close()

    # -------------------------------------------------------------- reading

    def load(self) -> "VectorStore":
        if not self.index_path.exists():
            raise FileNotFoundError(
                f"No index at {self.index_path}. Run `armaa-rag index` first.")
        self.index = faiss.read_index(str(self.index_path))
        self.db = sqlite3.connect(self.db_path)
        return self

    def embed_model(self) -> str:
        row = self.db.execute(
            "SELECT value FROM meta WHERE key='embed_model'").fetchone()
        return row[0] if row else "unknown"

    def count(self) -> int:
        return self.db.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]

    def search(self, query_vec: np.ndarray, k: int = 5,
               corpus: str | None = None) -> list[Hit]:
        # Over-fetch when filtering by corpus, then trim post-filter.
        fetch_k = k * 5 if corpus else k
        scores, ids = self.index.search(
            query_vec.reshape(1, -1), min(fetch_k, self.index.ntotal))
        hits: list[Hit] = []
        for score, idx in zip(scores[0], ids[0]):
            if idx < 0:
                continue
            row = self.db.execute(
                "SELECT corpus, path, symbol, start_line, end_line, text "
                "FROM chunks WHERE rowid = ?", (int(idx) + 1,)).fetchone()
            if row is None:
                continue
            if corpus and row[0] != corpus:
                continue
            hits.append(Hit(float(score), *row))
            if len(hits) >= k:
                break
        return hits
