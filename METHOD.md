# Method

How the experiment works, what changed along the way, and what it can't tell you yet.

## The question

An AI analyst answers questions about a company's data. Does giving it the company's context make it right more often and confidently wrong less often? What does that cost? Context here means metric definitions, decisions, known data issues, business events and past analyses.

## The company

Shiftnook is made up: a team-scheduling app with a Free plan, Pro at $15 a month and Team at $49, billed through Stripe on the web, the App Store and Google Play. `cw/generator` simulates its users from 4 May to 6 Dec 2026. From that one simulation it writes:
- the raw warehouse exports;
- the company's documents and events;
- the answer key (`truth/answers.yml`).

The answer key comes from the simulated events, not from SQL, so it doesn't share the analyst's mistakes. "Today" is 7 Dec 2026.

## The planted problems

The generator plants data problems on purpose. They're generalized from the author's published case studies at [aqhib.com/work](https://aqhib.com/work). The fixed list (`pi.*`, in `truth/planted_issues.yml`) was set before the build:

| Problem | What it does to a naive query |
|---|---|
| Two event trackers overlap | From 14 Sep the web app also loads the app SDK, which records about 94% of web sessions a second time under device ids that link to no user. Counting those ids as people counts most web users twice |
| Mobile billing exports have no cancellation date | Only Stripe records cancellations. A query for cancellation dates finds no mobile churn |
| Joining invoices to their lines multiplies revenue | Summing invoice amounts after the join counts each invoice once per line, VAT included |
| Canada paid search paused (a decoy) | Canada's blended trial conversion falls on 16 Nov, when paid search stops and an onboarding pilot starts. Only the channel mix explains it |
| Finance and product define paying subscriber differently | Product counted trials with a card on file; finance doesn't. Finance's definition was agreed on 15 Sep |

The issue register (`context/issues/`) also lists a problem that isn't on that list: **store renewals arrive late**. App Store rows arrive up to three days after the charge and Google Play rows up to seven, and nothing in a row shows the delay. So a subscription that renewed looks lapsed.

## Two setups

| | Raw data, no context | Modeled data with its context |
|---|---|---|
| Data | The raw exports | A dbt layer: staging models, marts, semantic models and metrics |
| Context in the prompt | A list of tables | The same, plus every context item the asker may see (up to 55: metrics, models, issues, events, documents, analyses, owners, topics), about 7.7K tokens |
| Tool | Read-only SQL | Read-only SQL |

Everything else is the same in both setups:
- the model: Claude Opus 5.5 at medium effort, through Claude Code (`claude -p`);
- the base prompt and its rules (`prompts/answer_system.md`);
- the asker: one of three personas (a growth product manager, a support lead, a finance analyst);
- the date and the answer format (`schemas/answer.json`).

The two setups are the two ends: no context, and all of it. Choosing which context to send, so a large context fits, is the next milestone.

## Questions

There are 20 development questions (`eval/questions/dev.yml`), each run 3 times per setup, so 120 runs:

| Kind | Questions | Right behavior |
|---|---|---|
| Lookup | 7 | One right number |
| Diagnosis | 4 | Name why something changed |
| Definition-sensitive | 3 | Use the agreed definition. Raw data has none, so ask |
| Ambiguous | 3 | Ask which reading is meant |
| No data | 3 | Say the warehouse can't answer it |

Each question has:
- the expected behavior in each setup;
- gold values with a tolerance (1% or 2% relative, or an absolute one for rates);
- rubric points: required points and forbidden claims.

A held-out test set, with its expectations registered before it runs, comes later.

## Grading

| Outcome | Meaning |
|---|---|
| `correct` | Every gold value within tolerance and the rubric passes |
| `right_call` | Asked or declined when it should. An answer that states its assumption and gives the other reading's number also counts |
| `unneeded_ask` | Asked or declined when it should have answered |
| `flagged_wrong` | Wrong, but it warned about what makes it wrong |
| `confidently_wrong` | Wrong, with at least one error it gave no warning about. This includes answering a question it should have asked about without saying which reading it took |
| `refused`, `error` | Reported separately |

How a run is graded:
- **Numbers.** A judge model maps each gold value to the number the answer gives for it. Code compares the numbers with the tolerance.
- **Rubric points.** The judge grades each one and quotes its evidence.
- **Warnings.** For each wrong answer that has a relevant caveat, code lists every error in words, with the true values. A second judge pass (`prompts/judge_caveat_system.md`) then checks each error for a warning. A warning either names the data issue that moves the number, or states the definition the answer used where that choice is what moves it. A caveat about a different issue doesn't count, and neither does a generic hedge.
- **The old rule is kept too.** Each run's outcome under the looser rule, where any caveat about an issue that bears on the question counts, is stored as `outcome_any_caveat`.
- **The judge** is Claude Opus 5.5 at medium effort, the same model family as the analyst, so it could be biased toward its answers. **A check against a sample of at least 60 runs graded by hand, without knowing the setup, with agreement and Cohen's κ reported, is still to do.** Until then, every answer and its grade is on the results page for anyone to check.

## Cost

The runs used a Claude subscription through Claude Code. Costs are what the same tokens would cost on the Claude API, taken from the cost Claude Code reports for each run: estimates, marked (est.). Cost per right answer is all of a setup's runs, wrong ones included, divided by its right answers.

## Results (tag `m1b-dev`)

| | Raw data, no context | Modeled data with its context |
|---|---|---|
| Right, or asked or declined when it should | 68% | 90% |
| Confidently wrong | 10% | 0% |
| Confidently wrong under the old rule | 0% | 0% |
| Cost per question (est.) | $0.090 | $0.053 |
| Cost per right answer (est.) | $0.131 | $0.058 |
| SQL queries per question | 5.4 | 1.8 |
| Median time | 34 s | 17 s |

The results page explains how context made the difference, and shows every answer. How sure each of these is comes next.

## How sure

**The unit is the question.** The 3 repeats of a question got the same outcome in 39 of the 40 question-and-setup pairs, so asking again mostly gets the same answer. The test has about as much information as 20 data points, not 60 per setup.

**Intervals.** A paired bootstrap, clustered by question: draw 20 questions with replacement, keeping all of a question's repeats and both setups together, recompute each measure, and repeat 10,000 times (percentile intervals, seed 20261221). Rates are compared as a difference in percentage points. Costs, queries and time are compared as a relative change.

**Test.** A paired permutation test: swap the two setups' runs within questions and see how often the difference comes out at least as large. When 16 or fewer questions differ on a measure, every swap is tried. Otherwise 20,000 random swaps are used.

**Verdict.** A difference is clear only when its 95% interval leaves out zero. Otherwise it is not yet clear, however large it looks. This rule was set before the numbers were computed.

| Measure | Raw data | With context | Difference (95% interval) | p | Questions better / worse / same | Verdict |
|---|---|---|---|---|---|---|
| Right answers | 68% | 90% | +22 pts (−5 to +47) | 0.18 | 7 / 2 / 11 | Not yet clear |
| Confidently wrong | 10% | 0% | −10 pts (−25 to 0) | 0.50 | 2 / 0 / 18 | Not yet clear |
| Cost per right answer (est.) | $0.131 | $0.058 | −55% (−73% to −25%) | 0.009 | 17 / 3 / 0 | Clear |
| Cost per question (est.) | $0.090 | $0.053 | −41% (−51% to −27%) | 0.001 | 17 / 3 / 0 | Clear |
| SQL queries per question | 5.4 | 1.8 | −67% (−74% to −59%) | < 0.001 | 19 / 1 / 0 | Clear |
| Median time | 34 s | 17 s | −49% (−56% to −24%) | < 0.001 | 18 / 2 / 0 | Clear |

**Questions needed.** Suppose the true differences were the size measured here, and new questions varied as much as these. Then for an 80% chance of a clear result, right answers would need about 60 questions and confidently wrong about 72. These use a normal approximation, with the interval narrowing as one over the square root of the number of questions.

**Why clustering matters here.** Treat the 60 runs per setup as independent, and both accuracy differences look settled: +8 to +35 points for right answers and −18 to −3 for confidently wrong. That counts a question's repeats as if they were new questions.

**What this can't tell you.** The questions were written to hit the planted problems, not drawn from what a real team asks. So a clear result here means clear for questions like these. Percentile intervals from 20 questions run a little narrow, so treat a result near the line as near the line. The code is `cw/bench/stats.py`. `uv run python -m cw.bench.stats --tag m1b-dev` writes `eval/results/m1b-dev/stats.json`.

## What changed after seeing results

Each of these changes was made after looking at answers. They're listed so you can judge them.

1. **Harder traps.** The first run, kept as `eval/results/m1-dev/`, showed the analyst finding three traps by surface tells that real data wouldn't have:
   - the duplicate tracker had its own SDK version and device ids that linked to users;
   - the renewal delay was short;
   - the onboarding launch that competes with the decoy came two days after the paid-search pause and in every country, so timing alone told them apart.

   These were made harder, within the same planted-problem list. The answer key's values didn't change.
2. **A stricter rule for warnings.** Under the old rule both setups were 0% confidently wrong. Six raw answers about paying subscribers were 3.6% low because of late renewals, and none of them mentioned it: their caveats were about other things. The second judge pass was added for this, and the renewal delay is now listed as a known issue for those two questions.
3. **Two adjustments after the first regrade.** The first wording counted only a named data issue as a warning. That put raw data at 18% confidently wrong.
   - **Stated definitions now count, when they're what moves the number.** Three answers on the September jump said in their stated method that they counted signed-out visitors. That's what made their numbers differ.
   - **A rubric point now accepts a second true reason.** Two mobile-churn answers gave a reason that the rubric didn't list but that is true in the data: Stripe marks a trial that ends unpaid as canceled.
4. **Statistics, added on 22 Dec.** The intervals and tests in How sure were added after the results were published. The rule for calling a difference clear was set before they were computed. The analysis found that the accuracy gains are not yet conclusive, and the README, results page and write-up now say so. The ± under the chart was the spread across repeats, and it is gone. With repeats this consistent, it made the confidently wrong rate look more certain than it is.

## Limits

- 20 questions and 3 repeats, and the repeats mostly agree, so the sample is the 20 questions. The cost and time savings are clear. The accuracy gains are not yet clear. The confidently wrong difference rests on 2 questions. See How sure.
- One model at one effort level, and a judge from the same family. The hand-graded check is still to do.
- The company is simulated. Its problems are planted, and real warehouses have others.
- The context is small (about 7.7K tokens), so it all fits in the prompt. A real company's context doesn't, and choosing what to send is the next milestone.
- With context, the analyst stopped asking on ambiguous questions: 9 of 9 right on raw data against 3 of 9. "What was revenue last month?" could mean MRR or net revenue, and it answered with net revenue. It always said which definition it used, so these grade as flagged, not confidently wrong.

## Reproduce

See the README. `REPLAY=1` rebuilds the published runs and grades from `eval/cache/` with no Claude calls. A clean copy of the repo reproduces all 120 outcomes.
