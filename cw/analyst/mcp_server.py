"""A minimal MCP server over stdio, named "eval", serving run_sql, fetch_context and search_context.

Hand-written JSON-RPC (newline-delimited, MCP stdio transport) so the project needs no compiled
dependencies. Claude Code starts it from the run's mcp.json. Configured by environment:

  CW_LAYER        raw | modeled
  CW_LAYER_DB     path to that layer's DuckDB file
  CW_PERMITTED    path to a JSON file of permitted context items (fetch_context), optional
  CW_INDEX        path to a context index (JSONL) to serve instead, filtered to CW_ROLES (comma-separated)
  CW_SEARCH       path to that index's search file (cw/analyst/search.py), for search_context
  CW_SEARCH_RESULTS  results per search_context call unless the analyst asks for more (default 10, max 20)
  CW_MAX_CONTEXT  search_context plus fetch_context call cap per run (default 30)
  CW_COLLAPSE     1 to keep only the best-ranked of near-duplicate items in search results
  CW_SEARCH_MODE  lexical (default), embedding or hybrid (cw/analyst/search.py)
  CW_EMBED        path to that index's vectors (cw/analyst/embed.py), unless the mode is lexical
  CW_TOOLS        comma-separated tool names to expose (default: run_sql)
  CW_TOOL_LOG     JSONL file every call is appended to; also how the 30-call SQL cap is counted
  CW_MAX_SQL      SQL call cap per run (default 30)
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

from cw.analyst import embed, pack, search, tools

PROTOCOL = "2025-06-18"

TOOL_DEFS = {
    "run_sql": {
        "name": "run_sql",
        "description": (
            "Run one read-only DuckDB SQL query (SELECT or WITH) against the warehouse and get back up to "
            "200 rows as tab-separated text, plus the total row count. Qualify tables with their schema. "
            "information_schema is available for finding tables and columns."
        ),
        "inputSchema": {"type": "object", "properties": {"sql": {"type": "string", "description": "One DuckDB SQL query"}},
                        "required": ["sql"], "additionalProperties": False},
    },
    "fetch_context": {
        "name": "fetch_context",
        "description": "Fetch the full text of a context item (a doc, analysis, issue, metric or model) by its id.",
        "inputSchema": {"type": "object", "properties": {"id": {"type": "string", "description": "Context item id, e.g. doc.finance_metrics_handbook"}},
                        "required": ["id"], "additionalProperties": False},
    },
    "search_context": {
        "name": "search_context",
        "description": (
            "Search everything the company has written down about its data: metric definitions, table docs, known "
            "data issues, business events, documents, threads and past analyses. Returns the best matches' ids, labels "
            "and opening lines, best first. Read an item in full with fetch_context."
        ),
        "inputSchema": {"type": "object", "properties": {
            "query": {"type": "string", "description": "Words to search for"},
            "limit": {"type": "integer", "minimum": 1, "maximum": 20, "description": "How many results (default 10)"}},
            "required": ["query"], "additionalProperties": False},
    },
}


def snippet(item: dict, n: int = 200) -> str:
    lines = [ln for ln in (item.get("body") or item["summary"]).splitlines() if ln.strip() and not ln.startswith("#")]
    text = " ".join(" ".join(lines).split())
    return text[:n] + ("..." if len(text) > n else "")


class Server:
    def __init__(self) -> None:
        self.layer = os.environ["CW_LAYER"]
        self.db = Path(os.environ["CW_LAYER_DB"])
        self.tools = [t for t in os.environ.get("CW_TOOLS", "run_sql").split(",") if t]
        self.log = Path(os.environ["CW_TOOL_LOG"]) if os.environ.get("CW_TOOL_LOG") else None
        self.max_sql = int(os.environ.get("CW_MAX_SQL", "30"))
        p = os.environ.get("CW_PERMITTED")
        self.permitted = {i["id"]: i for i in json.loads(Path(p).read_text())} if p else {}
        if os.environ.get("CW_INDEX"):
            roles = set(os.environ.get("CW_ROLES", "").split(","))
            items = (json.loads(line) for line in Path(os.environ["CW_INDEX"]).read_text().splitlines())
            self.permitted = {i["id"]: i for i in items if roles & set(i["access"])}
        self.searcher = search.load("", "", Path(os.environ["CW_SEARCH"])) if os.environ.get("CW_SEARCH") else None
        self.search_results = int(os.environ.get("CW_SEARCH_RESULTS", "10"))
        self.max_context = int(os.environ.get("CW_MAX_CONTEXT", "30"))
        self.collapse = os.environ.get("CW_COLLAPSE") == "1"
        self.mode = os.environ.get("CW_SEARCH_MODE", "lexical")
        self.vectors = embed.load("", "", Path(os.environ["CW_EMBED"])) if os.environ.get("CW_EMBED") else None

    def calls(self, *names: str) -> int:
        if not self.log or not self.log.exists():
            return 0
        lines = self.log.read_text().splitlines()
        return sum(1 for line in lines for n in names if f'"tool": "{n}"' in line)

    def sql_calls(self) -> int:
        return self.calls("run_sql")

    def run_search(self, query: str, limit: int) -> tuple[str, list[str]]:
        if not query.strip():
            raise tools.ToolError("Give some words to search for.")
        k = min(max(limit, 1), 20)
        hits = search.find(query, k * 5 if self.collapse else k, set(self.permitted), self.mode, self.searcher,
                           self.vectors)
        if self.collapse:
            keep = set(pack.collapse([i for i, _ in hits], self.permitted))
            hits = [h for h in hits if h[0] in keep][:k]
        if not hits:
            return f'No matches for "{query}".', []
        out = [f'{len(hits)} results for "{query}", best first:', ""]
        for n, (i, _) in enumerate(hits, 1):
            it = self.permitted[i]
            out += [f"{n}. {i} ({it['type']})", f"   {it['label']}", f"   {snippet(it)}"]
        return "\n".join(out), [i for i, _ in hits]

    def record(self, entry: dict) -> None:
        if self.log:
            with self.log.open("a") as f:
                f.write(json.dumps(entry) + "\n")

    def call(self, name: str, args: dict) -> dict:
        entry = {"tool": name, "t": time.time()}
        if name not in self.tools:
            return {"content": [{"type": "text", "text": f"Unknown tool {name}"}], "isError": True}
        if name == "run_sql":
            sql = str(args.get("sql", ""))
            entry["sql"] = sql
            if self.sql_calls() >= self.max_sql:
                out, err, ms, rows = None, f"SQL call limit reached ({self.max_sql}). Answer with what you have.", 0, None
            else:
                res, err, ms = tools.timed(tools.run_sql, sql, self.db, self.layer)
                out, rows = (res if res else (None, None))
            entry |= {"rows": rows, "ms": ms, "error": err}
        elif self.calls("search_context", "fetch_context") >= self.max_context:
            entry |= {k: args.get(k) for k in ("id", "query") if k in args}
            out, err, ms = None, f"Context call limit reached ({self.max_context}). Answer with what you have.", 0
            entry |= {"ms": ms, "error": err}
        elif name == "search_context":
            entry["query"] = str(args.get("query", ""))
            res, err, ms = tools.timed(self.run_search, entry["query"], int(args.get("limit") or self.search_results))
            out, entry["results"] = (res if res else (None, []))
            entry |= {"ms": ms, "error": err}
        else:
            entry["id"] = str(args.get("id", ""))
            out, err, ms = tools.timed(tools.fetch_context, entry["id"], self.permitted)
            entry |= {"ms": ms, "error": err}
        self.record(entry)
        if err:
            return {"content": [{"type": "text", "text": err}], "isError": True}
        return {"content": [{"type": "text", "text": out}], "isError": False}

    def handle(self, msg: dict) -> dict | None:
        method, mid = msg.get("method"), msg.get("id")
        if mid is None:
            return None  # notifications (initialized, cancelled) need no reply
        if method == "initialize":
            requested = (msg.get("params") or {}).get("protocolVersion") or PROTOCOL
            result = {"protocolVersion": requested, "capabilities": {"tools": {"listChanged": False}},
                      "serverInfo": {"name": "eval", "version": "0.1.0"}}
        elif method == "tools/list":
            result = {"tools": [TOOL_DEFS[t] for t in self.tools]}
        elif method == "tools/call":
            p = msg.get("params") or {}
            result = self.call(p.get("name", ""), p.get("arguments") or {})
        elif method == "ping":
            result = {}
        elif method in ("resources/list", "prompts/list"):
            result = {method.split("/")[0]: []}
        else:
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"Method not found: {method}"}}
        return {"jsonrpc": "2.0", "id": mid, "result": result}


def main() -> None:
    server = Server()
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        msgs = msg if isinstance(msg, list) else [msg]
        replies = [r for m in msgs if (r := server.handle(m)) is not None]
        for r in replies:
            sys.stdout.write(json.dumps(r) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
