"""Assemble a size: pick the documents, write them, and compile the per-size context index.

Output, all under build/ (generated, not committed):
- build/corpus/<size>/docs/**.md: the documents, front matter like company/docs
- build/corpus/<size>/manifest.json: every document's kind, tags and claims, and the corpus hash
- build/index.<layer>.<size>.jsonl: the small index plus every corpus document, for each data layer

Every document gets its own random generator, seeded from its kind and number, so adding a kind or changing a count
doesn't reshuffle the others.
"""

from __future__ import annotations

import hashlib
import json
import random
import shutil
from datetime import date, timedelta
from pathlib import Path

from cw.analyst import index as IX
from cw.generator import config as C
from cw.generator.sim import simulate

from . import kinds_metrics as KM
from . import kinds_text as KT
from . import world as W
from .doc import Doc
from .facts import Facts, weeks

ROOT = Path(__file__).resolve().parents[2]
SEED = C.SEED + 13
# Characters a token, measured on samples of each built size through Claude Code with Haiku 5.5 on 23 Dec: a third
# of medium (225,203 characters, 78,483 tokens) and a fortieth of large (210,125 characters, 70,193 tokens). Large has
# more plain paperwork, which packs a little more densely.
CHARS_PER_TOKEN = {"tiny": 2.87, "medium": 2.87, "large": 2.99}

SIZES = {
    "tiny": {"target_tokens": 40_000, "weeks": 6, "country_weekly": False, "experiments": 2, "incidents": 2,
             "meeting_teams": ["growth", "product"], "threads": 6, "outside": 3, "campaign_countries": ["CA", "US"]},
    "medium": {"target_tokens": 250_000, "weeks": None, "country_weekly": False, "experiments": 12, "incidents": 12,
               "meeting_teams": ["growth", "finance", "product", "data"], "threads": 40, "outside": 10,
               "campaign_countries": list(C.COUNTRIES)},
    "large": {"target_tokens": 3_000_000, "weeks": None, "country_weekly": True, "experiments": 60, "incidents": 60,
              "meeting_teams": list(KT.AGENDA), "threads": 400, "outside": 10, "campaign_countries": list(C.COUNTRIES)},
}
NEW_TOPICS = {"people_ops": "People: hiring, leave, benefits", "it_security": "IT and security",
              "workplace": "Offices, offsites and travel", "engineering": "Engineering: releases, services, on-call",
              "design": "Product design reviews", "customer_research": "Customer interviews and research",
              "company": "Company news, all-hands and planning", "sales": "Sales: pipeline and the Team plan"}


def rng_for(kind: str, i) -> random.Random:
    return random.Random(f"{SEED}:{kind}:{i}")


def corpus_dir(size: str) -> Path:
    return ROOT / "build" / "corpus" / size


def months() -> list[tuple[int, int]]:
    out, y, m = [], C.START.year, C.START.month
    while date(y, m, 1) <= C.END:
        out.append((y, m))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def full_months() -> list[tuple[int, int]]:
    return [(y, m) for y, m in months() if date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1) <= C.END]


