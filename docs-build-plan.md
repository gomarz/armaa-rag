# ArmaA Code RAG — Build Plan

**Working name:** `armaa-rag` (or `starsector-code-rag` if you want it legible to non-Starsector people at a glance)

**One-line pitch (for the README and your resume):** A retrieval-augmented code assistant over a 100k+ LOC Java game mod and the Starsector modding API, with an automated retrieval-evaluation harness that runs in CI.

---

## Why this design

Most portfolio RAG projects are "chat with your PDF" with zero measurement. This project is differentiated on three axes:

1. **Code RAG, not document RAG.** Chunking Java by syntax (methods/classes with context) instead of naive fixed-size text windows, and retrieving across two corpora (your mod + the vanilla API).
2. **You are the domain expert.** You can author a golden question set where you *know* the correct file/symbol, which makes honest evaluation possible. Most people can't do this for their RAG corpus.
3. **Eval-in-CI.** Retrieval metrics (recall@k, MRR) computed on every commit, with a failing threshold. This is the part that merges your test-automation background with the AI story.

---

## Architecture

```
Java sources (ArmaA + starfarer.api decompiled)
        │
        ▼
  Ingest & chunk  ──  method/class-level chunks, class + package context prepended
        │
        ▼
  Embed  ──  local sentence-transformers by default; provider abstraction for API embeddings
        │
        ▼
  Vector store  ──  FAISS index + SQLite metadata (file, symbol, line span, corpus tag)
        │
        ▼
  Retrieve  ──  top-k cosine, optional keyword/BM25 hybrid, optional rerank
        │
        ▼
  Answer  ──  Claude API; prompt includes retrieved chunks with file:line citations
```

Deliberately boring infrastructure: no Pinecone, no LangChain. Hand-rolled pipeline shows you understand each stage, and the README can say why.

## Repo layout

```
armaa-rag/
├── README.md                  # written as a design doc, not a usage manual
├── pyproject.toml
├── src/armaa_rag/
│   ├── config.py              # corpus paths, model names, k, thresholds
│   ├── chunking.py            # Java-aware chunker (javalang or tree-sitter)
│   ├── ingest.py              # walk sources → chunks → embeddings → store
│   ├── embed.py               # embedding provider interface (local default)
│   ├── store.py               # FAISS + SQLite metadata
│   ├── retrieve.py            # top-k, hybrid option, dedupe by symbol
│   ├── answer.py              # prompt assembly + LLM call, citation formatting
│   └── cli.py                 # `armaa-rag index`, `armaa-rag ask "..."`
├── evals/
│   ├── golden_questions.jsonl # question + expected files/symbols
│   ├── run_eval.py            # recall@k, MRR, report table; optional LLM judge
│   └── fixtures/              # small committed Java sample so CI needs no game files
├── tests/                     # unit tests for chunker, store, retrieval
└── .github/workflows/eval.yml # runs unit tests + retrieval eval, fails under threshold
```

## Key design decisions (put these in the README)

**Chunking.** One chunk per method, with the class declaration, package, and relevant field declarations prepended as context. Classes under ~60 lines become a single chunk. `javalang` (pure Python) is the easy path; `tree-sitter-java` is the robust path if javalang chokes on decompiled output — decompiled vanilla API code is exactly where parsers get cranky, and handling that gracefully is a good README paragraph.

**Two corpora, tagged.** Every chunk carries a `corpus` field (`armaa` | `vanilla_api`). Lets you filter ("only vanilla API") and lets evals measure whether cross-corpus questions retrieve from the right side. Questions like "how does ArmaA's Aegis Field hook the damage listener API" *require* chunks from both — great eval cases.

**Embeddings.** Default to a local sentence-transformers model so the whole pipeline runs free and offline (also what CI uses). Keep `embed.py` as a small interface so a code-specialized API embedding model can be swapped in with one config line — mention the swap point in the README even if you never use it.

**Store.** FAISS for vectors, SQLite for chunk metadata (path, symbol, line span, corpus, content hash). Content hash enables incremental re-indexing: only re-embed changed methods when the mod updates. That's a genuinely nice feature given ArmaA is under active development.

**Answering.** Retrieved chunks go into the prompt with explicit `file.java:L120-L164` markers; the model is instructed to cite them. Keep this stage thin — the retrieval + eval story is the star, not prompt engineering.

## Eval harness (the differentiator — don't cut corners here)

**Golden set.** 40–60 questions in JSONL, authored by you, each with the file(s)/symbol(s) that a correct retrieval must surface:

```json
{"q": "How does the Bellator's Aegis Field apply damage reduction engine-wide?",
 "expected_files": ["armaa_bellatorAegis.java"],
 "expected_symbols": ["armaa_bellatorAegis"],
 "corpus_hint": "armaa"}
```

Mine your own history for these: every bug you've fixed and system you've built is a question. Include easy (single obvious file), medium (concept spread across 2–3 files), and hard (cross-corpus, or terminology mismatch between question and code).

**Metrics.**
- `recall@k` for k in {1, 3, 5, 10} — did any expected file appear in top-k
- `MRR` — where did the first correct hit rank
- Per-difficulty and per-corpus breakdowns

**LLM-as-judge (optional stage).** Grade generated answers 1–5 on faithfulness-to-retrieved-chunks. Runs locally on demand with an API key; keep it *out* of the CI gate so CI stays deterministic and free.

**CI gate.** GitHub Actions: unit tests → build index over `evals/fixtures/` (a small committed Java sample, since the real corpora aren't in the repo) → run retrieval eval → fail if `recall@5 < 0.8` on the fixture question set. Cache the embedding model download between runs.

**Report artifact.** `run_eval.py` writes a markdown table; paste the latest numbers into the README. A README with real measured numbers ("recall@5: 0.87 over 52 questions") is worth more than any feature.

## Build order (each phase leaves the repo in a demoable state)

**Phase 1 — Walking skeleton (first weekend).** Chunker + local embeddings + FAISS store + bare `ask` command that just prints top-5 chunks (no LLM yet). Index ArmaA only. *You can already sanity-check retrieval quality by eyeball.*

**Phase 2 — Eval harness (second weekend, before any LLM work).** Write ~25 golden questions, build `run_eval.py`, get baseline numbers, wire up the CI workflow with fixtures. Doing evals *before* the answering stage is the correct order and a great line for the README.

**Phase 3 — Answering + second corpus.** Add the Claude call with citations; ingest the decompiled vanilla API with corpus tags; expand goldens to 40+, including cross-corpus questions.

**Phase 4 — Iterate with measurements.** Try one or two improvements (hybrid BM25+vector, context-window expansion, better chunk context) and keep whichever the numbers justify. Document a change you *rejected* because evals showed no gain — that's senior-engineer signal.

Stop after phase 4. Resist adding a web UI unless bored; a clean CLI demo GIF in the README is plenty.

## Resume bullets this project supports

- Built a retrieval-augmented code assistant over 100k+ LOC of Java (game mod + decompiled engine API) using syntax-aware chunking, local embeddings, and FAISS
- Designed a retrieval evaluation harness (recall@k, MRR) over a 50-question golden set, gated in GitHub Actions CI with failure thresholds
- Implemented incremental re-indexing via content hashing, cutting re-index time on active development branches

## Licensing note

Don't commit decompiled Starsector code. The repo ships with an ingest script that points at a locally-installed copy (`starsector-core/starfarer.api.zip` or your decompiled dir) plus the small original-code fixture set for CI. Your own ArmaA code is yours to include or reference as a submodule.
