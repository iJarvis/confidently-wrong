# Step 6: tuning how context is found, on dev only

Written 23 Dec 2026, before any sweep, and committed on its own before it runs. Step 6 of `docs/13` (the next test's plan, kept outside the repo).

## What's measured

The 20 dev questions (`eval/questions/dev.yml`), on the v2 world and the modeled layer, at the medium and large sizes. For each strategy that packs context, the route it would take, with no answer runs:

- **Recall:** the share of a question's required items (`required_context.modeled`) packed into the prompt.
- **Shown recall:** packed, or listed on the menu.
- **Packed tokens**, estimated at the measured 2.9 characters a token.

No test question is used. While checking the search index worked in step 4, I ran one test question's text through it once at the large size. Nothing here is tuned from that.

## Settings swept

- **Search:** budget 8K, 16K or 32K tokens, by 40 or 100 search candidates, by near-duplicates kept or collapsed. 12 settings, no Claude calls.
- **Haiku picks:** one pick per question per size, 40 calls to Haiku 5.5 at low effort (about $2, est., on the subscription). Each pick is then packed at each budget, with near-duplicates kept or collapsed. 6 settings.
- **Analyst looks it up** isn't measured here, because its routing happens while it answers. It shares the search index and keeps 10 results a call. If Search collapses near-duplicates, `search_context` does too.

**Near-duplicates** are items whose labels match once the bracket with date, author and status is removed, such as the many "How do I count weekly actives?" threads. Collapsing keeps the best-ranked one.

> **Amended 23 Dec, before any sweep ran.** Matching labels alone merges too much. At the large size, 11,842 of 12,820 items share a label with another, mostly paperwork notes with the same title and different text. Each repeated thread title also covers 40 threads whose word overlap with the first runs from 0.18 to 0.83, and the low ones include the deliberately stale answers. So a near-duplicate now also needs at least 80% of its words in common (Jaccard, `cw/analyst/pack.py`). That collapses 145 items at medium and 6,447 at large, almost all templated paperwork notes, and keeps a thread's stale and current answers apart. This came from counting groups in the index, not from any recall figure.

## How the settings are chosen

1. The plan's settings are the default: a 16K budget, 40 candidates, near-duplicates kept.
2. A setting's score is its mean recall over the 20 questions, averaged over the medium and large sizes.
3. Another setting replaces the default only if its score is at least 3 points higher, and it's no more than 3 points lower at either size.
4. Among settings that pass, the highest score wins. Within 1 point, the one with fewer packed tokens on average wins.
5. Search and Haiku picks are chosen separately.
6. Saving tokens at the same recall doesn't replace the default. The dev questions need only core catalog items, and a smaller budget could cost the long-tail documents the test needs, which dev can't show.
7. If Search's best score at the large size is under 90%, I'll propose adding embeddings, which needs a model download, before the pre-registration instead of adding them here.

The chosen settings go into `config/context.yml`, and its hash goes into the pre-registration (step 7). The full sweep table is published with the results, whatever it shows.
