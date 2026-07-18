"""CLI: the whole Phase 1 pipeline.

    armaa-rag index --corpus armaa --path /path/to/SS-armaa/src
    armaa-rag index --corpus vanilla_api --path /path/to/decompiled-api
    armaa-rag ask "how does the Aegis Field apply damage reduction?"
    armaa-rag stats

`index` is additive across corpora: it re-chunks every corpus you've indexed
before plus the new one, then rebuilds. (Incremental re-indexing via the
stored sha256 hashes is the Phase 4 upgrade.)
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from .chunking import chunk_directory
from .config import DEFAULT as CFG
from .embed import Embedder
from .store import VectorStore


def _corpora_file() -> Path:
    return CFG.index_dir / "corpora.json"


def _load_corpora() -> dict[str, str]:
    f = _corpora_file()
    return json.loads(f.read_text()) if f.exists() else {}


def cmd_index(args: argparse.Namespace) -> None:
    corpora = _load_corpora()
    corpora[args.corpus] = str(Path(args.path).resolve())

    all_chunks = []
    for name, root in corpora.items():
        t0 = time.time()
        chunks = chunk_directory(
            Path(root), name,
            small_class_max_lines=CFG.small_class_max_lines,
            fallback_window=CFG.fallback_chunk_lines,
            max_chunk_chars=CFG.max_chunk_chars)
        print(f"[chunk] {name}: {len(chunks)} chunks from {root} "
              f"({time.time() - t0:.1f}s)")
        all_chunks.extend(chunks)

    if not all_chunks:
        sys.exit("No .java files found — check the path.")

    print(f"[embed] {len(all_chunks)} chunks with {CFG.embed_model} …")
    embedder = Embedder(CFG.embed_model)
    vectors = embedder.embed_texts([c.text for c in all_chunks])

    store = VectorStore(CFG.index_path(), CFG.db_path())
    store.build(all_chunks, vectors, CFG.embed_model)

    CFG.index_dir.mkdir(parents=True, exist_ok=True)
    _corpora_file().write_text(json.dumps(corpora, indent=2))
    print(f"[done] index written to {CFG.index_dir}/")


def cmd_ask(args: argparse.Namespace) -> None:
    store = VectorStore(CFG.index_path(), CFG.db_path()).load()
    embedder = Embedder(store.embed_model())
    hits = store.search(embedder.embed_query(args.question),
                        k=args.k, corpus=args.corpus)

    print(f'\nTop {len(hits)} chunks for: "{args.question}"\n' + "=" * 72)
    for i, h in enumerate(hits, 1):
        print(f"\n[{i}] {h.score:.3f}  {h.corpus} :: {h.path} :: {h.symbol} "
              f"(L{h.start_line}-L{h.end_line})")
        preview = h.text if args.full else "\n".join(h.text.splitlines()[:12])
        print("-" * 72 + f"\n{preview}")
        if not args.full and h.text.count("\n") > 12:
            print(f"    … ({h.text.count(chr(10)) - 12} more lines, --full to see)")


def cmd_stats(_: argparse.Namespace) -> None:
    store = VectorStore(CFG.index_path(), CFG.db_path()).load()
    print(f"chunks: {store.count()}   embed model: {store.embed_model()}")
    for name, root in _load_corpora().items():
        print(f"corpus '{name}': {root}")


def main() -> None:
    p = argparse.ArgumentParser(prog="armaa-rag",
                                description="Code RAG over ArmaA + Starsector API")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_index = sub.add_parser("index", help="chunk + embed a source tree")
    p_index.add_argument("--corpus", required=True,
                         help="corpus tag, e.g. armaa or vanilla_api")
    p_index.add_argument("--path", required=True, help="root of .java sources")
    p_index.set_defaults(func=cmd_index)

    p_ask = sub.add_parser("ask", help="retrieve top-k chunks for a question")
    p_ask.add_argument("question")
    p_ask.add_argument("-k", type=int, default=CFG.default_k)
    p_ask.add_argument("--corpus", default=None, help="restrict to one corpus")
    p_ask.add_argument("--full", action="store_true", help="print full chunks")
    p_ask.set_defaults(func=cmd_ask)

    p_stats = sub.add_parser("stats", help="index summary")
    p_stats.set_defaults(func=cmd_stats)

    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
