"""Measure real token counts for the answer prompts.

index.tokens() guesses 4 characters a token, and that runs low for this text: table lists and context blocks are
full of names, ids and punctuation. This sends each prompt file through Claude Code with a one-line question and reads
the input tokens from its usage. The prompt, including Claude Code's small fixed overhead, is the measured count; the
context's size is the difference between a setup's count and raw-none's. Results go to eval/prompt_tokens.json,
which the results page reads. Each call costs a fraction of a cent on Haiku.

    uv run python -m cw.analyst.measure
"""

from __future__ import annotations

import datetime as dt
import json
import subprocess

from cw.analyst import claude, prompt

OUT = claude.ROOT / "eval" / "prompt_tokens.json"
MODEL = "claude-haiku-5-5"
SETUPS = [("raw", "none"), ("modeled", "everything")]


def count(path) -> int:
    cmd = [claude.binary(), "-p", "--model", MODEL, "--effort", "low", "--system-prompt-file", str(path),
           "--tools", "", "--setting-sources", "project", "--output-format", "json", "Reply with OK."]
    proc = subprocess.run(cmd, cwd=claude.ROOT, env=claude.clean_env(), stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, timeout=300)
    u = claude.parse_stdout(proc.stdout)["usage"]
    return u["input_tokens"] + u["cache_creation_input_tokens"] + u["cache_read_input_tokens"]


def main() -> None:
    rows = {}
    for layer, strategy in SETUPS:
        for persona in prompt.personas():
            path, _ = prompt.render(layer, strategy, persona)
            text = path.read_text()
            n = count(path)
            rows[f"{layer}-{strategy}-{persona}"] = {"tokens": n, "chars": len(text), "estimate": round(len(text) / 4)}
            print(f"{layer}-{strategy}-{persona}: {n:,} tokens ({len(text) / n:.2f} characters a token), "
                  f"estimate {round(len(text) / 4):,}")
    out = {"measured": dt.date.today().isoformat(), "model": MODEL, "harness": claude.version(),
           "how": "input plus cache tokens Claude Code reports for 'Reply with OK.' with each prompt file and no tools",
           "prompts": rows}
    OUT.write_text(json.dumps(out, indent=1) + "\n")
    print(f"wrote {OUT.relative_to(claude.ROOT)}")


if __name__ == "__main__":
    main()
