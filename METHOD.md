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
| Context in the prompt | A list of tables | The same, plus every context item the asker may see (up to 55: metrics, models, issues, events, documents, analyses, owners, topics), 10,154 tokens measured |
| Tool | Read-only SQL | Read-only SQL |

Everything else is the same in both setups:
- the model: Claude Opus 5.5 at medium effort, through Claude Code (`claude -p`);
- the base prompt and its rules (`prompts/answer_system.md`);
- the asker: one of three personas (a growth product manager, a support lead, a finance analyst);
- the date and the answer format (`schemas/answer.json`).

The two setups are the two ends: no context, and all of it. Finding the right part of a context too big to send is tested in [Finding the context](#finding-the-context-the-test-set).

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

The held-out test set of 60 questions, with its expectations registered before it ran, is in [Finding the context](#finding-the-context-the-test-set).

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
- **Figures that aren't final yet.** A question whose data isn't complete, such as conversion for trials that haven't ended, can also accept the figure so far when the answer says it isn't final. The rubric says what the answer has to say, and a stated figure still has to be right. One test question uses this.
- **Warnings.** For each wrong answer that has a relevant caveat, code lists every error in words, with the true values. A second judge pass (`prompts/judge_caveat_system.md`) then checks each error for a warning. A warning either names the data issue that moves the number, or states the definition the answer used where that choice is what moves it. A caveat about a different issue doesn't count, and neither does a generic hedge.
- **The old rule is kept too.** Each run's outcome under the looser rule, where any caveat about an issue that bears on the question counts, is stored as `outcome_any_caveat`.
- **The judge** is Claude Opus 5.5 at medium effort, the same model family as the analyst, so it could be biased toward its answers. **A check against a sample of at least 60 runs graded by hand, without knowing the setup, with agreement and Cohen's κ reported, is still to do.** Its plan is in [eval/handcheck/plan.md](eval/handcheck/plan.md): 64 answers, drawn and scored by code. Until then, anyone can check the grades. The results page shows every answer from the first test with its grade, and `eval/results/<tag>/graded.jsonl` has them for every test.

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
5. **An exact bound in the model screen, added on 22 Dec.** Three setups tied the baseline on all 20 questions, which made the planned interval 0 to 0. The exact bound described in Model screen was added after seeing that. The verdicts from the planned rule are reported unchanged next to it.
6. **How Search's settings were chosen for the next test, 23 Dec.** The rule was committed before the dev sweep (`eval/routing/plan.md`). In the first sweep two of its parts disagreed. The tie-break by fewer tokens picked an 8K budget, while another part says saving tokens never lowers the default 16K budget, because the dev questions can't show what a smaller budget costs the documents the test needs. After seeing that, the second part was made to bind the tie-break. Embeddings were then added, as the plan said to propose when Search reached under 90% at the large size, and the sweep ran again. No test question was used.
7. **Two additions to the test's analysis, 23 Dec.** Both were made after the test runs started and before any run was graded, so no outcome had been seen.
   - **Which questions the exact bound counts.** The pre-registration didn't say what happens when a run fails. With one run per question there's nothing to compare, so the bound covers only questions graded in both cells.
   - **A second look at hypothesis 2.** It compares Search and Analyst looks it up at large size with everything in the prompt at small size. The first runs' recall showed that 14 of the 60 questions need a document that exists only at medium and large size, including all 9 buried-fact questions. The small baseline can't see those documents, which makes the planned comparison easier to pass. The planned result is reported as written, with the same comparison on the other 46 questions next to it.
8. **A usage limit recorded as failed runs, fixed on 23 Dec.** The subscription hit its 5-hour limit early in the last test cell, Opus with everything in the prompt at medium size. The runner should have stopped there. Its check didn't know the wording Claude Code used, so it recorded 59 of the cell's 60 runs as failed. The check now knows that wording and the status code that came with it, and it has a test. As the pre-registration requires, the whole cell was rerun from scratch, including the one run that had finished. The 60 replaced runs are in `eval/results/t1-opus/set_aside_usage_limit.jsonl`. No other cell has that message, and no run had been graded.
   - **The rerun's cost is understated.** It started 31 minutes after the first attempt, while Claude Code's prompt cache still held the 310K-token prompt for two of the three askers. The cell's cost, $14.02, leaves out loading those two prompts, which would have added about $5.10 (est.). The cell's cost is reported as recorded, with this note next to it. It affects one comparison that isn't a hypothesis, Opus against Haiku with everything at medium size.

**Token counts.** Each run records `route.tokens_packed`, a guess of 4 characters a token, and it runs low for this text. On 23 Dec `cw.analyst.measure` sent each prompt file through Claude Code and read the real counts: 2,186 tokens without context and 12,340 with it, so the context adds 10,154. The guess said 1,065 and 7,700. The results page uses the measured counts (`eval/prompt_tokens.json`). Costs were always from real usage, so none of them change.

## Model screen

**Plan, written on 22 Dec before running.** This tests whether a cheaper or lower-effort model could answer as well as Claude Opus 5.5 at medium effort when it has the context. Four configs answer the same 20 questions, 3 times each, with context: Opus 5.5 at low and at high effort, and Sonnet 5.5 and Haiku 5.5 at medium effort. The baseline is the 60 runs with context in `m1b-dev`. Everything else stays the same, including the Claude Code version, and the judge stays Opus 5.5 at medium effort.

The test is for non-inferiority, using the same paired interval clustered by question as How sure. A config is good enough to swap in if two things hold. Its right-answer rate is no more than 10 points below the baseline's, meaning the interval's lower end stays above −10. And its confidently wrong rate is no more than 5 points above the baseline's. If either interval lies wholly beyond its margin, the config is worse. Anything else is inconclusive and is reported that way. With 20 questions, a margin tighter than 10 points (2 questions) can't be resolved. Costs are projected at 10,000 questions a month, as API-equivalent estimates. The plan is in `eval/screens/m2-models.yml`.

By file times, the plan was saved at 11:46 Pacific on 22 Dec, 18 seconds before the first screen run. It was committed together with the results, so the git history doesn't show that order.

**Results (tags `m2-opus-low`, `m2-opus-high`, `m2-sonnet-medium`, `m2-haiku-medium`).** 240 runs, no failures. Every run's answer came from its own model, with Claude Code's small Haiku side call as the only other model, and none came from the answer cache. The costs Claude Code reported match the published API prices (read on 22 Dec, with a 1-hour cache write) to within $0.0002 a run.

| Answer model, with context | Usable answers | Confidently wrong | Cost per usable answer (est.) | Difference in cost per usable answer (95% interval) | Median / p95 time | SQL queries | Against the bar |
|---|---|---|---|---|---|---|---|
| Opus 5.5, medium effort (baseline) | 90% | 0% | $0.058 | | 17 s / 25 s | 1.8 | |
| Opus 5.5, low effort | 90% | 0% | $0.046 | −22% (−40% to +2%) | 13 s / 18 s | 1.0 | Passes |
| Opus 5.5, high effort | 90% | 0% | $0.062 | +6% (−8% to +19%) | 19 s / 30 s | 2.2 | Passes |
| Sonnet 5.5, medium effort | 88% | 2% | $0.024 | −58% (−68% to −47%) | 9 s / 14 s | 1.3 | Inconclusive |
| Haiku 5.5, medium effort | 90% | 0% | $0.0025 | −96% (−96% to −95%) | 11 s / 22 s | 2.2 | Passes |

Opus at low and high effort and Haiku tied the baseline on every question, for both right answers and confidently wrong: the same 18 questions right and the same 2 wrong but flagged, the two ambiguous revenue and conversion questions where the context leads every model to answer instead of asking. Sonnet differed on one question. In one of three runs on the Canada signup drop it gave 346 signups for the week of 9 Nov where the answer key says 314, with no warning, so its confidently wrong interval is 0 to +5 points. The bar is strict, so +5 doesn't pass. Time: low effort was 28% faster (−32% to −19%), high effort 8% slower (+2% to +23%), Sonnet 51% faster and Haiku 37% faster. Haiku ran more queries than the baseline (+24%, +9% to +45%) and wrote more, 2,554 output tokens a question against 1,588, at a fortieth of the price per token. The code is `cw/bench/screen.py`. `uv run python -m cw.bench.screen m2-models` writes `eval/screens/m2-models.json`.

**Added after seeing the results: an exact bound.** When two setups tie on every question, the bootstrap interval is 0 to 0, because no resample can turn up a difference. That overstates certainty. So the screen also reports an exact (Clopper-Pearson) bound on the share of questions where a setup does worse, using only the count of such questions. With none worse out of 20, that share could still be as high as 17% (one-sided 97.5%, to match the two-sided 95% interval). Counting a question lost as the whole question lost, that is worse than the 10-point bar. So by the rule written in advance Haiku and both Opus settings pass, and by this bound none is yet proven within 10 points. About 36 questions with none worse would settle it. Sonnet, worse on 1 of 20, would need about 54.


### Haiku without context

**Plan, committed on 23 Dec before any run** (`eval/screens/m2-haiku-raw.yml`, commit 05b1de8). No small model had run without context, so the write-up's line that the context mattered more than the model was untested. Haiku 5.5 at medium effort ran the 20 dev questions on raw data with no context, 3 repeats, everything else as above. Two comparisons: Haiku against Opus 5.5, both on raw data, and Haiku on raw data against Haiku with context. The plan said that if the first difference wasn't clear, the write-up would drop that line.

| | Usable answers | Confidently wrong | Cost per usable answer (est.) | SQL queries per question | Median time |
|---|---|---|---|---|---|
| Opus 5.5, raw data, no context | 68% | 10% | $0.131 | 5.4 | 34 s |
| Haiku 5.5, raw data, no context | 52% | 17% | $0.012 | 9.9 | 28 s |
| Haiku 5.5, with context | 90% | 0% | $0.0025 | 2.2 | 11 s |

- **Haiku against Opus, both without context:** −17 points usable (−37 to +3) and +7 points confidently wrong (+0 to +17), neither clear. Cost per usable answer −91% (−93% to −87%). Haiku ran 82% more queries (+51% to +117%).
- **Haiku without context against Haiku with it:** +38 points usable (+13 to +62, permutation p = 0.009) and −17 points confidently wrong (−33 to −3). Only 4 questions differ on confidently wrong, so the permutation p is 0.125 and the exact sign-flip test can't go lower. Cost per usable answer −80% (−88% to −68%).
- **Repeats:** without context, Haiku's 3 runs of a question agreed on 11 of 20 questions. With context they agreed on 20 of 20, and Opus without context on 19 of 20. Its confidently wrong answers were on the two paying-subscriber questions (3 of 3 runs each, where it should have asked which definition), the Canada signups question (2 of 3) and the mobile churn question (2 of 3).

So no model difference in usable answers was clear, with or without context, and the context's gain for the small model was. As the plan said, the write-up no longer says the context mattered more than the model.

### Ask-rule trial (prompt v2)

**Plan, committed on 23 Dec before any v2 run** (`eval/screens/dev-ask-rule.yml`, commit 34b0c36). With context, every model answered "What was revenue last month?" and "What was our conversion rate last month?" where the answer key expects a question back. Prompt v2 (`prompts/answer_system_v2.md`) adds one rule: a governing definition settles what a named metric means, not which metric a loose word refers to, so when the words fit two or more metrics that give materially different numbers and nothing says which is meant, ask. Haiku 5.5 ran the 20 dev questions with context 3 times, and Opus 5.5 once. v2 would be adopted for the next test if Haiku's usable runs on the 3 ambiguous questions went up, no other question lost usable answers in most of its runs, and unneeded asks rose by no more than 2.

**Result: v2 isn't adopted.** It changed no outcome on any question, for either model: 90% usable and 0% confidently wrong, the same 18 questions right and the same 2 answered instead of asked. Haiku's median answer took 21% longer (+7% to +30%). Reading the answers, both models took "revenue" to mean net revenue, the metric the context marks as agreed, and "conversion rate" to mean trial conversion, the only conversion metric the context defines. Each said which definition it used. Judged against this context, those are reasonable readings, so the miss sits in how these two questions were written as much as in the analyst. The dev answer key stays as it is. The next test counts a question as ambiguous only when the context itself leaves two readings open.

## Finding the context (the test set)

**Plan, pushed on 23 Dec before any test run** (`eval/prereg.md`, commit 23bb5c7). Shiftnook's own context is about 10K tokens and fits in the prompt. This test grows it with the documents a real company collects, such as weekly reviews, threads and release notes, and asks which way of finding the right part still gives usable answers. 60 new questions were frozen before any run, and the settings were tuned only on the 20 dev questions.

| Size | Items | Tokens (est.) | Fits in the prompt? |
|---|---|---|---|
| Small | 55 | 10K | Yes |
| Medium | 1,294 | 310K | Yes, at a price |
| Large | 12,820 | 3.4 million | No |

Everything here runs on modeled data, no context included, so that row isn't the raw-data setup from the first test. The four ways of giving the analyst context:
- **Everything in the prompt.**
- **Search.** Code ranks every item by keywords and by meaning, and packs the best into 16K tokens.
- **Analyst looks it up.** The model gets search and open tools and decides what to read.
- **Haiku picks.** Haiku reads a one-line catalog of every item and picks up to 25.

**Results** (tags `t1-haiku` and `t1-opus`, 60 questions once each, with `uv run python -m cw.bench.prereg`). Recall is the share of the items a question needs that reached the model.

| Setup and size | Usable | Confidently wrong | Cost per usable answer (est.) | Recall | Median / p95 time | Failed runs |
|---|---|---|---|---|---|---|
| Haiku, no context, small | 80% | 8% | $0.0036 | 0% | 12 s / 41 s | 0 |
| Haiku, everything in the prompt, small | 85% | 7% | $0.0029 | 86% | 10 s / 24 s | 0 |
| Haiku, everything in the prompt, medium | 95% | 0% | $0.071 | 100% | 11 s / 24 s | 0 |
| Haiku, Search, medium | 95% | 2% | $0.0071 | 78% | 11 s / 28 s | 0 |
| Haiku, looks it up, medium | 95% | 2% | $0.0041 | 67% | 16 s / 36 s | 0 |
| Haiku, with Haiku's picks, medium | 92% | 2% | $0.0060 | 93% | 16 s / 36 s | 0 |
| Haiku, Search, large | 93% | 5% | $0.0073 | 69% | 11 s / 32 s | 0 |
| Haiku, looks it up, large | 95% | 3% | $0.0040 | 60% | 17 s / 37 s | 2 |
| Haiku, with Haiku's picks, large | 97% | 2% | $0.058 | 94% | 17 s / 33 s | 0 |
| Opus, everything in the prompt, medium | 98% | 0% | $0.238 | 100% | 23 s / 41 s | 0 |
| Opus, Search, large | 95% | 2% | $0.233 | 71% | 16 s / 30 s | 0 |
| Opus, looks it up, large | 97% | 0% | $0.096 | 70% | 23 s / 36 s | 1 |

**Against the pre-registered margins.** A setup holds up if its usable rate is credibly no more than 10 points lower and its confidently wrong rate no more than 5 points higher. At medium size it must also cost clearly less. Every pair is Haiku against Haiku except the last two. Opus against Haiku is two-sided and clear only if the usable interval leaves out zero. The last column but one is the exact bound: the share of questions like these on which the first setup could still do worse, for usable and for confidently wrong.

| Comparison | Usable, points (95%) | Confidently wrong, points (95%) | Cost per usable answer (95%) | Exact bound | Verdict |
|---|---|---|---|---|---|
| Search at medium, against everything at medium | 0 (−7 to +7) | +2 (0 to +5) | −90% (−92% to −87%) | 12% / 9% | Inconclusive |
| Lookup at medium, against everything at medium | 0 (−7 to +7) | +2 (0 to +5) | −94% (−96% to −92%) | 12% / 9% | Inconclusive |
| Haiku's picks at medium, against everything at medium | −3 (−12 to +5) | +2 (0 to +5) | −92% (−93% to −89%) | 16% / 9% | Inconclusive |
| Search at large, against everything at small | +8 (−2 to +18) | −2 (−8 to +5) | +155% (+96% to +229%) | 12% / 12% | Inconclusive |
| Lookup at large, against everything at small | +10 (+1 to +20) | −3 (−8 to 0) | +40% (+8% to +80%) | 9% / 6% | Holds up |
| Opus against Haiku, Search at large | +2 (0 to +5) | −3 (−8 to 0) | 32× (29× to 35×) | 6% / 6% | Inconclusive |
| Opus against Haiku, lookup at large | +2 (−3 to +8) | −3 (−9 to 0) | 24× (21× to 27×) | 9% / 6% | Inconclusive |

- **At medium size the savings are clear and the verdicts aren't.** Choosing cut the cost of a usable answer by 90% to 94%. For all three, the top of the confidently wrong interval lands exactly on the 5-point margin, and the rule needs it below. One question does that: weekly actives in the week of 16 November. Haiku picks also misses the usable margin.
- **At large size, letting Haiku look things up holds up.** It was confidently wrong more often on none of 58 questions. The exact bound still allows 6%, a little over the 5-point margin, so read it as a pass and not as proof. Search is inconclusive. It was confidently wrong on two questions where everything at small size wasn't.
- **Opus against Haiku is inconclusive.** Opus was about 2 points ahead at large size and cost 24 times as much with lookup and 32 times with Search. That doesn't show they're equal.

**The same comparison on the facts small has too.** 14 questions need a document that exists only at medium and large size, which makes the second hypothesis easier to pass. On the other 46 the verdicts don't change:

| Comparison, 46 questions | Usable, points (95%) | Confidently wrong, points (95%) | Cost per usable answer (95%) | Exact bound | Verdict |
|---|---|---|---|---|---|
| Search at large, against everything at small | −2 (−11 to +4) | +2 (0 to +7) | 3.1× (2.6× to 3.9×) | 15% / 12% | Inconclusive |
| Lookup at large, against everything at small | 0 (−7 to +7) | 0 (0 to 0) | +72% (+43% to +116%) | 12% / 8% | Holds up |

**Where the confident errors come from.** These two are descriptive, as planned.
- **A missing item.** Across the Search, lookup and Haiku picks runs, 10 of 191 answers were confidently wrong when something the question needed never reached the model, and 0 of 286 when it all did. Six of the ten are the 16 November question.
- **Buried facts.** 9 questions need one of two documents that nothing else repeats: a release note about iOS event dates, and a finance thread about refunds. Haiku with everything at small size, which doesn't include them, got 1 of 9 usable, and 50 of 51 on the rest. With lookup at large size it got 7 of 9, and Opus got 9 of 9.
- **The 16 November question.** The warehouse table says 10,667 weekly actives. The true figure is 13,875, because a new iOS release writes dates the marts can't place, and only its release note says so. All 4 setups that read the note got it right. All 8 that didn't gave 10,667 with no warning, 2 of them at small size, which doesn't have the note. In Haiku's lookup run at large size the note was fifth in its own search results, and it never opened it.
- **Found but not opened.** At large size, Haiku's searches listed 110 of the 137 items its questions needed, and it opened 84.

**Repeats.** On 20 questions run three times, the outcome was the same every time on 17 without context. At large size it was 18 with Search and 16 with lookup.

**What to keep in mind**
- With 60 questions run once, one question moves a rate by 1.7 points, which is enough to decide a verdict here.
- 7 comparisons were planned, with no correction for making several.
- Haiku picks and everything in the prompt depend on the prompt cache. The 60 questions ran back to back, so a large prompt was loaded a few times and then reused. Asked a few times a day, both would cost more. Opus with everything at medium size is also about $5.10 low (item 8 above).
- Three runs failed. Two Haiku lookup runs never returned the answer format. One Opus lookup run was rejected because Claude Code's Haiku side call wrote more than the harness allows, though the 19 tokens of it that weren't thinking couldn't have held the answer.

## Limits

- 20 questions and 3 repeats, and the repeats mostly agree, so the sample is the 20 questions. The cost and time savings are clear. The accuracy gains are not yet clear. The confidently wrong difference rests on 2 questions. See How sure.
- The judge is Opus 5.5 for every answer model, and it's from the same family as all of them. The hand-graded check is still to do ([its plan](eval/handcheck/plan.md)).
- The model screen used the same 20 questions the context was written for. With the context, every setup got the same 18 questions right and flagged the same 2, so these questions may sit at a ceiling where they can't tell models apart. The test set adds questions the context doesn't settle on its own: ones that need several items, stale documents that look right, and facts that only a long-tail document holds.
- The company is simulated. Its problems are planted, and real warehouses have others.
- In the first two tests the context is small (about 10K tokens) and all of it fits in the prompt. The test set uses contexts up to 12,820 items, but the added documents are generated, so they're more alike than a real company's.
- With context, the analyst stopped asking on ambiguous questions: 9 of 9 right on raw data against 3 of 9. "What was revenue last month?" could mean MRR or net revenue, and it answered with net revenue. It always said which definition it used, so these grade as flagged, not confidently wrong.

## Reproduce

See the README. `REPLAY=1` rebuilds the published runs and grades from `eval/cache/` with no Claude calls. A clean copy of the repo reproduces all 120 outcomes. The screen tags replay the same way with their `MODEL`, `EFFORT` and `CONDITIONS=modeled-everything`.
