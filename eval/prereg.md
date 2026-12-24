# Pre-registration: finding the context when it won't fit

Written on 23 Dec 2026, before any test run, and committed on its own. `eval/prereg.yml` holds the same plan for the analysis code to read. Every test run uses the code in the commit that adds these two files. Whatever comes out gets published.

## The question

When a company's context is too big to send whole, which way of finding the part each question needs keeps answers usable, and what does each cost per usable answer? Does the small model still keep up once it has to find its own context?

## What's fixed

- **Questions:** the 60 in `eval/questions/test.yml`, frozen after review. The checker in `cw/corpus/questions.py` fails if the question file, the answer key or the planted issues change. None has been answered by any analyst before this file was committed. The 20 dev questions were used for all tuning.
- **Company:** the v2 warehouse, which adds two buried issues. Three sizes of context: small (55 items), medium (1,294) and large (12,820).
- **Data layer:** modeled data for every cell, with prompt v1, the same tools and the same answer schema. Only how the context is chosen changes.
- **Answer models:** Claude Haiku 5.5 at medium effort for every cell, and Claude Opus 5.5 at medium effort on three cells. Both run through Claude Code 2.1.341 on a subscription. Costs are what the same tokens would cost on the API (est.).
- **Judge:** Claude Opus 5.5 at medium effort, with the two-pass warning check in METHOD.md.
- **Context settings:** `config/context.yml`, frozen in step 6 on dev recall (`eval/routing/results.md`). Search is hybrid (BM25 merged with bge-small-en-v1.5 embeddings) with 100 candidates. The packing budget is 16K tokens with a 1.5K menu. Haiku picks up to 25 items at low effort. Analyst looks it up gets 10 results a search and 30 search or fetch calls a run.
- **Hashes:** every file above, the data hash for each size, the embedding model file and the context code hash are in `eval/prereg.yml`. Every trace also records them.

## The grid

One run per question per cell, 60 questions, 720 runs.

| Strategy | Small | Medium | Large |
|---|---|---|---|
| None (table list only) | Haiku | | |
| Everything in the prompt | Haiku | Haiku, Opus | |
| Search | | Haiku | Haiku, Opus |
| Analyst looks it up | | Haiku | Haiku, Opus |
| Haiku picks from the catalog | | Haiku | Haiku |

**Repeat check:** runs 2 and 3 for None, Search at large and Analyst looks it up at large, on every third test question in file order. That's 20 questions with at least two of each kind, 120 runs. These runs are used only to report how often a question's three runs agree. Every other figure uses run 1.

**Routed with Jev** joins later, on these same frozen questions, under its own amendment. No run here is repeated for it.

**Run order:** one cell at a time, Haiku first, in the order in `eval/prereg.yml`. Haiku picks at large size runs as one block, so Claude Code's prompt cache carries its 504K-token catalog. The repeat check follows, then the Opus cells. Order changes only the cost of caching, not any answer.

**Estimated cost:** about $70 API-equivalent (est.). That's about $10 for the Haiku cells and repeats, $5 for Haiku's picks, $30 for the Opus cells and $25 for the judge. The limit is the subscription's usage. The runner stops cleanly at a usage limit and resumes.

## What's measured

For each cell:
- **Usable answers:** correct, or asked or declined when it should (`correct` plus `right_call`), as a share of graded runs.
- **Confidently wrong answers**, as a share of graded runs.
- **Cost per usable answer:** the answer and routing cost of every run in the cell, failed runs included, divided by its usable runs. Routing cost is Haiku's picks. The judge isn't counted, as in M1. This commit adds routing cost to `cw/bench/stats.py`. No published figure changes, since no published run had any.
- **Also reported:** context recall (the share of a question's required items packed or fetched) and shown recall, prompt and input tokens, median and p95 time including routing, and SQL and context calls.

A run that fails (a timeout or a tool error) is left out of the rates and counted in the cost, as in M1. Failed runs aren't rerun. They're listed next to their cell, and a cell with more than 3 is flagged.

## Hypotheses

1. **At medium size, choosing beats sending everything.** Search, Analyst looks it up and Haiku picks, each against Everything in the prompt, all with Haiku. A strategy holds up if its cost per usable answer is clearly lower and it stays within the margins: the usable interval's lower end above −10 points, and the confidently wrong interval's upper end below +5. It's worse if either interval lies wholly past its margin. Anything else is inconclusive.
2. **At large size, Search and Analyst looks it up still work.** Each against Everything in the prompt at small size, both with Haiku, with the same margins. This is the claim that the context doesn't need to fit, only to be findable.
3. **At large size, Opus and Haiku differ on usable answers.** Two-sided, for Search and for Analyst looks it up. It's clear only if the interval leaves out zero. This tests whether the small model needs its context handed to it.
4. **Descriptive:** runs where a required item never reached the model are confidently wrong more often than runs where every one did. This covers every run in a Search, Analyst looks it up or Haiku picks cell.
5. **Descriptive:** the 9 questions that need a buried document are where strategies differ most. Each cell's usable rate is reported on those 9 against the other 51, and by question kind.

That's 7 confirmatory comparisons, with no correction for making several. They're all listed here so a reader can weigh them.

**Also reported, with the same statistics but not as hypotheses:**
- Haiku picks at large against Everything at small
- Opus against Haiku with Everything at medium
- Everything at small against None
- Each strategy at large against itself at medium

## Statistics

The same method as M1 and the model screen (METHOD.md, How sure):
- **The unit is the question.** A paired bootstrap, clustered by question, with 10,000 resamples, percentile 95% intervals and seed 20261221. Rates compare as a difference in points, costs as a relative change.
- **Paired permutation p-values.** Every swap is tried when 16 or fewer questions differ, and 20,000 random swaps are used otherwise.
- **A difference is clear only when its 95% interval leaves out zero.**
- **Exact bound.** Every margin comparison also reports an exact (Clopper-Pearson, one-sided 97.5%) bound on the share of questions where the strategy does worse. It goes next to the verdict, and the verdict notes when that bound is wider than the margin.

## What isn't allowed after this commit

- **No change to the questions, answer keys, context settings, prompts, models or judge.**
- **Harness bugs:** if a bug turns up mid-run that could change answers, the runs stop. The bug is fixed, every affected cell is rerun from scratch, and the fix is listed in METHOD.md under what changed after seeing results.
- **Analysis decisions:** anything decided after seeing results is listed the same way, and the result under this plan is shown next to it.
