# Step 6 results so far: dev routing check, 23 Dec 2026

Written after the sweep in `plan.md` ran. Full figures are in `results.json`, made by `uv run python -m cw.bench.routing`. That covers the 20 dev questions on the v2 world, modeled layer, at medium and large size. Recall is the share of a question's required items packed into the prompt.

## Search

| Budget | Candidates | Near-duplicates | Recall, medium | Recall, large | Packed tokens, medium / large |
|---|---|---|---|---|---|
| 8K | 40 | kept | 71.2% | 46.2% | 7,038 / 6,780 |
| 8K | 40 | collapsed | 71.2% | 56.2% | 7,030 / 6,989 |
| 8K | 100 | kept | 86.7% | 77.1% | 7,600 / 7,837 |
| 8K | 100 | collapsed | 86.7% | 77.1% | 7,595 / 7,773 |
| **16K** | **40** | **kept (default)** | **71.2%** | **46.2%** | **8,177 / 7,132** |
| 16K | 40 | collapsed | 71.2% | 56.2% | 8,118 / 7,614 |
| 16K | 100 | kept | 86.7% | 77.1% | 15,175 / 15,340 |
| 16K | 100 | collapsed | 86.7% | 77.1% | 15,181 / 15,376 |
| 32K | 40 | kept | 71.2% | 46.2% | 8,177 / 7,132 |
| 32K | 40 | collapsed | 71.2% | 56.2% | 8,118 / 7,614 |
| 32K | 100 | kept | 86.7% | 77.1% | 20,711 / 18,146 |
| 32K | 100 | collapsed | 86.7% | 77.1% | 20,540 / 18,751 |

The budget never changes dev recall, because the packer puts metrics, models, events and high-severity issues first, and those are what dev needs. The misses are ranking misses. Search ranks a core definition below threads that repeat the question's words, so `metric.churn_rate` comes 45th at large for a churn question. Some needed items share no words with the question, so no number of candidates finds them. One is `event.tracker_migration`, needed for "WAU September vs October".

## Haiku picks

| Budget | Near-duplicates | Recall, medium | Recall, large | Packed tokens, medium / large |
|---|---|---|---|---|
| 8K, 16K or 32K | kept | 97.5% | 96.7% | 4,115 / 4,438 |
| 8K, 16K or 32K | collapsed | 97.5% | 96.7% | 4,058 / 4,295 |

Haiku missed `metric.mrr` once at medium (revenue last month), and `model.dim_users` and `model.fct_ad_spend_daily` once at large (Canada sign-ups drop). The 40 picks cost $1.69 (API-equivalent, est.): $0.64 at medium and $1.05 at large.

## What the plan's rule gives, and what's still open

- **Haiku picks:** no setting beats the default by 3 points, so it stays at a 16K budget with near-duplicates kept.
- **Search:** every 100-candidate setting scores 81.9%, against the default's 58.8%. Rule 4 breaks the tie by fewer packed tokens, which picks the 8K budget. Rule 6 says token savings don't replace the default budget, because dev can't show what a smaller budget costs the long-tail documents the test needs. The two rules disagree here. Not settled yet.
- **Rule 7 applies:** Search's best at large is 77.1%, under 90%. So I'm proposing embeddings before the pre-registration rather than adding them here.

Nothing in `config/context.yml` changes until both are settled.
