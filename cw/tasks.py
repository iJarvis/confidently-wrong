"""Project tasks. The Makefile wraps these; on a machine without make, run them directly:

  uv run python -m cw.tasks build check
  TAG=m1b-dev REPEATS=3 uv run python -m cw.tasks eval site
  REPLAY=1 uv run python -m cw.tasks eval

Variables come from the environment: TAG (default m1b-dev), REPEATS (3), REPLAY (unset = live), and for
model screens and prompt trials MODEL, EFFORT, PROMPT and CONDITIONS (default: the pinned answer model, both setups).
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = [sys.executable, "-m"]
SMOKE = ("q.wau_last_week,q.mrr_end_nov,q.net_revenue_by_plan_nov,q.mobile_churn_oct,q.paying_subscribers_now,"
         "q.revenue_last_month,q.nps_q3,q.ca_trial_drop,q.wau_jump_sep,q.mobile_churn_low")


def tasks() -> dict[str, list[list[str]]]:
    tag, reps = os.environ.get("TAG", "m1b-dev"), os.environ.get("REPEATS", "3")
    pick = [f"--{k.lower()}={os.environ[k]}" for k in ("MODEL", "EFFORT", "CONDITIONS", "PROMPT") if os.environ.get(k)]
    dbt = str(Path(sys.executable).parent / "dbt")
    return {
        "data": [PY + ["cw.generator"]],
        "dbt": [[dbt, "build", "--profiles-dir", ".", "--project-dir", ".", "--quiet"]],
        "layers": [PY + ["cw.analyst.layers"]],
        "index": [PY + ["cw.analyst.index"], PY + ["cw.analyst.prompt"]],
        "check": [PY + ["cw.bench.reference"], PY + ["pytest", "-q"]],
        "eval": [PY + ["cw.bench.run", "--tag", tag, "--repeats", reps, *pick], PY + ["cw.bench.grade", "--tag", tag],
                 PY + ["cw.bench.stats", "--tag", tag]],
        "grade": [PY + ["cw.bench.grade", "--tag", tag], PY + ["cw.bench.stats", "--tag", tag]],
        "smoke": [PY + ["cw.bench.run", "--tag", "smoke", "--repeats", "1", "--questions", SMOKE],
                  PY + ["cw.bench.grade", "--tag", "smoke"]],
        "dayone": [PY + ["cw.bench.dayone"]],
        "site": [PY + ["cw.site", "--tag", tag]],
    }


GROUPS = {"build": ["data", "dbt", "layers", "index"], "test": ["check"]}


def main(names: list[str]) -> int:
    t = tasks()
    unknown = [n for n in names if n not in t and n not in GROUPS]
    if not names or unknown:
        print(f"usage: python -m cw.tasks <{'|'.join([*GROUPS, *t])}> ...", file=sys.stderr)
        return 2
    for name in names:
        for step in GROUPS.get(name, [name]):
            for cmd in t[step]:
                cwd = ROOT / "dbt" if step == "dbt" else ROOT
                print(f"[{step}] {' '.join(cmd[1:] if cmd[0] == sys.executable else cmd)}", flush=True)
                if subprocess.run(cmd, cwd=cwd).returncode:
                    return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
