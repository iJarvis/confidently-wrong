# Confidently wrong

An AI analyst on messy data gives confident, wrong answers. This repo measures how often, and what fixes it.

It simulates a made-up company, Shiftnook (a team-scheduling app), with data problems planted on purpose and the true answer to every question known from the simulation. The same model (Claude Opus 5.5) then answers the same questions on the raw exports with no context, and on a dbt-modeled layer with its documentation, issue register and company docs. Every answer is graded against the answer key.

**Status: M1 has run, on harder traps.** 20 dev questions × 2 setups × 3 repeats on Claude Code 2.1.341 (Opus 5.5), graded in `eval/results/m1b-dev/`. The first run, on easier traps, is in `eval/results/m1-dev/`.

What context bought, in the same 120 runs:

| | Raw data, no context | Modeled data with its context | Difference (95% interval) |
|---|---|---|---|
| Right, or asked or declined when it should | 68% | 90% | +22 pts (−5 to +47): not yet clear |
| Confidently wrong | 10% | 0% | −10 pts (−25 to 0): not yet clear |
| Cost per question (API-equivalent, est.) | $0.090 | $0.053 | −41% (−51% to −27%) |
| Cost per right answer | $0.131 | $0.058 | −55% (−73% to −25%) |
| SQL queries per question | 5.4 | 1.8 | −67% (−74% to −59%) |
| Median time | 34 s | 17 s | −49% (−56% to −24%) |

**How sure:** the sample is the 20 questions, not the 120 runs, because the 3 repeats of a question got the same outcome in 39 of 40 cases. The intervals resample whole questions, keeping a question's repeats and both setups together. The savings in cost and time are clear. The accuracy gains point the same way but aren't conclusive yet. Right answers improved on 7 questions, got worse on 2 and stayed the same on 11 (p = 0.18). The confidently wrong difference rests on 2 questions (p = 0.50). Settling them would take about 60 and 72 questions. Treated as 60 independent runs per setup, both would have looked settled. Details are in [METHOD.md](METHOD.md#how-sure) and `eval/results/m1b-dev/stats.json`.

How:
- **It knew about a delay no row shows.** App Store and Google Play renewals reach the warehouse up to a week late. On raw data every answer about paying subscribers came in 3.6% low, with caveats about other things: those 6 runs are all of raw's confidently wrong answers. With context the issue register named the delay and the modeled table allows for it.
- **It used the agreed definitions.** Questions with two plausible metrics went from 0 of 9 right to 9 of 9. Raw stopped to ask what a metric meant 7 times on plain lookups; with context, never.
- **It did half the work.** Most of the cost is what the analyst writes, which costs about 100 times as much per token as re-reading cached context. Context adds 6.6K tokens to the prompt (about $0.002 a question to re-read) and the analyst writes 1,342 fewer tokens (saving $0.027).
- **Where it made things worse:** with governed metrics in context it stopped asking on ambiguous questions ("What was revenue last month?" could be MRR or net revenue), 9 of 9 right on raw against 3 of 9.
- **Where it didn't matter:** on why-questions raw data named the cause in 12 of 12 runs, the same as with context.

A wrong answer only counts as flagged if it warned about what makes it wrong: a second judge pass checks each error against the answer's caveats. Under the looser rule used before 21 Dec, where a caveat about any issue bearing on the question counted, both setups were 0% confidently wrong.

**Not yet checked:** the judge is the same model family as the analyst. A check of its grades against at least 60 runs graded by hand is still to do. Every answer and its grade is on the results page.

## Run it

Needs Python 3.12 and [uv](https://docs.astral.sh/uv/). Live runs also need [Claude Code](https://docs.anthropic.com/claude-code) logged in with a Claude subscription. The analyst and the judge run through `claude -p`, so there's no API bill. Costs are reported as API-equivalent estimates.

```bash
uv sync
uv run python -m cw.tasks build check     # simulate, build dbt, index; check models against the truth; tests
uv run python -m cw.tasks dayone          # one-time checks of the Claude Code setup
uv run python -m cw.tasks smoke           # 10 questions, both setups, 1 repeat
TAG=m1b-dev uv run python -m cw.tasks eval site
REPLAY=1 TAG=m1b-dev uv run python -m cw.tasks eval   # rebuild published results from eval/cache, no Claude needed
uv run python -m cw.bench.stats --tag m1b-dev        # intervals and tests only, from graded.jsonl
```

`make <task>` does the same where `make` works. `CW_CLAUDE_BIN` points at the Claude Code binary if it isn't on your PATH.

## Layout

| Path | What |
|---|---|
| `cw/generator/` | The simulation: raw warehouse, answer key (`truth/`), company docs, business events |
| `dbt/` | The modeled layer: staging, marts, semantic models and metrics with `meta.context` |
| `context/` | Hand-written context: issue register, owners, personas, topics |
| `cw/analyst/` | Layer files, context index, prompts, the SQL tool server, the `claude -p` runner |
| `cw/bench/` | Questions, runner, judge and grading, paired statistics, reference checks, day-one checks |
| `eval/questions/` | Question files; gold values point at keys in `truth/answers.yml` |
| `eval/results/<tag>/` | `runs.jsonl` (answers), `graded.jsonl`, `results.json`, `stats.json` |
| `site/` | The results page, built by `cw/site.py` |

How it works, what changed after seeing results, and the limits: [METHOD.md](METHOD.md).

## License

MIT. See [LICENSE](LICENSE).
