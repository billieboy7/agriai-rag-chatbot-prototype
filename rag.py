"""The whole retrieval part: read files -> split into chunks -> embed -> search.

Put .md, .txt or .pdf files anywhere inside knowledge_base/. No tags or special format needed.
The index checks the folder on every question and re-reads only files that were added or changed,
so you can drop a file in while the server is running.
"""
import hashlib
import pickle
import re
import threading
from pathlib import Path

import numpy as np
from fastembed import TextEmbedding
from pypdf import PdfReader

KB_DIR = Path(__file__).parent / "knowledge_base"
CACHE_FILE = Path(__file__).parent / ".cache" / "embeddings.pkl"
MODEL_NAME = "BAAI/bge-small-en-v1.5"   # free, runs on your CPU, ~70 MB download the first time
FILE_TYPES = {".md", ".txt", ".pdf"}
CHUNK_CHARS = 1200                      # roughly 200 words per chunk
TOP_K = 6                               # how many chunks go to Claude

_model = None
_chunks: list[dict] = []                # [{"source": "crops/maize_soil.md", "text": "..."}]
_vectors = np.zeros((0, 384), dtype=np.float32)
_signature = None                       # snapshot of the folder, to notice changes
_lock = threading.Lock()


def embed(texts: list[str]) -> np.ndarray:
    global _model
    if _model is None:
        _model = TextEmbedding(MODEL_NAME, cache_dir=str(CACHE_FILE.parent / "models"))  # keep the download
    vecs = np.array(list(_model.embed(texts)), dtype=np.float32)
    return vecs / np.linalg.norm(vecs, axis=1, keepdims=True)   # unit length, so dot product = cosine similarity


def read_file(path: Path) -> list[tuple[str, str]]:
    """Return (source label, text) pairs. PDFs give one pair per page so sources can say the page."""
    rel = path.relative_to(KB_DIR).as_posix()
    if path.suffix.lower() == ".pdf":
        return [(f"{rel} p.{i}", page.extract_text() or "") for i, page in enumerate(PdfReader(path).pages, 1)]
    return [(rel, path.read_text(encoding="utf-8", errors="ignore"))]


def split(text: str) -> list[str]:
    """Pack paragraphs into chunks of up to CHUNK_CHARS. A markdown heading starts a new chunk,
    so each section of a guide stays together and on one topic."""
    chunks, cur = [], ""
    for para in re.split(r"\n\s*\n", text):
        para = para.strip()
        if not para:
            continue
        cur_has_body = any(not line.startswith("#") for line in cur.splitlines())
        if cur and ((para.startswith("#") and cur_has_body) or len(cur) + len(para) > CHUNK_CHARS):
            chunks.append(cur)
            cur = ""
        while len(para) > CHUNK_CHARS:          # one huge paragraph (common in PDFs): cut it into pieces
            chunks.append(para[:CHUNK_CHARS])
            para = para[CHUNK_CHARS:]
        cur = f"{cur}\n\n{para}".strip()
    if cur:
        chunks.append(cur)
    return chunks


def kb_files() -> list[Path]:
    return sorted(p for p in KB_DIR.rglob("*") if p.is_file() and p.suffix.lower() in FILE_TYPES)


def refresh() -> None:
    """Rebuild the in-memory index if any file was added, changed or deleted.
    Embeddings are cached per file in .cache/, so unchanged files are never embedded twice."""
    global _chunks, _vectors, _signature
    with _lock:
        files = kb_files()
        signature = [(p.as_posix(), p.stat().st_mtime, p.stat().st_size) for p in files]
        if signature == _signature:
            return
        old = {}
        if CACHE_FILE.exists():
            saved = pickle.loads(CACHE_FILE.read_bytes())
            if saved.get("model") == MODEL_NAME:
                old = saved["files"]
        cache, chunks, vectors = {}, [], []
        for path in files:
            key = f"{path.as_posix()}:{hashlib.sha256(path.read_bytes()).hexdigest()}"
            if key not in old:
                try:
                    file_chunks = [{"source": label, "text": c} for label, text in read_file(path) for c in split(text)]
                except Exception as e:  # a broken PDF should not stop the whole app
                    print(f"[rag] skipped {path.name}: {e}")
                    continue
                if not file_chunks:
                    print(f"[rag] skipped {path.name}: no text found (a scanned PDF has no text layer)")
                    continue
                old[key] = (file_chunks, embed([c["text"] for c in file_chunks]))
                print(f"[rag] indexed {path.relative_to(KB_DIR)} ({len(file_chunks)} chunks)")
            cache[key] = old[key]
            chunks += old[key][0]
            vectors.append(old[key][1])
        CACHE_FILE.parent.mkdir(exist_ok=True)
        CACHE_FILE.write_bytes(pickle.dumps({"model": MODEL_NAME, "files": cache}))
        _chunks = chunks
        _vectors = np.vstack(vectors) if vectors else np.zeros((0, 384), dtype=np.float32)
        _signature = signature
        print(f"[rag] ready: {len(files)} files, {len(chunks)} chunks")


def search(query: str, k: int = TOP_K) -> list[dict]:
    """Return the k chunks most similar in meaning to the query."""
    refresh()
    if not _chunks:
        return []
    scores = _vectors @ embed([query])[0]
    best = np.argsort(-scores)[:k]
    return [{**_chunks[i], "score": round(float(scores[i]), 3)} for i in best]


def stats() -> dict:
    refresh()
    return {"files": sorted({c["source"].split(" p.")[0] for c in _chunks}), "chunks": len(_chunks)}
