"""Java-aware chunking.

Strategy (see build plan):
  * One chunk per method/constructor, with package + class declaration + field
    declarations prepended as context, so every chunk is self-explanatory.
  * Small classes (<= config.small_class_max_lines) become a single chunk.
  * Files javalang can't parse (decompiler artifacts, etc.) fall back to
    fixed-size line windows so nothing is silently dropped.

javalang gives us START positions but not end positions, so we find the end of
each method by balancing braces from its first '{'. Decompiled code is
machine-generated and brace-clean, so this is reliable in practice.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

import javalang


@dataclass
class Chunk:
    corpus: str        # e.g. "armaa" or "vanilla_api"
    path: str          # file path relative to the corpus root
    symbol: str        # e.g. "armaa_bellatorAegis.applyEffectsAfterShipCreation"
    start_line: int    # 1-indexed, inclusive
    end_line: int      # 1-indexed, inclusive
    text: str          # what actually gets embedded

    @property
    def sha256(self) -> str:
        """Content hash — enables incremental re-indexing later (Phase 4)."""
        return hashlib.sha256(self.text.encode("utf-8")).hexdigest()

    @property
    def chunk_id(self) -> str:
        return f"{self.corpus}:{self.path}:{self.start_line}-{self.end_line}"


# ---------------------------------------------------------------- brace utils

def _find_block_end(lines: list[str], start_idx: int) -> int:
    """Given the 0-indexed line where a method signature starts, return the
    0-indexed line where its body's closing brace sits.

    Walks forward counting braces. If we hit ';' before any '{' (abstract or
    interface method), that line is the end.
    """
    depth = 0
    seen_open = False
    for i in range(start_idx, len(lines)):
        for ch in lines[i]:
            if ch == "{":
                depth += 1
                seen_open = True
            elif ch == "}":
                depth -= 1
                if seen_open and depth == 0:
                    return i
            elif ch == ";" and not seen_open:
                return i
    return len(lines) - 1  # unbalanced file; take what we can


# ------------------------------------------------------------- chunk builders

def _class_header(lines: list[str], cls, field_nodes) -> str:
    """Package + class declaration line + field declarations, as context."""
    parts: list[str] = []
    for ln in lines[:40]:  # package decl is always near the top
        if ln.strip().startswith("package "):
            parts.append(ln.rstrip())
            break
    decl_idx = cls.position.line - 1
    parts.append(lines[decl_idx].rstrip())
    for f in field_nodes:
        idx = f.position.line - 1
        # fields are almost always single-line; scan a few lines to the ';'
        for j in range(idx, min(idx + 3, len(lines))):
            parts.append(lines[j].rstrip())
            if ";" in lines[j]:
                break
    return "\n".join(parts)


def _split_oversized(chunk: Chunk, max_chars: int) -> list[Chunk]:
    """Rarely needed: a single method bigger than max_chars gets sliced."""
    if len(chunk.text) <= max_chars:
        return [chunk]
    out, text = [], chunk.text
    part = 1
    while text:
        piece, text = text[:max_chars], text[max_chars:]
        out.append(Chunk(chunk.corpus, chunk.path, f"{chunk.symbol}#part{part}",
                         chunk.start_line, chunk.end_line, piece))
        part += 1
    return out


def _fallback_chunks(source: str, corpus: str, rel_path: str,
                     window: int) -> list[Chunk]:
    """Line-window chunking for files that fail to parse. Nothing gets lost."""
    lines = source.splitlines()
    out = []
    for start in range(0, len(lines), window):
        seg = lines[start:start + window]
        if not any(s.strip() for s in seg):
            continue
        out.append(Chunk(corpus, rel_path, f"{Path(rel_path).stem}#L{start + 1}",
                         start + 1, start + len(seg), "\n".join(seg)))
    return out


# --------------------------------------------------------------- entry point

def chunk_java_source(source: str, corpus: str, rel_path: str,
                      small_class_max_lines: int = 60,
                      fallback_window: int = 120,
                      max_chunk_chars: int = 6000) -> list[Chunk]:
    """Chunk one Java file. Never raises; falls back to line windows."""
    lines = source.splitlines()
    try:
        tree = javalang.parse.parse(source)
    except Exception:
        return _fallback_chunks(source, corpus, rel_path, fallback_window)

    chunks: list[Chunk] = []
    type_decls = [t for t in tree.types if t.position is not None]

    for cls in type_decls:
        cls_start = cls.position.line - 1
        cls_end = _find_block_end(lines, cls_start)
        cls_lines = cls_end - cls_start + 1

        # Small class => one chunk, whole thing.
        if cls_lines <= small_class_max_lines:
            text = "\n".join(lines[cls_start:cls_end + 1])
            chunks.extend(_split_oversized(
                Chunk(corpus, rel_path, cls.name, cls_start + 1, cls_end + 1, text),
                max_chunk_chars))
            continue

        fields = [f for f in getattr(cls, "fields", []) or []
                  if f.position is not None]
        header = _class_header(lines, cls, fields)

        members = [m for m in (list(getattr(cls, "constructors", []) or []) +
                               list(getattr(cls, "methods", []) or []))
                   if m.position is not None]

        for m in members:
            m_start = m.position.line - 1
            m_end = _find_block_end(lines, m_start)
            body = "\n".join(lines[m_start:m_end + 1])
            text = (f"// {rel_path} : L{m_start + 1}-L{m_end + 1}\n"
                    f"{header}\n\n{body}")
            chunks.extend(_split_oversized(
                Chunk(corpus, rel_path, f"{cls.name}.{m.name}",
                      m_start + 1, m_end + 1, text),
                max_chunk_chars))

        if not members:  # e.g. constants-only class that exceeded the size cap
            chunks.extend(_fallback_chunks(
                "\n".join(lines[cls_start:cls_end + 1]), corpus, rel_path,
                fallback_window))

    if not chunks:  # parsed fine but produced nothing usable
        return _fallback_chunks(source, corpus, rel_path, fallback_window)
    return chunks


def chunk_directory(root: Path, corpus: str, **kwargs) -> list[Chunk]:
    """Walk a source tree and chunk every .java file under it."""
    root = Path(root)
    chunks: list[Chunk] = []
    for path in sorted(root.rglob("*.java")):
        rel = str(path.relative_to(root))
        try:
            source = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        chunks.extend(chunk_java_source(source, corpus, rel, **kwargs))
    return chunks
