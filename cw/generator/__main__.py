"""`python -m cw.generator`: simulate Shiftnook and write raw tables, docs and truth."""

from __future__ import annotations

import argparse
import shutil
import time
from pathlib import Path

from . import config as C
from .export import export
from .sim import simulate
from .truth import Truth, write as write_truth

ROOT = Path(__file__).resolve().parents[2]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", choices=["small"], default="small", help="large comes with M4")
    ap.add_argument("--db", default=str(ROOT / "build" / "warehouse.duckdb"))
    ap.add_argument("--skip-docs", action="store_true")
    args = ap.parse_args()

    t0 = time.time()
    world = simulate(C.SEED)
    print(f"simulated {len(world.users):,} users, {len(world.trials):,} trials, {len(world.subs):,} subscriptions "
          f"in {time.time() - t0:.0f}s")

    tmp = ROOT / "build" / "tmp_csv"
    counts = export(world, Path(args.db), tmp)
    shutil.rmtree(tmp, ignore_errors=True)
    for name, n in sorted(counts.items()):
        print(f"  raw.{name:<24} {n:>10,}")

    truth = Truth(world)
    values = write_truth(truth, ROOT)
    print(f"wrote {len(values)} truth values")

    if not args.skip_docs:
        from .docs import write_docs
        n = write_docs(world, truth, values, ROOT)
        print(f"wrote {n} company docs")
    print(f"done in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
