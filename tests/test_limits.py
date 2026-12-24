"""A usage limit must stop the runner and never be stored as an answer. On 23 Dec it was: Claude Code said "You've hit
your 5-hour limit", the check only knew other wordings, and 59 test runs were recorded as failed."""

import json

import pytest

from cw.analyst import claude

SEEN = {"type": "result", "subtype": "success", "is_error": True, "api_error_status": 429,
        "result": "You've hit your 5-hour limit \u00b7 resets 11:30pm (America/Vancouver)"}


def call(tmp_path, monkeypatch, result: dict):
    stub = tmp_path / "claude"
    stub.write_text("#!/bin/sh\ncat <<'EOF'\n" + json.dumps(result) + "\nEOF\n")
    stub.chmod(0o755)
    monkeypatch.setenv("CW_CLAUDE_BIN", str(stub))
    monkeypatch.delenv("REPLAY", raising=False)
    monkeypatch.setattr(claude, "CACHE", tmp_path / "cache")
    return claude.call(args=[], prompt="q", cwd=tmp_path, key_parts={}, timeout_s=20)


@pytest.mark.parametrize("change", [{}, {"api_error_status": None}, {"result": "Try again later."},
                                    {"api_error_status": None, "result": "You've hit your weekly limit"},
                                    {"api_error_status": None, "result": "Claude usage limit reached."}])
def test_a_usage_limit_stops_the_runner_and_is_not_cached(tmp_path, monkeypatch, change):
    with pytest.raises(claude.UsageLimit):
        call(tmp_path, monkeypatch, SEEN | change)
    assert not (tmp_path / "cache").exists()


def test_other_failures_are_still_recorded(tmp_path, monkeypatch):
    out = call(tmp_path, monkeypatch, {"type": "result", "subtype": "error_max_structured_output_retries", "is_error": True})
    assert out["result"]["is_error"] and len(list((tmp_path / "cache").rglob("*.json"))) == 1
