"""Unit tests: chunker behavior + store round-trip (no embedding model needed —
store tests use random normalized vectors so they run anywhere, including CI
before the model cache is warm)."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from armaa_rag.chunking import chunk_directory, chunk_java_source  # noqa: E402
from armaa_rag.store import VectorStore  # noqa: E402

FIXTURES = Path(__file__).resolve().parents[1] / "evals" / "fixtures"


def test_method_level_chunking():
    chunks = chunk_directory(FIXTURES, "test")
    symbols = {c.symbol for c in chunks}
    # Large class => one chunk per method, named Class.method
    assert "ExampleAegisHullmod.applyEffectsAfterShipCreation" in symbols
    assert "ExampleAegisHullmod.modifyDamageTaken" in symbols
    for c in chunks:
        assert c.start_line >= 1 and c.end_line >= c.start_line
        # Every method chunk carries the class header as context.
        if "." in c.symbol:
            assert "class ExampleAegisHullmod" in c.text
            assert "package fixtures;" in c.text


def test_small_class_is_single_chunk():
    src = "package t;\npublic class Tiny {\n  public int f() { return 1; }\n}\n"
    chunks = chunk_java_source(src, "test", "Tiny.java")
    assert len(chunks) == 1
    assert chunks[0].symbol == "Tiny"


def test_unparseable_falls_back():
    src = "this is not java at all {{{"
    chunks = chunk_java_source(src, "test", "Broken.java")
    assert len(chunks) >= 1  # nothing silently dropped


def test_store_roundtrip(tmp_path):
    chunks = chunk_directory(FIXTURES, "test")
    rng = np.random.default_rng(42)
    vecs = rng.normal(size=(len(chunks), 32)).astype(np.float32)
    vecs /= np.linalg.norm(vecs, axis=1, keepdims=True)

    store = VectorStore(tmp_path / "i.faiss", tmp_path / "m.sqlite")
    store.build(chunks, vecs, "fake-model")
    store.load()

    assert store.count() == len(chunks)
    hits = store.search(vecs[0], k=3)
    assert hits[0].symbol == chunks[0].symbol  # nearest to itself
    assert hits[0].score > 0.99
