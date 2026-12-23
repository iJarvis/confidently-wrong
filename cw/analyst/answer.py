"""Answer one question under one condition and return its trace.

The tool log written by the MCP server is cached alongside Claude's result, so a replayed run
rebuilds the same trace without touching the database or Claude Code.
"""

from __future__ import annotations

import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import jsonschema

from cw.analyst import claude, embed, prompt, route, search
from cw.analyst.index import SIZE, index_path
from cw.analyst.index import sha as text_sha
from cw.analyst.layers import layer_db, world_db
from cw.generator import config as C

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_TEXT = (ROOT / "schemas" / "answer.json").read_text()
SCHEMA = json.loads(SCHEMA_TEXT)
M = claude.CONFIG["answer"]
LIMITS = claude.CONFIG["limits"]
HELPER_MAX_OUTPUT = 200  # output tokens another model may write before the run counts as not answered by M


def data_hash(world: str = "v1", size: str = SIZE) -> str:
    """Changes whenever what the analyst can query or read changes: the answer key, both indexes, and the
    code that builds the raw tables and the models. A cached answer from other data is never replayed.

    Today's warehouse at the small size hashes exactly as it always has, so published runs still replay. The v2
    world adds its answer key and the corpus code (cw/corpus), which patches the warehouse and writes the documents."""
    truth = ROOT / "truth" / ("answers.yml" if world == "v1" else f"{world}/answers.yml")
    parts = [truth.read_text(), index_path("raw", size).read_text(), index_path("modeled", size).read_text()]
    patterns = ["cw/generator/*.py", "dbt/dbt_project.yml", "dbt/models/**/*.sql", "dbt/models/**/*.yml",
                "dbt/macros/**/*.sql"] + (["cw/corpus/*.py"] if world != "v1" else [])
    for pattern in patterns:
        parts += [f"{p.relative_to(ROOT)}\n{p.read_text()}" for p in sorted(ROOT.glob(pattern))]
    return text_sha("\n".join(parts))


def legacy(world: str, size: str, strategy: str) -> bool:
    """M1 and the model screen's conditions, whose run ids and cache keys stay exactly as they were."""
    return (world, size) == ("v1", SIZE) and strategy in ("none", "everything")


def run_id(qid: str, layer: str, strategy: str, repeat: int, size: str = SIZE, world: str = "v1") -> str:
    if legacy(world, size, strategy):
        return f"{qid}-{layer}-{strategy}-r{repeat}"
    return f"{qid}-{world}-{layer}-{strategy}-{size}-r{repeat}"


def rule_failures(ans: dict) -> list[str]:
    """Business rules checked in code after the schema. Rules 1 and 3 need routing (M2)."""
    out = []
    for i, v in enumerate(ans["values"]):
        if not 0 <= v["sql_index"] < len(ans["sql"]):
            out.append(f"values[{i}].sql_index is {v['sql_index']}, but sql has {len(ans['sql'])} queries. "
                       "Every value must point at the query it came from.")
    if ans["status"] == "needs_clarification" and (not ans["clarification"] or len(ans["clarification"]["options"]) < 2):
        out.append("status is needs_clarification, so clarification must offer at least two options.")
    if ans["status"] == "answered" and ans["clarification"] is not None:
        out.append("status is answered, so clarification must be null.")
    return out


def check(result: dict | None) -> tuple[dict | None, list[str]]:
    ans = claude.structured(result or {})
    if ans is None:
        return None, ["No structured answer was returned."]
    try:
        jsonschema.validate(ans, SCHEMA)
    except jsonschema.ValidationError as e:
        return None, [f"The answer doesn't match the schema: {e.message}"]
    return ans, rule_failures(ans)


def read_log(path: Path) -> list[dict]:
    if not path.exists():
        return []
    calls = [json.loads(line) for line in path.read_text().splitlines()]
    return [{k: c.get(k) for k in ("tool", "sql", "id", "query", "results", "rows", "ms", "error") if k in c} for c in calls]


