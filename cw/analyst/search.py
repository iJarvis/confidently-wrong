"""Full-text search over the context index: Okapi BM25, written in Python.

Doc 13 planned DuckDB's full-text extension. This scores the same way without downloading an extension, so it runs
offline, inside the MCP server, and ranks the same on every machine. Ties break by id, so a search is deterministic.

An item's text is its id, its label (counted LABEL_WEIGHT times, since it says what the item is about) and its
summary. Compound names such as fct_payments or analytics_sdk also index their parts.

Three modes (step 6, eval/routing/plan.md): lexical is BM25 alone, embedding is cw/analyst/embed.py alone, and
hybrid merges the two rankings by reciprocal rank fusion (each item scores 1 / (RRF_K + rank) in each list it
appears in, over each list's top DEPTH).

    uv run python -m cw.analyst.search            # build the index for every layer and size
    uv run python -m cw.analyst.search medium "why did weekly actives fall"
"""

from __future__ import annotations

import hashlib
import math
import os
import pickle
import re
import sys
import threading
from collections import Counter
from pathlib import Path

from cw.analyst import index

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "build" / "search"
SIZES = ("small", "medium", "large")
K1, B = 1.2, 0.75
LABEL_WEIGHT = 3
MODES = ("lexical", "embedding", "hybrid")
RRF_K, DEPTH = 60, 1000
_lock = threading.Lock()  # runs start in parallel threads: build a stale index once
_memo: dict[str, Index] = {}
_hashes: dict[tuple, str] = {}
WORD = re.compile(r"[a-z0-9]+(?:[._'][a-z0-9]+)*")
STOP = set("""a about after all also an and any are as at be been before but by can could did do does for from had has
have how i if in into is it its last me my no not of on or our over per s so than that the their them then there these
they this to up us was we were what when where which while who why will with would you your""".split())  # noqa: SIM905


def stem(w: str) -> str:
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us", "is")):
        return w[:-1]
    return w


def tokenize(text: str) -> list[str]:
    out = []
    for w in WORD.findall(text.lower().replace("’", "'")):
        w = w.replace("'", "")
        if w in STOP:
            continue
        out.append(stem(w))
        if "_" in w or "." in w:
            out += [stem(p) for p in re.split(r"[._]", w) if len(p) > 1 and not p.isdigit() and p not in STOP]
    return out


def text_of(item: dict) -> list[str]:
    return tokenize(item["id"].replace(".", " ")) + tokenize(item["label"]) * LABEL_WEIGHT + tokenize(item["summary"])


class Index:
    """Stored as plain data (a dict of lists), so the file loads from any entry point."""

    FIELDS = ("source_hash", "ids", "lengths", "avg", "postings", "idf")

    def __init__(self, data: dict):
        for f in self.FIELDS:
            setattr(self, f, data[f])

    @classmethod
    def from_items(cls, items: list[dict], source_hash: str) -> Index:
        ids = [i["id"] for i in items]
        docs = [Counter(text_of(i)) for i in items]
        lengths = [sum(d.values()) for d in docs]
        postings: dict[str, list[tuple[int, int]]] = {}
        for n, d in enumerate(docs):
            for term, tf in d.items():
                postings.setdefault(term, []).append((n, tf))
        idf = {t: math.log(1 + (len(ids) - len(p) + 0.5) / (len(p) + 0.5)) for t, p in postings.items()}
        return cls({"source_hash": source_hash, "ids": ids, "lengths": lengths, "avg": sum(lengths) / len(lengths),
                    "postings": postings, "idf": idf})

    def data(self) -> dict:
        return {f: getattr(self, f) for f in self.FIELDS}

    def search(self, query: str, k: int = 10, allowed: set[str] | None = None) -> list[tuple[str, float]]:
        scores: dict[int, float] = {}
        for term, qtf in Counter(tokenize(query)).items():
            idf = self.idf.get(term)
            if idf is None:
                continue
            for n, tf in self.postings[term]:
                norm = tf * (K1 + 1) / (tf + K1 * (1 - B + B * self.lengths[n] / self.avg))
                scores[n] = scores.get(n, 0.0) + qtf * idf * norm
        ranked = sorted(((round(s, 6), self.ids[n]) for n, s in scores.items()
                         if allowed is None or self.ids[n] in allowed), key=lambda x: (-x[0], x[1]))
        return [(i, s) for s, i in ranked[:k]]


def fuse(rankings: list[list[str]], k: int) -> list[tuple[str, float]]:
    score: dict[str, float] = {}
    for ranking in rankings:
        for n, i in enumerate(ranking, 1):
            score[i] = score.get(i, 0.0) + 1 / (RRF_K + n)
    ranked = sorted(((round(s, 8), i) for i, s in score.items()), key=lambda x: (-x[0], x[1]))
    return [(i, s) for s, i in ranked[:k]]


def find(query: str, k: int, allowed: set[str] | None, mode: str, lexical: Index, vectors=None) -> list[tuple[str, float]]:
    """The top k items for a query in one of MODES. vectors is an embed.Vectors, needed unless mode is lexical."""
    assert mode in MODES, mode
    if mode == "lexical":
        return lexical.search(query, k, allowed)
    if mode == "embedding":
        return vectors.search(query, k, allowed)
    return fuse([[i for i, _ in lexical.search(query, DEPTH, allowed)],
                 [i for i, _ in vectors.search(query, DEPTH, allowed)]], k)


def path_for(layer: str, size: str) -> Path:
    return OUT / f"{layer}.{size}.pkl"


def source_hash(layer: str, size: str) -> str:
    src = index.index_path(layer, size)
    st = src.stat()
    key = (str(src), st.st_mtime_ns, st.st_size, Path(__file__).stat().st_mtime_ns)
    if key not in _hashes:
        _hashes[key] = hashlib.sha256(src.read_bytes() + Path(__file__).read_bytes()).hexdigest()[:16]
    return _hashes[key]


def build(layer: str, size: str) -> Path:
    ix = Index.from_items(index.load(layer, size), source_hash(layer, size))
    OUT.mkdir(parents=True, exist_ok=True)
    p = path_for(layer, size)
    tmp = p.with_name(f".{p.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_bytes(pickle.dumps(ix.data(), protocol=pickle.HIGHEST_PROTOCOL))
    os.replace(tmp, p)
    return p


def load(layer: str, size: str, path: Path | None = None) -> Index:
    """The index for a layer and size, rebuilt first if the context index or this code changed."""
    p = path or path_for(layer, size)
    want = None if path is not None else source_hash(layer, size)
    hit = _memo.get(str(p))
    if hit and (want is None or hit.source_hash == want):
        return hit
    if p.exists():
        data = pickle.loads(p.read_bytes())
        if isinstance(data, dict) and (want is None or data["source_hash"] == want):
            _memo[str(p)] = Index(data)
            return _memo[str(p)]
    with _lock:
        _memo[str(p)] = Index(pickle.loads(build(layer, size).read_bytes()))
        return _memo[str(p)]


if __name__ == "__main__":
    if len(sys.argv) > 2:
        size, query = sys.argv[1], " ".join(sys.argv[2:])
        for i, s in load("modeled", size).search(query, 15):
            print(f"{s:7.2f}  {i}")
    else:
        for size in SIZES:
            for layer in ("raw", "modeled"):
                p = build(layer, size)
                print(f"{p.relative_to(ROOT)}: {len(load(layer, size).ids):,} items, {p.stat().st_size / 1e6:.1f} MB")
