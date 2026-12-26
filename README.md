# Confidently wrong

An AI analyst on messy data gives confident, wrong answers. This repo measures how often, and what fixes it.

It simulates a made-up company, Shiftnook (a team-scheduling app), with data problems planted on purpose and the true answer to every question known from the simulation. The same model (Claude Opus 5.5) then answers the same questions on the raw exports with no context, and on a dbt-modeled layer with its documentation, issue register and company docs. Every answer is graded against the answer key. A second test, the model screen, keeps the context and swaps in cheaper models and effort levels. A third grows the context until it no longer fits in the prompt, and compares ways of finding the part each question needs.

**Status: three tests have run.** They cover what context buys, whether it takes the biggest model, and what to do when the context doesn't fit in the prompt. The first used 20 dev questions × 2 setups × 3 repeats on Claude Code 2.1.341 (Opus 5.5), graded in `eval/results/m1b-dev/`. An earlier run of that test, on easier traps, is in `eval/results/m1-dev/`.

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
- **It did half the work.** Most of the cost is what the analyst writes, which costs about 100 times as much per token as re-reading cached context. Context adds about 10K tokens to the prompt (about $0.002 a question to re-read) and the analyst writes 1,342 fewer tokens (saving $0.027).
- **Where it made things worse:** with governed metrics in context it stopped asking on ambiguous questions ("What was revenue last month?" could be MRR or net revenue), 9 of 9 right on raw against 3 of 9.
- **Where it didn't matter:** on why-questions raw data named the cause in 12 of 12 runs, the same as with context.

A wrong answer only counts as flagged if it warned about what makes it wrong: a second judge pass checks each error against the answer's caveats. Under the looser rule used before 21 Dec, where a caveat about any issue bearing on the question counted, both setups were 0% confidently wrong.

**Not yet checked:** the judge is the same model family as the analyst. A check of its grades against at least 60 runs graded by hand is still to do. Every answer and its grade is on the results page.

## Does it need the biggest model?

Once the analyst had its context, the smallest model did as well. Four other setups answered the same 20 questions with context, 3 times each, graded by the same judge (Opus 5.5 at medium effort). A usable answer is a right answer, or a question back or a decline when that was the right move. Cost per usable answer counts every run, wrong ones included.

| Answer model, with context | Usable answers | Confidently wrong | Cost per usable answer (est.) | Median / p95 time | A month at 10,000 questions (est.) | Against the bar set in advance |
|---|---|---|---|---|---|---|
| Opus 5.5, medium effort (baseline) | 90% | 0% | $0.058 | 17 s / 25 s | $526 | Baseline |
| Opus 5.5, low effort | 90% | 0% | $0.046 | 13 s / 18 s | $410 | Passes (tied on all 20) |
| Opus 5.5, high effort | 90% | 0% | $0.062 | 19 s / 30 s | $555 | Passes (tied on all 20) |
| Sonnet 5.5, medium effort | 88% | 2% | $0.024 | 9 s / 14 s | $216 | Not yet clear |
| Haiku 5.5, medium effort | 90% | 0% | $0.0025 | 11 s / 22 s | $22 | Passes (tied on all 20) |

- **Haiku 5.5 matched Opus 5.5 on every question in every run.** It was usable on the same 18 questions and wrong but flagged on the same 2. Each usable answer cost 96% less (−96% to −95%), and the median answer took 11 s instead of 17 s. From Opus on raw data with no context ($0.131) to Haiku with context ($0.0025), a usable answer got more than 50 times cheaper.
- **Effort didn't change the answers.** Opus at high effort gave the same answers 8% slower (+2% to +23%). At low effort it was 28% faster (−32% to −19%), and 22% cheaper, which isn't clear yet (−40% to +2%).
- **Without context, Haiku did clearly worse.** On raw data it gave 52% usable answers and 17% confidently wrong, against 90% and 0% with context: +38 points (+13 to +62) and −17 points (−33 to −3). Its 3 repeats agreed on 11 of 20 questions, against 20 of 20 with context. Against Opus 5.5 on raw data (68% usable) it was 17 points lower, which isn't clear (−37 to +3). The plan, committed before the run, is `eval/screens/m2-haiku-raw.yml`.
- **Sonnet 5.5 slipped once.** In one run of the Canada question it said 346 signups where the answer key says 314, with no warning. That puts the top of its confidently wrong interval on the 5-point bar, so it doesn't pass yet.

**How sure:** the bar, written down before the runs, was no more than 10 points fewer usable answers and no more than 5 points more confidently wrong, on the same paired intervals as above. A tie on every question makes that interval 0 to 0, which overstates certainty. An exact bound, added after seeing the results, says a setup that was worse on none of 20 questions could still be worse on up to 17% of questions like these. So the tie is strong evidence, not proof at the 10-point bar. About 36 questions with no misses would settle it. These are also the questions the context was written for.

