"""The bigger company: Shiftnook's paper trail at medium (about 250K tokens) and large (about 3M) sizes.

Same company as the small context, with far more written down: weekly reviews, finance notes, campaign recaps,
experiments, incident reviews, meeting notes, decision threads, notes on systems outside the warehouse, and ordinary
company paperwork. Every number in a document comes from a recorded claim that the checker can recompute, and old
documents repeat the mistakes the company made at the time.

It runs on a second warehouse, build/v2 (world.py), with two more issues the company wrote down in only one document
each: an iOS SDK that logs event times in milliseconds, and refunds the payments mart doesn't read.

This package sits outside cw/generator and leaves dbt/ alone on purpose: answer-cache keys hash both, and the
published results must keep replaying.

    uv run python -m cw.corpus.world            # build/v2, about a minute
    uv run python -m cw.corpus --size medium     # or large; builds build/v2 first if it's missing
"""
