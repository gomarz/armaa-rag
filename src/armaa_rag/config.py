"""Central config. Everything tunable lives here so experiments = one-line changes."""
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Config:
    # Where the FAISS index + SQLite metadata are written.
    index_dir: Path = Path("index")

    # Local embedding model (downloads once from HuggingFace, then cached).
    # Swap point for experiments: try "BAAI/bge-small-en-v1.5" and compare eval numbers.
    embed_model: str = "sentence-transformers/all-MiniLM-L6-v2"

    # Chunking knobs.
    small_class_max_lines: int = 60   # classes at/below this become ONE chunk
    fallback_chunk_lines: int = 120   # used only when javalang can't parse a file
    max_chunk_chars: int = 6000       # hard cap; oversized methods get split

    # Retrieval.
    default_k: int = 5

    def index_path(self) -> Path:
        return self.index_dir / "chunks.faiss"

    def db_path(self) -> Path:
        return self.index_dir / "chunks.sqlite"


DEFAULT = Config()
