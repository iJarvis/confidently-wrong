"""End to end with the stand-in CLI: run, grade, then replay from the cache."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def sh(*args, cache, **env):
    e = {**os.environ, "CW_CLAUDE_BIN": str(ROOT / "tests" / "fake_claude"), "CW_CACHE_DIR": str(cache), **env}
    return subprocess.run([sys.executable, "-m", *args], cwd=ROOT, env=e, capture_output=True, text=True, check=True)


def test_run_grade_replay(tmp_path):
    tag = "pytest-pipeline"
    out = ROOT / "eval" / "results" / tag
    for f in ("runs.jsonl", "graded.jsonl", "results.json"):
        (out / f).unlink(missing_ok=True)
    qs = "q.mrr_end_nov,q.nps_q3,q.revenue_last_month"
    sh("cw.bench.run", "--tag", tag, "--repeats", "1", "--questions", qs, cache=tmp_path)
    sh("cw.bench.grade", "--tag", tag, cache=tmp_path)
    first = [json.loads(line) for line in (out / "graded.jsonl").read_text().splitlines()]
    assert len(first) == 6
    outcomes = {r["run_id"]: r["grade"]["outcome"] for r in first}
    assert outcomes["q.nps_q3-raw-none-r1"] == "right_call"
    assert outcomes["q.mrr_end_nov-modeled-everything-r1"] == "confidently_wrong"
    runs = [json.loads(line) for line in (out / "runs.jsonl").read_text().splitlines()]
    assert all(r["error"] is None for r in runs)  # the small helper-model call is not an error
    assert all(r["helper_models"]["claude-haiku-5-5"]["output"] == 15 for r in runs)
    (out / "runs.jsonl").unlink()
    sh("cw.bench.run", "--tag", tag, "--repeats", "1", "--questions", qs, cache=tmp_path, REPLAY="1")
    sh("cw.bench.grade", "--tag", tag, cache=tmp_path, REPLAY="1")
    again = {json.loads(line)["run_id"]: json.loads(line)["grade"]["outcome"] for line in (out / "graded.jsonl").read_text().splitlines()}
    assert again == outcomes
    shutil.rmtree(out)
