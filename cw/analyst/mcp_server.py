"""A minimal MCP server over stdio, named "eval", serving run_sql and fetch_context.

Hand-written JSON-RPC (newline-delimited, MCP stdio transport) so the project needs no compiled
dependencies. Claude Code starts it from the run's mcp.json. Configured by environment:

  CW_LAYER        raw | modeled
  CW_LAYER_DB     path to that layer's DuckDB file
  CW_PERMITTED    path to a JSON file of permitted context items (fetch_context), optional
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

from cw.analyst import tools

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
}


class Server:
    def __init__(self) -> None:
        self.layer = os.environ["CW_LAYER"]
        self.db = Path(os.environ["CW_LAYER_DB"])
        self.tools = [t for t in os.environ.get("CW_TOOLS", "run_sql").split(",") if t]
        self.log = Path(os.environ["CW_TOOL_LOG"]) if os.environ.get("CW_TOOL_LOG") else None
        self.max_sql = int(os.environ.get("CW_MAX_SQL", "30"))
        p = os.environ.get("CW_PERMITTED")
        self.permitted = {i["id"]: i for i in json.loads(Path(p).read_text())} if p else {}

    def sql_calls(self) -> int:
        if not self.log or not self.log.exists():
            return 0
        return sum(1 for line in self.log.read_text().splitlines() if '"tool": "run_sql"' in line)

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
