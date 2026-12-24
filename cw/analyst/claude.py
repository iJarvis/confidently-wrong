"""Run Claude Code headless (`claude -p`) on the Claude subscription, with a response cache.

Every Claude call in the project goes through `call()`. The cache key is a hash of everything that
shapes the request (args, system prompt text, schema, input, repeat number, data hash), never temp
paths. With REPLAY=1 the cache answers and Claude Code isn't needed.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import signal
import subprocess
import time
from pathlib import Path

import functools

import yaml

ROOT = Path(__file__).resolve().parents[2]
CACHE = Path(os.environ.get("CW_CACHE_DIR") or ROOT / "eval" / "cache")
CONFIG = yaml.safe_load((ROOT / "config" / "models.yml").read_text())

# Variables that would point a child run at the desktop app's session, a proxy, or an API key
# instead of the subscription login.
STRIP = ("CLAUDECODE", "ANTHROPIC_BASE_URL", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_MODEL",
         "ANTHROPIC_SMALL_FAST_MODEL", "ANTHROPIC_DEFAULT_OPUS_MODEL", "ANTHROPIC_DEFAULT_HAIKU_MODEL")
KEEP = ("CLAUDE_CODE_OAUTH_TOKEN",)


class NotLoggedIn(RuntimeError):
    pass


class UsageLimit(RuntimeError):
    pass


class NotCached(RuntimeError):
    pass


def replay() -> bool:
    return os.environ.get("REPLAY", "") not in ("", "0")


def binary() -> str:
    return os.environ.get("CW_CLAUDE_BIN") or CONFIG.get("claude_bin", "claude")


@functools.cache
def version() -> str:
    if replay():
        return "replay"
    out = subprocess.run([binary(), "--version"], capture_output=True, text=True, env=clean_env(), timeout=60)
    m = re.search(r"\d+\.\d+\.\d+", out.stdout)
    return f"claude-code@{m.group(0) if m else out.stdout.strip()}"


def clean_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items()
           if k not in STRIP and (not k.startswith("CLAUDE_CODE_") or k in KEEP)}
    env["DISABLE_AUTOUPDATER"] = "1"
    return env


def sha(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()


def parse_stdout(stdout: str) -> dict:
    data = json.loads(stdout)
    if isinstance(data, list):  # stream or verbose output: keep the final result event
        data = next(d for d in reversed(data) if d.get("type") == "result")
    return data


def structured(result: dict) -> dict | None:
    """The schema-checked answer. Claude Code returns it as structured_output; fall back to the text."""
    for key in ("structured_output", "structuredOutput"):
        if isinstance(result.get(key), dict):
            return result[key]
    text = (result.get("result") or "").strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        val = json.loads(text)
        return val if isinstance(val, dict) else None
    except json.JSONDecodeError:
        return None


def classify_failure(result: dict | None, stderr: str) -> None:
    text = " ".join(str(x) for x in [stderr, (result or {}).get("result"), (result or {}).get("api_error")]).lower()
    if "not logged in" in text or "/login" in text or "invalid api key" in text:
        raise NotLoggedIn("Claude Code isn't logged in. Run `claude` once and /login with your subscription.")
    # Claude Code words this several ways. "You've hit your 5-hour limit" came with status 429.
    limited = "usage limit" in text or "rate limit" in text or "limit reached" in text or re.search(r"hit your .{0,40}limit", text)
    if (result or {}).get("api_error_status") == 429 or (limited and "sql call limit" not in text):
        raise UsageLimit(text.strip()[:300])


def call(*, args: list[str], prompt: str, cwd: Path, key_parts: dict, timeout_s: int, resume_of: str | None = None,
         tag: str = "answer") -> dict:
    """One `claude -p` call. Returns {"result": <json result>, "stderr": str, "latency_ms": int, "timed_out": bool}.

    `args` are the flags after `-p <prompt>`, `key_parts` what the cache key covers. A resume call
    passes the session it resumes; it is cached under the original key plus its prompt.
    """
    key = sha({"tag": tag, "args": key_parts, "prompt": prompt, "resume": bool(resume_of)})
    path = CACHE / tag / key[:2] / f"{key}.json"
    if path.exists():
        return json.loads(path.read_text()) | {"cached": True}
    if replay():
        raise NotCached(f"{tag} response not in cache ({key[:12]})")
    cmd = [binary(), "-p", prompt, *args] + (["--resume", resume_of] if resume_of else [])
    t0 = time.perf_counter()
    proc = subprocess.Popen(cmd, cwd=cwd, env=clean_env(), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, start_new_session=True)
    timed_out = False
    try:
        stdout, stderr = proc.communicate(timeout=timeout_s)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        stdout, stderr = proc.communicate()
        timed_out = True
    latency = round((time.perf_counter() - t0) * 1000)
    result = None
    if stdout.strip():
        try:
            result = parse_stdout(stdout)
        except (json.JSONDecodeError, StopIteration):
            result = {"is_error": True, "result": stdout[-2000:]}
    if not timed_out and (result is None or result.get("is_error")):
        classify_failure(result, stderr)
    out = {"result": result, "stderr": stderr[-2000:], "latency_ms": latency, "timed_out": timed_out, "harness": version()}
    # Errors other than login and usage limits are part of the experiment, so they are cached too.
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out))
    return out | {"cached": False}


def usage_of(result: dict | None) -> dict:
    u = (result or {}).get("usage") or {}
    return {"input": u.get("input_tokens", 0), "cache_write": u.get("cache_creation_input_tokens", 0),
            "cache_read": u.get("cache_read_input_tokens", 0), "output": u.get("output_tokens", 0)}


def add_usage(a: dict, b: dict) -> dict:
    return {k: a.get(k, 0) + b.get(k, 0) for k in set(a) | set(b)}
