"""Embedding search over the context index: BAAI/bge-small-en-v1.5 through fastembed, on the CPU.

Added in step 6 (eval/routing/plan.md, amended 23 Dec) because word matching missed core definitions. The model
(quantized ONNX, about 64 MB) downloads once into build/models; after that everything runs offline.

An item's text is its label and summary, the same fields BM25 reads apart from the id. A query gets bge's retrieval
instruction in front. Vectors are unit length, so the score is the cosine. Scores round to 6 places and ties break
by id, so a search is deterministic.

Embedding runs at about 6 items a second on the CPU this was built on. Vectors are kept by a hash of their text in
one cache file, so the sizes and layers, which share almost all their items, embed each text once. The cache saves
as it goes, so an interrupted build picks up where it stopped.

    uv run python -m cw.analyst.embed            # build the vectors for every layer and size
    uv run python -m cw.analyst.embed medium "why did weekly actives fall"
"""

from __future__ import annotations

import hashlib
import os
import sys
import threading
from pathlib import Path

import numpy as np

from cw.analyst import index

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "build" / "search"
MODELS = ROOT / "build" / "models"
MODEL = "BAAI/bge-small-en-v1.5"
QUERY = "Represent this sentence for searching relevant passages: "
SIZES = ("small", "medium", "large")
_lock = threading.RLock()  # one build at a time, so the cache file has one writer in this process
_model_lock = threading.Lock()
_model = None
_memo: dict[str, Vectors] = {}
_hashes: dict[tuple, str] = {}
CACHE = OUT / f"vectors.{MODEL.replace('/', '_')}.npz"
SAVE_EVERY = 640


def model():
    global _model
    with _model_lock:
        if _model is None:
            if any(MODELS.glob("models--*")):
                os.environ.setdefault("HF_HUB_OFFLINE", "1")  # downloaded already: never call out from a run
            from fastembed import TextEmbedding
            _model = TextEmbedding(MODEL, cache_dir=str(MODELS))
    return _model


def text_of(item: dict) -> str:
    return f'{item["label"]}\n{item["summary"]}'


class Vectors:
    def __init__(self, ids: list[str], vecs: np.ndarray, source_hash: str):
        self.ids, self.vecs, self.source_hash = ids, vecs, source_hash

    def search(self, query: str, k: int = 10, allowed: set[str] | None = None) -> list[tuple[str, float]]:
        q = np.asarray(next(iter(model().embed([QUERY + query]))), dtype=np.float32)
        scores = self.vecs @ q
        ranked = sorted(((round(float(s), 6), i) for i, s in zip(self.ids, scores, strict=True)
                         if allowed is None or i in allowed), key=lambda x: (-x[0], x[1]))
        return [(i, s) for s, i in ranked[:k]]


def path_for(layer: str, size: str) -> Path:
    return OUT / f"{layer}.{size}.emb.npz"


def source_hash(layer: str, size: str) -> str:
    src = index.index_path(layer, size)
    st = src.stat()
    key = (str(src), st.st_mtime_ns, st.st_size, Path(__file__).stat().st_mtime_ns)
    if key not in _hashes:
        _hashes[key] = hashlib.sha256(src.read_bytes() + Path(__file__).read_bytes() + MODEL.encode()).hexdigest()[:16]
    return _hashes[key]


def _key(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:32]


def _save_cache(cache: dict[str, np.ndarray]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = CACHE.with_name(f".{CACHE.stem}.{os.getpid()}.tmp.npz")
    np.savez(tmp, keys=np.array(list(cache)), vecs=np.stack(list(cache.values())).astype(np.float32))
    os.replace(tmp, CACHE)


def vectors_for(texts: list[str]) -> np.ndarray:
    """One unit vector per text, embedding only texts the cache doesn't have yet."""
    cache: dict[str, np.ndarray] = {}
    if CACHE.exists():
        with np.load(CACHE) as z:
            cache = dict(zip(z["keys"].tolist(), z["vecs"], strict=True))
    keys = [_key(t) for t in texts]
    todo = [(k, t) for k, t in dict(zip(keys, texts, strict=True)).items() if k not in cache]
    for start in range(0, len(todo), SAVE_EVERY):
        chunk = todo[start:start + SAVE_EVERY]
        for (k, _), v in zip(chunk, model().embed([t for _, t in chunk], batch_size=64), strict=True):
            cache[k] = np.asarray(v, dtype=np.float32)
        _save_cache(cache)
        print(f"  embedded {min(start + SAVE_EVERY, len(todo)):,} of {len(todo):,} new texts", flush=True)
    return np.stack([cache[k] for k in keys])


def build(layer: str, size: str) -> Path:
    items = index.load(layer, size)
    with _lock:
        vecs = vectors_for([text_of(i) for i in items])
    OUT.mkdir(parents=True, exist_ok=True)
    p = path_for(layer, size)
    tmp = p.with_name(f".{p.stem}.{os.getpid()}.{threading.get_ident()}.tmp.npz")
    np.savez(tmp, ids=np.array([i["id"] for i in items]), vecs=vecs, source_hash=np.array(source_hash(layer, size)))
    os.replace(tmp, p)
    return p


def read(p: Path) -> Vectors:
    with np.load(p) as z:
        return Vectors([str(i) for i in z["ids"]], z["vecs"], str(z["source_hash"]))


def load(layer: str, size: str, path: Path | None = None) -> Vectors:
    """The vectors for a layer and size, rebuilt first if the context index, this code or the model changed."""
    p = path or path_for(layer, size)
    want = None if path is not None else source_hash(layer, size)
    hit = _memo.get(str(p))
    if hit and (want is None or hit.source_hash == want):
        return hit
    if p.exists():
        v = read(p)
        if want is None or v.source_hash == want:
            _memo[str(p)] = v
            return v
    _memo[str(p)] = read(build(layer, size))
    return _memo[str(p)]


if __name__ == "__main__":
    if len(sys.argv) > 2:
        size, query = sys.argv[1], " ".join(sys.argv[2:])
        for i, s in load("modeled", size).search(query, 15):
            print(f"{s:7.4f}  {i}")
    else:
        for size in ("large", "medium", "small"):  # large first: it holds the other sizes' texts
            for layer in ("modeled", "raw"):
                p = build(layer, size)
                print(f"{p.relative_to(ROOT)}: {len(load(layer, size).ids):,} items, {p.stat().st_size / 1e6:.1f} MB",
                      flush=True)
