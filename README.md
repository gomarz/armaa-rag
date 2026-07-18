# armaa-rag

A retrieval-augmented code assistant over [Arma Armatura](https://github.com/gomarz/SS-armaa)
(a 100k+ LOC Starsector mod) and the vanilla Starsector modding API — built with
an eval-first workflow: retrieval quality is measured (recall@k, MRR) on a golden
question set and gated in CI.

**Status: Phase 1** — syntax-aware chunking, local embeddings, FAISS retrieval,
CLI. No LLM answering yet, by design: measure retrieval before generating anything.

## Quickstart

```bash
pip install -e .

# Index your mod source (first run downloads the ~90MB embedding model)
armaa-rag index --corpus armaa --path /path/to/SS-armaa/src

# Ask a question — prints the top-k most relevant code chunks with file:line refs
armaa-rag ask "how does the Aegis Field apply damage reduction engine-wide?"

armaa-rag stats
```

Add the vanilla API as a second corpus (point at your locally decompiled copy —
decompiled code is never committed to this repo):

```bash
armaa-rag index --corpus vanilla_api --path /path/to/decompiled/starfarer-api
armaa-rag ask "what listener interface reports damage taken?" --corpus vanilla_api
```

## How it works

```
.java sources ──▶ chunker ──▶ embedder ──▶ FAISS + SQLite ──▶ top-k retrieval
```

**Chunking** (`chunking.py`) — one chunk per method, with the package, class
declaration, and field declarations prepended so every chunk is self-explanatory
in isolation. Classes ≤60 lines become a single chunk. Files the parser can't
handle (decompiler artifacts) fall back to fixed line windows so nothing is
silently dropped. javalang provides start positions only, so method ends are
found by brace balancing — reliable on machine-formatted code.

**Embedding** (`embed.py`) — local `all-MiniLM-L6-v2` via sentence-transformers:
free, offline after first download, identical on dev machines and CI so eval
numbers are reproducible. The provider is a small interface; swapping in a
code-specialized embedding model is a one-line config change in `config.py`.

**Store** (`store.py`) — FAISS `IndexFlatIP` over L2-normalized vectors (inner
product ≡ cosine), with chunk metadata (file, symbol, line span, corpus tag,
content hash) in SQLite. The content hash is the hook for incremental
re-indexing (Phase 4).

**Two corpora** — every chunk is tagged `armaa` or `vanilla_api`, enabling
filtered retrieval and per-corpus eval breakdowns.

## Design decisions

- **No RAG framework.** The pipeline is ~400 lines; owning each stage makes the
  eval-driven iteration in Phase 4 possible and the behavior debuggable.
- **Evals before answering.** Phase 2 builds the golden-question harness before
  any LLM is wired in. If retrieval is bad, generation is confidently wrong —
  measure the foundation first.
- **Boring storage.** FAISS + SQLite over a hosted vector DB: zero infra, fully
  reproducible, and flat-index search is instant at a few thousand chunks.

## Roadmap

- [x] **Phase 1** — chunker, embeddings, store, retrieval CLI
- [ ] **Phase 2** — golden question set (40+), `evals/run_eval.py` with
      recall@{1,3,5,10} + MRR, CI gate at recall@5 ≥ 0.8 on fixtures
- [ ] **Phase 3** — Claude-powered answering with file:line citations; vanilla
      API corpus; cross-corpus golden questions
- [ ] **Phase 4** — measured iteration: hybrid BM25+vector, incremental
      re-indexing via content hashes; keep only changes the numbers justify

## Development

```bash
pip install -e . pytest
pytest tests/
```

Tests cover the chunker (method-level chunking, small-class path, parse-failure
fallback) and the store round-trip, using committed original-code fixtures in
`evals/fixtures/` — no game files or embedding model required.