**The limit of this test:** Shiftnook's context is about 10K tokens, so all of it fits in the prompt. The next section grows it until it doesn't. The plan is `eval/screens/m2-models.yml`, the results are `eval/screens/m2-models.json`, and the details are in [METHOD.md](METHOD.md#model-screen).

## What if the context doesn't fit?

A real company's context is far bigger than a prompt. This test grew Shiftnook's from 55 items to 1,294 and then 12,820, about 3.4 million tokens (est.), and compared ways of finding the part each question needs. The 60 questions were frozen, and the plan was [pushed before any run](eval/prereg.md). Every row uses modeled data, so "no context" here isn't the raw-data setup above.

| Setup and size | Usable answers | Confidently wrong | Cost per usable answer (est.) | Needed items that reached the model |
|---|---|---|---|---|
| Haiku, no context, small | 80% | 8% | $0.0036 | 0% |
| Haiku, everything in the prompt, small | 85% | 7% | $0.0029 | 86% |
| Haiku, everything in the prompt, medium | 95% | 0% | $0.071 | 100% |
| Haiku, Search, medium | 95% | 2% | $0.0071 | 78% |
| Haiku, looks it up, medium | 95% | 2% | $0.0041 | 67% |
| Haiku, with Haiku's picks, medium | 92% | 2% | $0.0060 | 93% |
| Haiku, Search, large | 93% | 5% | $0.0073 | 69% |
| Haiku, looks it up, large | 95% | 3% | $0.0040 | 60% |
| Haiku, with Haiku's picks, large | 97% | 2% | $0.058 | 94% |
| Opus, everything in the prompt, medium | 98% | 0% | $0.238 | 100% |
| Opus, Search, large | 95% | 2% | $0.233 | 71% |
| Opus, looks it up, large | 97% | 0% | $0.096 | 70% |

- **The small model can find its own context.** Looking things up among 12,820 items, Haiku gave 95% usable answers at $0.0040 each. It's the only comparison that passed the bar set in advance: against everything in the prompt at small size, it had to stay within 10 points on usable answers and 5 on confidently wrong ones. It passes on the 46 questions whose facts both sizes have, too. The exact bound on confidently wrong is 6%, a little over that 5-point margin.
- **At medium size, finding it cost 90% to 94% less than sending everything.** Whether it's as safe is inconclusive. Search and lookup tied with everything on usable answers. The confidently wrong interval had to stay below 5 points and landed exactly on 5, because of one question. Haiku's picks also missed the usable margin.
- **Opus was about 2 points ahead of Haiku at large size, which isn't clear,** and cost 24 to 32 times as much.
- **Confident errors came with missing items.** When everything a question needed reached the model, 0 of 286 answers were confidently wrong. When something was missing, 10 of 191 were.
- **One release note decided a question.** A new iOS version logged dates wrongly, and only its release note said so. The 4 setups that read it gave the true 13,875 weekly actives. The other 8 said 10,667, with no warning. Two of those are at small size, which doesn't have the note.

Verdicts, intervals and limits are in [METHOD.md](METHOD.md#finding-the-context-the-test-set). The analysis is `eval/test/analysis.json`.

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
MODEL=claude-haiku-5-5 EFFORT=medium CONDITIONS=modeled-everything TAG=m2-haiku-medium uv run python -m cw.tasks eval
uv run python -m cw.bench.screen m2-models          # the model screen against the baseline, from graded.jsonl
uv run python -m cw.bench.prereg                    # the pre-registered analysis of the test set, from graded.jsonl
uv run python -m cw.bench.handcheck sheet           # draw the hand check's blind sheet and its page, in build/handcheck/
```

`make <task>` does the same where `make` works. `CW_CLAUDE_BIN` points at the Claude Code binary if it isn't on your PATH.

## Layout

| Path | What |
|---|---|
| `cw/generator/` | The simulation: raw warehouse, answer key (`truth/`), company docs, business events |
| `dbt/` | The modeled layer: staging, marts, semantic models and metrics with `meta.context` |
| `context/` | Hand-written context: issue register, owners, personas, topics |
| `cw/analyst/` | Layer files, context index, prompts, the SQL tool server, the `claude -p` runner |
| `cw/bench/` | Questions, runner, judge and grading, paired statistics, the model screen, reference checks, day-one checks |
| `eval/questions/` | Question files; gold values point at keys in `truth/answers.yml` |
| `eval/results/<tag>/` | `runs.jsonl` (answers), `graded.jsonl`, `results.json`, `stats.json` |
| `eval/screens/` | The model screen: its plan (`m2-models.yml`) and results (`m2-models.json`) |
| `eval/prereg.md`, `eval/test/` | The test set's pre-registration and its analysis |
| `eval/handcheck/` | The hand check of the judge: its plan, and the blind sheet to grade |
| `site/` | The results page, built by `cw/site.py` |

How it works, what changed after seeing results, and the limits: [METHOD.md](METHOD.md).

## License

MIT. See [LICENSE](LICENSE).
