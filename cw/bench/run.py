"""Run the answer side of the eval. Resumable: finished runs are skipped.

  python -m cw.bench.run --tag m1-dev --repeats 3
  REPLAY=1 python -m cw.bench.run --tag m1-dev --repeats 3   # from eval/cache, no Claude Code needed
  python -m cw.bench.run --tag x --split test --conditions modeled-search-large,modeled-lookup-large

A condition is layer-strategy, or layer-strategy-size for the medium and large companies (docs/13). The test
split runs on the v2 world; --world overrides.
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from cw.analyst import answer, claude, route
from cw.analyst.index import SIZE
from cw.bench import questions as Q

ROOT = Path(__file__).resolve().parents[2]
CONDITIONS = {"raw-none": ("raw", "none"), "modeled-everything": ("modeled", "everything")}
SIZES = ("small", "medium", "large")


def condition(name: str) -> tuple[str, str, str]:
    """'modeled-search-large' -> (modeled, search, large). The size defaults to small."""
    parts = name.split("-")
    layer, strategy, size = (parts + [SIZE])[:3]
    if len(parts) not in (2, 3) or layer not in ("raw", "modeled") or strategy not in route.STRATEGIES or size not in SIZES:
        raise SystemExit(f"unknown condition {name}: use layer-strategy or layer-strategy-size")
    return layer, strategy, size


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True)
    ap.add_argument("--split", default="dev")
    ap.add_argument("--conditions", default=",".join(CONDITIONS))
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--concurrency", type=int, default=3)
    ap.add_argument("--questions", default="", help="comma-separated ids; default all")
    ap.add_argument("--limit", type=int, default=0, help="only the first N questions")
    ap.add_argument("--model", default=None, help="answer model; default from config/models.yml")
    ap.add_argument("--effort", default=None, help="answer effort; default from config/models.yml")
    ap.add_argument("--prompt", default="v1", help="answer prompt version: v1, or v2 with the ask rule")
    ap.add_argument("--world", default=None, help="v1 (today's warehouse) or v2; default from the split")
    a = ap.parse_args()
    world = a.world or Q.DEFAULT_WORLD.get(a.split, "v1")
    conds = [condition(c) for c in a.conditions.split(",")]

    qs = Q.load(a.split, world)
    if a.questions:
        wanted = set(a.questions.split(","))
        qs = [q for q in qs if q["id"] in wanted]
    if a.limit:
        qs = qs[: a.limit]
    out = ROOT / "eval" / "results" / a.tag
    out.mkdir(parents=True, exist_ok=True)
    runs_path = out / "runs.jsonl"
    done = {}
    if runs_path.exists():
        for line in runs_path.read_text().splitlines():
            r = json.loads(line)
            done[r["run_id"]] = r

    cfg = {"model": a.model or claude.CONFIG["answer"]["model"], "effort": a.effort or claude.CONFIG["answer"]["effort"],
           "prompt": a.prompt}
    mixed = ({(r["config"]["answer_model"], r["config"]["effort"], r["config"].get("prompt", "v1")) for r in done.values()}
             - {(cfg["model"], cfg["effort"], cfg["prompt"])})
    if mixed:
        print(f"refusing to mix answer configs in one tag: have {mixed}, running {cfg}", file=sys.stderr)
        return 2

    harness = claude.version()
    if not claude.replay():
        seen = {r["config"]["harness"] for r in done.values()} - {harness}
        if seen:
            print(f"refusing to mix Claude Code versions in one tag: have {seen}, running {harness}", file=sys.stderr)
            return 2

    todo = []
    for q in qs:
        for layer, strategy, size in conds:
            for r in range(1, a.repeats + 1):
                if answer.run_id(q["id"], layer, strategy, r, size, world) not in done:
                    todo.append((q, layer, strategy, size, r))
    print(f"{len(done)} runs already in {runs_path.relative_to(ROOT)}, {len(todo)} to go "
          f"({cfg['model']} at {cfg['effort']}, prompt {cfg['prompt']}, {harness})")

    lock = threading.Lock()
    stop = threading.Event()

    def one(job):
        if stop.is_set():
            return None
        q, layer, strategy, size, r = job
        trace = answer.run(q, layer, strategy, r, harness=harness, model=cfg, size=size, world=world)
        with lock, runs_path.open("a") as f:
            f.write(json.dumps(trace) + "\n")
        return trace

    n = 0
    with ThreadPoolExecutor(a.concurrency) as pool:
        futures = [pool.submit(one, j) for j in todo]
        for fut in as_completed(futures):
            try:
                t = fut.result()
            except (claude.UsageLimit, claude.NotLoggedIn, claude.NotCached) as e:
                if not stop.is_set():
                    print(f"stopping: {type(e).__name__}: {e}", file=sys.stderr)
                stop.set()
                continue
            if t:
                n += 1
                status = t["error"] or (t["answer"] or {}).get("status")
                rc = t["context"]["recall"]
                print(f"[{n}/{len(todo)}] {t['run_id']}: {status}, {t['sql_calls']} sql, "
                      + (f"recall {rc:.0%}, " if rc is not None else "")
                      + f"${t['cost_usd']['api_equivalent'] + (t['cost_usd']['routing'] or 0):.2f} est."
                      + (" (cached)" if t["cached"] else ""), flush=True)
    if stop.is_set():
        print("Rerun the same command to resume where it stopped.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
