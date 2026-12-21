"""Day-one checks on the subscription. Makes 3 to 4 Opus calls.

  python -m cw.bench.dayone        writes eval/dayone.json and prints a pass or fail per check
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from cw.analyst import answer, claude, prompt
from cw.analyst.layers import layer_db
from cw.bench import questions as Q

ROOT = Path(__file__).resolve().parents[2]


def main() -> int:
    report: dict = {"harness": claude.version(), "binary": claude.binary()}
    q = {x["id"]: x for x in Q.load("dev")}["q.mrr_end_nov"]
    sp, _ = prompt.render("modeled", "none", q["persona"])

    # 1. Only our tool and our MCP server reach the run.
    with tempfile.TemporaryDirectory(prefix="cw-day1-") as tmp:
        cfg = Path(tmp) / "mcp.json"
        cfg.write_text(json.dumps({"mcpServers": {"eval": {"type": "stdio", "command": sys.executable,
            "args": ["-m", "cw.analyst.mcp_server"], "env": {"PYTHONPATH": str(ROOT), "CW_LAYER": "modeled",
            "CW_LAYER_DB": str(layer_db("modeled")), "CW_TOOLS": "run_sql"}}}}))
        cmd = [claude.binary(), "-p", "Reply with the word ready. Don't call any tools.", "--model", "claude-haiku-5-5",
               "--system-prompt-file", str(sp), "--tools", "", "--mcp-config", str(cfg), "--strict-mcp-config",
               "--allowedTools", "mcp__eval__run_sql", "--setting-sources", "project",
               "--output-format", "stream-json", "--verbose"]
        out = subprocess.run(cmd, cwd=tmp, env=claude.clean_env(), capture_output=True, text=True, timeout=300)
    events = [json.loads(line) for line in out.stdout.splitlines() if line.startswith("{")]
    init = next((e for e in events if e.get("type") == "system" and e.get("subtype") == "init"), {})
    tools, servers = init.get("tools"), init.get("mcp_servers")
    report["1_tools"] = {"tools": tools, "mcp_servers": servers, "init_keys": sorted(init),
                         "ok": tools == ["mcp__eval__run_sql"] and [s.get("name") for s in servers or []] == ["eval"]}

    # 2, 4, 5. One real question with tools and the schema, then a resume.
    trace = answer.run(q, "modeled", "everything", 99, harness=report["harness"])
    report["4_schema_with_tools"] = {"ok": trace["answer"] is not None and trace["sql_calls"] > 0,
                                     "sql_calls": trace["sql_calls"], "error": trace["error"], "answer": trace["answer"]}
    report["2_result_fields"] = {"usage": trace["usage"], "models_used": trace["models_used"],
                                 "session_id": trace["session_id"], "cost": trace["cost_usd"],
                                 "ok": bool(trace["session_id"] and trace["models_used"] and trace["usage"].get("cache_read") is not None)}
    with tempfile.TemporaryDirectory(prefix="cw-day1-") as tmp:
        res = claude.call(args=["--model", claude.CONFIG["answer"]["model"], "--effort", "low", "--tools", "",
                                "--strict-mcp-config", "--json-schema", answer.SCHEMA_TEXT, "--setting-sources", "project",
                                "--output-format", "json"],
                          prompt="Return the same structured answer again, unchanged.", cwd=Path(tmp),
                          key_parts={"dayone": "resume", "session": trace["session_id"]}, timeout_s=300,
                          resume_of=trace["session_id"], tag="dayone")
    report["5_resume"] = {"ok": claude.structured(res["result"] or {}) is not None,
                          "result_keys": sorted((res["result"] or {}).keys())}
    report["3_refusal_and_limits"] = {"ok": None, "note": "Check by hand: result keys seen are listed under 5_resume. "
                                      "A usage-limit stop is classified from the result text (claude.classify_failure)."}
    (ROOT / "eval" / "dayone.json").write_text(json.dumps(report, indent=1))
    for k, v in report.items():
        if isinstance(v, dict):
            print(f"{k:<22} {'PASS' if v.get('ok') else ('CHECK' if v.get('ok') is None else 'FAIL')}")
    return 0 if all(v.get("ok") is not False for v in report.values() if isinstance(v, dict)) else 1


if __name__ == "__main__":
    sys.exit(main())
