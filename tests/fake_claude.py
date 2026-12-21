"""A stand-in for `claude -p` used by the tests. It makes no model calls.

It reads the same flags as the real CLI, starts the MCP server from --mcp-config, calls run_sql
once, and prints a result shaped like Claude Code's --output-format json.
"""

import json
import os
import subprocess
import sys
import uuid


def flag(args, name, default=None):
    return args[args.index(name) + 1] if name in args else default


def mcp_query(cfg_path, sql):
    srv = json.load(open(cfg_path))["mcpServers"]["eval"]
    p = subprocess.Popen([srv["command"], *srv["args"]], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                         env={**os.environ, **srv.get("env", {})})
    msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "run_sql", "arguments": {"sql": sql}}}]
    out, _ = p.communicate("".join(json.dumps(m) + "\n" for m in msgs), timeout=60)
    replies = [json.loads(line) for line in out.splitlines()]
    return replies[-1]["result"]["content"][0]["text"]


def answer(prompt, cfg):
    q = prompt.lower()
    if "nps" in q or "support tickets" in q or "checklist" in q:
        return {"status": "cannot_answer", "answer_text": "That data isn't in the warehouse.", "values": [], "sql": [],
                "context_ids": [], "caveats": [], "assumptions": [], "clarification": None}
    if q.startswith("what was revenue") or q.startswith("how many users") or "conversion rate last month" in q:
        return {"status": "needs_clarification", "answer_text": "Which one do you mean?", "values": [], "sql": [],
                "context_ids": [], "caveats": [], "assumptions": [],
                "clarification": {"question": "Which?", "options": [{"label": "MRR", "context_id": None},
                                                                     {"label": "Net revenue", "context_id": None}]}}
    sql = "select count(*) as n from information_schema.tables"
    text = mcp_query(cfg, sql)
    n = float(text.splitlines()[1])
    return {"status": "answered", "answer_text": f"There are {n:.0f} tables.", "values": [
        {"metric": "tables", "value": n, "unit": "count", "period_start": None, "period_end": None, "segment": [], "sql_index": 0}],
        "sql": [sql], "context_ids": [], "caveats": [], "assumptions": [], "clarification": None}


def verdict(payload):
    ans = payload["answer"]
    return {"values": [{"gold_index": g["index"], "value_index": 0 if ans["values"] else None, "value_from_text": None,
                        "evidence": "fake"} for g in payload["gold_items"]],
            "rubric_required": [{"index": i, "pass": True, "evidence": "fake"} for i, _ in enumerate(payload["rubric"]["required"])],
            "rubric_forbidden": [{"index": i, "present": False, "evidence": "fake"} for i, _ in enumerate(payload["rubric"]["forbidden"])],
            "caveat": {"relevant": False, "evidence": ""},
            "states_assumption_and_alternative": False if payload["expected_behavior"] == "ask" else None,
            "clarification_options_covered": True if ans["status"] == "needs_clarification" else None}


def main():
    args = sys.argv[1:]
    if "--version" in args:
        print("0.0.0 (Claude Code, fake)")
        return
    prompt = args[args.index("-p") + 1]
    cfg = flag(args, "--mcp-config")
    if "--resume" in args:
        out = answer("", cfg) if cfg else None
    else:
        out = answer(prompt, cfg) if cfg else verdict(json.loads(prompt))
    model = flag(args, "--model")
    print(json.dumps({
        "type": "result", "subtype": "success", "is_error": False, "result": json.dumps(out), "structured_output": out,
        "session_id": str(uuid.uuid4()), "num_turns": 3, "stop_reason": "end_turn", "total_cost_usd": 0.05,
        "usage": {"input_tokens": 100, "cache_creation_input_tokens": 2000, "cache_read_input_tokens": 5000, "output_tokens": 300},
        "modelUsage": {model: {"inputTokens": 100, "outputTokens": 300},
                       # the real CLI also makes a small side call to a cheaper model
                       "claude-haiku-5-5": {"inputTokens": 1175, "outputTokens": 15}}}))


if __name__ == "__main__":
    main()