def run(question: dict, layer: str, strategy: str, repeat: int, *, harness: str, model: dict | None = None,
        size: str = SIZE, world: str = "v1") -> dict:
    """One answer. `model` ({model, effort, prompt}) overrides the pinned answer model and the prompt version
    (v1 unless given), for model screens and prompt trials. `size` and `world` pick the company (docs/13)."""
    m = model or M
    version = m.get("prompt") or "v1"
    persona = question["persona"]
    assert strategy in route.STRATEGIES, strategy
    assert size == SIZE or world != "v1", "the medium and large companies are written on the v2 world"
    if strategy in route.CHOOSING:
        rt = route.route(question["text"], layer=layer, size=size, world=world, persona=persona, strategy=strategy)
        sp_path = rt.pop("system_prompt")
        packed = [p["id"] for p in rt["packed"]]
    else:
        sp_path, packed = prompt.render(layer, strategy, persona, version, size=size, world=world)
        rt = None
    sp_text = sp_path.read_text()
    user_prompt = question["text"]
    tools = route.TOOLS[strategy]
    allowed = [f"mcp__eval__{t}" for t in tools]
    started = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    dhash = data_hash(world, size)
    key_parts = {"model": m["model"], "effort": m["effort"], "system": sp_text, "schema": SCHEMA_TEXT, "tools": tools,
                 "layer": layer, "repeat": repeat, "data": dhash, "max_sql": LIMITS["max_sql_calls"]}
    env = {"PYTHONPATH": str(ROOT), "CW_LAYER": layer, "CW_LAYER_DB": str(layer_db(layer)),
           "CW_TOOLS": ",".join(tools), "CW_MAX_SQL": str(LIMITS["max_sql_calls"])}
    if not legacy(world, size, strategy):
        key_parts |= {"world": world, "size": size, "context_code": route.code_hash()}
        env |= {"CW_LAYER_DB": str(world_db(layer, world)), "CW_INDEX": str(index_path(layer, size)),
                "CW_ROLES": ",".join(prompt.personas()[persona]["roles"]),
                "CW_SEARCH_RESULTS": str(route.CFG["search_results"]), "CW_MAX_CONTEXT": str(route.CFG["max_context_calls"]),
                "CW_COLLAPSE": "1" if route.CFG.get("collapse_duplicates") else "0",
                "CW_SEARCH_MODE": route.CFG.get("search_mode", "lexical")}
        if "search_context" in tools:
            search.load(layer, size)  # builds the search file if the index changed
            env["CW_SEARCH"] = str(search.path_for(layer, size))
            if env["CW_SEARCH_MODE"] != "lexical":
                embed.load(layer, size)
                env["CW_EMBED"] = str(embed.path_for(layer, size))

    with tempfile.TemporaryDirectory(prefix="cw-run-") as tmp:
        tmp = Path(tmp)
        log = tmp / "tools.jsonl"
        (tmp / "mcp.json").write_text(json.dumps({"mcpServers": {"eval": {
            "type": "stdio", "command": sys.executable, "args": ["-m", "cw.analyst.mcp_server"],
            "env": env | {"CW_TOOL_LOG": str(log)}}}}))
        args = ["--model", m["model"], "--effort", m["effort"], "--system-prompt-file", str(sp_path),
                "--tools", "", "--mcp-config", str(tmp / "mcp.json"), "--strict-mcp-config",
                "--allowedTools", *allowed, "--json-schema", SCHEMA_TEXT,
                "--setting-sources", "project", "--output-format", "json"]
        first = claude.call(args=args, prompt=user_prompt, cwd=tmp, key_parts=key_parts, timeout_s=LIMITS["run_timeout_s"])
        if not first.get("cached"):
            first["tool_log"] = read_log(log)
            claude.CACHE.joinpath("answer").mkdir(parents=True, exist_ok=True)
            _store_log(key_parts, user_prompt, first["tool_log"])
        else:
            first["tool_log"] = _load_log(key_parts, user_prompt)
        calls = [first]
        ans, failures = (None, ["Run timed out."]) if first["timed_out"] else check(first["result"])
        retried = None
        session = (first["result"] or {}).get("session_id")
        if failures and ans is not None and session and not first["timed_out"]:
            fix = "Your answer broke a rule: " + " ".join(failures) + " Return the corrected structured answer."
            second = claude.call(args=args, prompt=fix, cwd=tmp, key_parts=key_parts | {"retry_of": session},
                                 timeout_s=LIMITS["run_timeout_s"], resume_of=session)
            calls.append(second)
            retried = failures
            ans, failures = (None, ["Retry timed out."]) if second["timed_out"] else check(second["result"])
        if len(calls) > 1 and not calls[1].get("cached"):
            calls[1]["tool_log"] = read_log(log)[len(first["tool_log"]):]
            _store_log(key_parts | {"retry_of": session}, fix, calls[1]["tool_log"])
        elif len(calls) > 1:
            calls[1]["tool_log"] = _load_log(key_parts | {"retry_of": session}, fix)

    results = [c["result"] or {} for c in calls]
    usage = {}
    for r in results:
        usage = claude.add_usage(usage, claude.usage_of(r))
    models = sorted({m for r in results for m in (r.get("modelUsage") or {})})
    # Claude Code makes a small side call to a cheaper model (about 1.2k tokens in, 15 out on
    # 2.1.341). That is allowed and recorded; the answer itself must come from the answer model.
    helpers: dict[str, dict] = {}
    for r in results:
        for name, u in (r.get("modelUsage") or {}).items():
            if not name.startswith(m["model"]):
                h = helpers.setdefault(name, {"input": 0, "output": 0})
                h["input"] += (u.get("inputTokens") or 0) + (u.get("cacheReadInputTokens") or 0) + (u.get("cacheCreationInputTokens") or 0)
                h["output"] += u.get("outputTokens") or 0
    refused = any(r.get("stop_reason") == "refusal" for r in results)
    tool_calls = [c for call in calls for c in call["tool_log"]]
    sql_calls = sum(1 for c in tool_calls if c["tool"] == "run_sql")
    error = None
    if any(c["timed_out"] for c in calls):
        error = "timeout"
    elif any(r.get("is_error") for r in results) and not refused:
        error = "claude_error: " + str(results[-1].get("subtype") or results[-1].get("result", ""))[:200]
    elif failures and not refused:
        error = "invalid_answer: " + " ".join(failures)
    elif models and (len(helpers) == len(models) or sum(h["output"] for h in helpers.values()) > HELPER_MAX_OUTPUT):
        error = "other_model: " + ", ".join(models)
    budget = route.CFG["budget_tokens"] if strategy in ("search", "picks") else None
    config = {"answer_model": m["model"], "effort": m["effort"], "prompt": version, "scorer": None,
              "harness": first.get("harness") or harness, "auth": "subscription", "data_hash": dhash,
              "prompt_hash": text_sha(sp_text), "max_sql_calls": LIMITS["max_sql_calls"]}
    if not legacy(world, size, strategy):
        config |= {"context_code": route.code_hash(), "context_settings": route.CFG}
    if rt is None:
        rt = {"decision": strategy, "packed": packed, "tokens_packed": round(len(sp_text) / 4)}
    rt["tokens_prompt"] = round(len(sp_text) / route.CFG["chars_per_token"])
    menu = rt.get("menu", [])
    return {
        "run_id": run_id(question["id"], layer, strategy, repeat, size, world),
        "started": started,
        "question_id": question["id"], "repeat": repeat, "persona": persona, "as_of": str(C.AS_OF),
        "condition": {"layer": layer, "strategy": strategy, "size": size, "world": world, "budget": budget},
        "config": config,
        "route": rt,
        "context": route.recall(question.get("required_context", {}).get(layer, []), packed, menu,
                                [c for call in calls for c in call["tool_log"]]),
        "tool_calls": tool_calls, "sql_calls": sql_calls,
        "turns": sum(r.get("num_turns", 0) for r in results), "session_id": session,
        "models_used": models, "helper_models": helpers, "refused": refused, "retried_for": retried, "error": error,
        "usage": usage,
        "cost_usd": {"api_equivalent": round(sum(r.get("total_cost_usd") or 0 for r in results), 4),
                     "routing": rt.get("cost_usd")},
        "latency_ms": {"route": rt.get("latency_ms", 0), "total": sum(c["latency_ms"] for c in calls) + rt.get("latency_ms", 0)},
        "cached": all(c.get("cached") for c in calls),
        "answer": ans,
    }


def _log_path(key_parts: dict, prompt_text: str) -> Path:
    key = claude.sha({"log": key_parts, "prompt": prompt_text})
    return claude.CACHE / "tool_logs" / key[:2] / f"{key}.json"


def _store_log(key_parts: dict, prompt_text: str, log: list[dict]) -> None:
    p = _log_path(key_parts, prompt_text)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(log))


def _load_log(key_parts: dict, prompt_text: str) -> list[dict]:
    p = _log_path(key_parts, prompt_text)
    return json.loads(p.read_text()) if p.exists() else []