def select(f: Facts, size: str) -> list[Doc]:
    cfg = SIZES[size]
    ws_all = weeks()
    ws_list = ws_all if cfg["weeks"] is None else ws_all[-cfg["weeks"]:]
    docs: list[Doc] = []
    # Numbers: every week, month and campaign.
    docs += [KM.growth_weekly(f, ws) for ws in ws_list]
    docs += [KM.finance_weekly(f, ws) for ws in ws_list if ws + timedelta(days=15) <= C.AS_OF]
    docs += [KM.month_close(f, y, m) for y, m in full_months()]
    docs += [KM.growth_retention(f, y, m) for y, m in full_months() if (y, m) > (C.START.year, C.START.month)]
    if cfg["country_weekly"]:
        docs += [KM.country_weekly(f, ws, c) for ws in ws_list for c in C.COUNTRIES]
    for y, m in months():
        for c in cfg["campaign_countries"]:
            for chn in KM.PAID:
                pair = (KM.campaign_recap(f, y, m, c, chn),
                        KM.campaign_brief(f, y, m, c, chn, rng_for("brief", f"{y}-{m}-{c}-{chn}")))
                docs += [doc for doc in pair if doc]
    docs += [KM.experiment(f, i, rng_for("experiment", i)) for i in range(cfg["experiments"])]
    # Look-alikes and mistakes the company made at the time.
    docs += [KM.revenue_draft(f, 2026, 7, superseded=False), KM.revenue_draft(f, 2026, 8, superseded=True),
             KM.retired_metric_page(f)]
    docs += [KM.sales_deck(f, date(y, m, 15)) for y, m in months() if date(y, m, 15) <= C.END]
    # Words.
    docs += [KT.incident(i, rng_for("incident", i)) for i in range(cfg["incidents"])]
    docs += [KT.meeting(t, ws, rng_for("meeting", f"{t}-{ws}")) for t in cfg["meeting_teams"] for ws in ws_list]
    docs += [KT.thread(i, rng_for("thread", i)) for i in range(cfg["threads"])]
    docs += [KT.outside(i, rng_for("outside", i)) for i in range(cfg["outside"])]
    # The two buried issues and their look-alikes, at every size.
    docs += KT.sdk_notes() + KT.refund_threads()
    docs = [d for d in docs if d.date <= C.AS_OF]
    # Ordinary paperwork until the size is reached.
    small = sum(len(i["summary"]) + len(i["label"]) for i in IX.load("modeled"))
    have = small + sum(len(d.body) for d in docs)
    target = cfg["target_tokens"] * CHARS_PER_TOKEN[size]
    i = 0
    while have < target:
        d = KT.noise(i, rng_for("noise", i))
        docs.append(d)
        have += len(d.body)
        i += 1
    ids = [d.id for d in docs]
    dup = {x for x in ids if ids.count(x) > 1} if len(ids) != len(set(ids)) else set()
    assert not dup, f"duplicate ids: {sorted(dup)[:5]}"
    return docs


def index_items(docs: list[Doc]) -> list[dict]:
    items = [IX.item(f"topic.{k}", "topic", ["raw", "modeled"], v, v, topics=[k], source_ref="cw/corpus/build.py")
             for k, v in NEW_TOPICS.items()]
    for d in docs:
        type_ = d.id.split(".")[0]
        extra = {"status": d.status}
        if d.superseded_by:
            extra["superseded_by"] = d.superseded_by
        if type_ == "analysis":
            extra["period"] = {"start": d.date.isoformat(), "end": None}
        head = f"{d.title} ({d.date.isoformat()}, {d.author}, status: {d.status})."
        items.append(IX.item(d.id, type_, ["raw", "modeled"], head, d.body, topics=d.topics, access=d.access,
                             source_ref=f"corpus/{d.path}", entities=d.entities, owner=d.author, **extra))
    return items


def write(size: str, docs: list[Doc]) -> dict:
    out = corpus_dir(size)
    if out.exists():
        shutil.rmtree(out)
    h = hashlib.sha256()
    for d in sorted(docs, key=lambda d: d.path):
        p = out / "docs" / d.path
        p.parent.mkdir(parents=True, exist_ok=True)
        text = d.text()
        p.write_text(text)
        h.update(d.path.encode() + b"\0" + text.encode())
    corpus_items = index_items(docs)
    for layer in ("raw", "modeled"):
        items = IX.load(layer) + [i for i in corpus_items if layer in i["layers"]]
        ids = [i["id"] for i in items]
        assert len(ids) == len(set(ids)), f"duplicate ids in the {size} {layer} index"
        with IX.index_path(layer, size).open("w") as fh:
            for i in sorted(items, key=lambda i: i["id"]):
                fh.write(json.dumps(i, default=str) + "\n")
    chars = sum(len(d.body) for d in docs)
    by_kind: dict[str, int] = {}
    for d in docs:
        by_kind[d.kind] = by_kind.get(d.kind, 0) + 1
    manifest = {"size": size, "seed": SEED, "hash": "sha256:" + h.hexdigest()[:16], "documents": len(docs),
                "chars": chars, "chars_per_token": CHARS_PER_TOKEN[size], "tokens_est": round(chars / CHARS_PER_TOKEN[size]),
                "by_kind": dict(sorted(by_kind.items())), "docs": [d.manifest() for d in sorted(docs, key=lambda d: d.id)]}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1, default=str) + "\n")
    return manifest


def facts() -> Facts:
    W.ensure()
    return Facts(simulate(C.SEED), W.layer_db("raw"), W.layer_db("modeled"))


def build(size: str, f: Facts | None = None) -> dict:
    f = f or facts()
    return write(size, select(f, size))
