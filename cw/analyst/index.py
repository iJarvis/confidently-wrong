"""Compile the context index: one JSON line per item, per layer.

Sources: dbt's manifest.json (metrics, models, sources), context/*.yml (topics, issues, events,
owners) and the company docs' front matter. In M1 every summary is rendered from the source text
by code; model-written summaries arrive with M2. `python -m cw.analyst.index`
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import duckdb
import yaml

from cw.analyst.layers import layer_db

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "dbt" / "target" / "manifest.json"
SIZE = "small"


def index_path(layer: str, size: str = SIZE) -> Path:
    return ROOT / "build" / f"index.{layer}.{size}.jsonl"


def tokens(text: str) -> int:
    """Rough token estimate (about 4 characters a token). The real count comes with M2."""
    return max(1, round(len(text) / 4))


def sha(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode()).hexdigest()[:16]


def item(id, type, layers, label, summary, *, topics, access=("all_staff",), source_ref, body=None, **extra):
    out = {
        "id": id, "type": type, "layers": list(layers), "label": label, "summary": summary.strip(),
        "body_ref": source_ref if body else None, "topics": [f"topic.{t}" if not t.startswith("topic.") else t for t in topics],
        "entities": extra.pop("entities", []), "access": list(access), "period": extra.pop("period", None),
        "severity": extra.pop("severity", None), "family": extra.pop("family", None),
        "default_for_family": extra.pop("default_for_family", False), "superseded_by": extra.pop("superseded_by", None),
        "owner": extra.pop("owner", None), "source_ref": source_ref, "source_hash": sha(body or summary),
        "generated": None, "reviewed": None,
        "tokens": {"label": tokens(label), "summary": tokens(summary)} | ({"body": tokens(body)} if body else {}),
    }
    out.update(extra)
    if body:
        out["body"] = body.strip()
    return out


def columns_by_table(layer: str) -> dict[str, list[tuple[str, str]]]:
    con = duckdb.connect(str(layer_db(layer)), read_only=True)
    rows = con.execute(
        "select table_schema || '.' || table_name, column_name, data_type from information_schema.columns "
        "where table_schema not in ('information_schema', 'pg_catalog') order by table_schema, table_name, ordinal_position"
    ).fetchall()
    con.close()
    out: dict[str, list[tuple[str, str]]] = {}
    for table, col, typ in rows:
        out.setdefault(table, []).append((col, typ))
    return out


def topic_items():
    data = yaml.safe_load((ROOT / "context" / "topics.yml").read_text())
    for t in data["topics"]:
        yield item(t["id"], "topic", ["raw", "modeled"], t["label"], t["label"], topics=[t["id"]],
                   source_ref="context/topics.yml")


def metric_items(manifest):
    sms = {sm["name"]: sm for sm in manifest["semantic_models"].values()}
    measures = {m["name"]: (sm, m) for sm in sms.values() for m in sm["measures"]}
    for m in manifest["metrics"].values():
        ctx = (m.get("config") or {}).get("meta", {}).get("context") or m.get("meta", {}).get("context")
        if not ctx:
            continue  # helper metrics (numerators and denominators) aren't catalog items
        tp = m["type_params"]
        if m["type"] == "ratio":
            num, den = tp["numerator"]["name"], tp["denominator"]["name"]
            calc = f"Ratio of {num} to {den}."
            sm = measures.get(manifest["metrics"][f"metric.shiftnook.{num}"]["type_params"]["measure"]["name"])[0]
        else:
            sm, meas = measures[tp["measure"]["name"]]
            calc = f"{meas['agg']}({meas.get('expr') or meas['name']})."
        model = sm["node_relation"]["schema_name"] + "." + sm["node_relation"]["alias"]
        dims = ", ".join(d["name"] for d in sm["dimensions"])
        lines = [m["description"].strip(), f"Computed from {model}: {calc} Dimensions: {dims}."]
        if ctx.get("supersedes"):
            lines.append(f"Replaces: {', '.join(ctx['supersedes'])}.")
        for c in ctx.get("changelog", []):
            lines.append(f"{c['date']}: {c['change']} ({c['decided_in']}).")
        lines.append(f"Owner: {ctx['owner']}.")
        yield item(f"metric.{m['name']}", "metric", ["modeled"], f"{m['label']}: {m['description'].split('.')[0]}.",
                   "\n".join(lines), topics=ctx["topics"], access=ctx.get("access", ["all_staff"]),
                   source_ref=f"dbt://metric.{m['name']}", family=ctx.get("family"),
                   default_for_family=bool(ctx.get("default_for_family")), owner=ctx["owner"],
                   entities=[f"model.{sm['node_relation']['alias']}"])


def model_items(manifest, cols):
    for node in manifest["nodes"].values():
        if node["resource_type"] != "model":
            continue
        ctx = (node.get("config") or {}).get("meta", {}).get("context")
        if not ctx:
            continue
        table = f"{node['schema']}.{node['alias']}"
        described = {c: v.get("description", "") for c, v in node["columns"].items()}
        col_lines = [f"- {c} ({t})" + (f": {described[c]}" if described.get(c) else "") for c, t in cols.get(table, [])]
        upstream = [n.split(".")[-1] for n in node["depends_on"]["nodes"] if ".fct_" in n or ".dim_" in n]
        lines = [node["description"].strip(), f"Table: {table}. Grain: one row per {', '.join(ctx['grain'])}."]
        lines += [f"Join hint: {h}" for h in ctx.get("join_hints", [])]
        if upstream:
            lines.append(f"Built from: {', '.join(upstream)}.")
        lines.append("Columns:")
        lines += col_lines
        yield item(f"model.{node['name']}", "model", ["modeled"], f"{table}: {node['description'].split('.')[0]}.",
                   "\n".join(lines), topics=ctx["topics"], access=ctx.get("access", ["all_staff"]),
                   source_ref=f"dbt://model.{node['name']}", owner=ctx.get("owner"))


def source_items(manifest, cols):
    for src in manifest["sources"].values():
        table = f"{src['schema']}.{src['identifier']}"
        col_lines = ", ".join(f"{c} {t}" for c, t in cols.get(table, []))
        yield item(f"source.{src['name']}", "source", ["raw"], f"{table} (raw export)", f"{table}({col_lines})",
                   topics=["data_platform"], source_ref=f"dbt://source.raw.{src['name']}")


def yaml_items(folder: str, type_: str):
    for path in sorted((ROOT / "context" / folder).glob("*.yml")):
        d = yaml.safe_load(path.read_text())
        rel = str(path.relative_to(ROOT))
        if type_ == "issue":
            lines = [d["effect"].strip(), f"Workaround: {d['workaround']}", f"Status: {d['status']}. Severity: {d['severity']}.",
                     f"Tables: {', '.join(d['tables'])}. Owner: {d['owner']}."]
            yield item(d["id"], "issue", d["layers"], d["title"], "\n".join(lines), topics=d["topics"],
                       access=d["access"], source_ref=rel, severity=d["severity"], entities=d["entities"],
                       owner=d["owner"], period=d.get("period"), status=d["status"])
        else:
            scope = "; ".join(f"{k}: {', '.join(v)}" for k, v in (d.get("scope") or {}).items())
            p = d["period"]
            when = f"From {p['start']}" + (f" to {p['end']}" if p.get("end") else "")
            lines = [f"{when}. {d['description']}", f"Scope: {scope}." if scope else "", f"Source: {d['source_doc']}."]
            yield item(d["id"], "event", ["raw", "modeled"], f"{d['title']} ({p['start']})",
                       "\n".join(x for x in lines if x), topics=d["topics"], access=d["access"], source_ref=rel,
                       period={"start": str(p["start"]), "end": p.get("end") and str(p["end"])},
                       owner=d.get("owner"), entities=[d["source_doc"]])


def owner_items():
    data = yaml.safe_load((ROOT / "context" / "owners.yml").read_text())
    owns: dict[str, list[str]] = {}
    for o in data["owners"]:
        owns.setdefault(o["owner"], []).append(o["id"].removeprefix("topic.") + (f" ({o['note']})" if o.get("note") else ""))
    for role, r in data["roles"].items():
        name = role.removeprefix("role.")
        summary = f"{r['title']}, {r['team']} team." + (f" Owns: {'; '.join(owns[role])}." if role in owns else "")
        yield item(f"owner.{name}", "owner", ["raw", "modeled"], r["title"], summary, topics=["data_platform"],
                   source_ref="context/owners.yml")


FRONT = re.compile(r"^---\n(.*?)\n---\n(.*)$", re.S)


def doc_items():
    for path in sorted((ROOT / "company" / "docs").rglob("*.md")):
        fm, body = FRONT.match(path.read_text()).groups()
        d = yaml.safe_load(fm)
        type_ = d["id"].split(".")[0]
        status = d.get("status", "current")
        extra = {"status": status}
        if d.get("superseded_by"):
            extra["superseded_by"] = d["superseded_by"]
        if d.get("defines"):
            fams = [x["family"] for x in d["defines"]]
            extra["family"] = fams[0] if len(fams) == 1 else None
            extra["defines"] = fams
        if type_ == "analysis":
            extra["period"] = {"start": str(d["date"]), "end": None}
        head = f"{d['title']} ({d['date']}, {d['author']}, status: {status})."
        yield item(d["id"], type_, ["raw", "modeled"], head, body, topics=d["topics"], access=d["access"],
                   source_ref=str(path.relative_to(ROOT)), entities=d.get("entities", []), owner=d["author"], **extra)


def build() -> dict[str, int]:
    manifest = json.loads(MANIFEST.read_text())
    counts = {}
    for layer in ("raw", "modeled"):
        cols = columns_by_table(layer)
        items = [*topic_items(), *yaml_items("issues", "issue"), *yaml_items("events", "event"), *owner_items(), *doc_items()]
        items += list(metric_items(manifest)) + list(model_items(manifest, cols)) if layer == "modeled" else list(source_items(manifest, cols))
        items = [i for i in items if layer in i["layers"]]
        ids = [i["id"] for i in items]
        assert len(ids) == len(set(ids)), f"duplicate ids in {layer}"
        with index_path(layer).open("w") as f:
            for i in sorted(items, key=lambda i: i["id"]):
                f.write(json.dumps(i, default=str) + "\n")
        counts[layer] = len(items)
        print(f"{index_path(layer).relative_to(ROOT)}: {len(items)} items, "
              f"{sum(i['tokens']['summary'] for i in items):,} summary tokens (est.)")
    return counts


def load(layer: str, size: str = SIZE) -> list[dict]:
    return [json.loads(line) for line in index_path(layer, size).read_text().splitlines()]


if __name__ == "__main__":
    build()
