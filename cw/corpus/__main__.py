"""`python -m cw.corpus --size medium`: build and check one size of the bigger company's paper trail."""

from __future__ import annotations

import argparse
import sys
import time

from .build import SIZES, build
from .check import check


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", choices=list(SIZES), required=True)
    ap.add_argument("--check-only", action="store_true")
    a = ap.parse_args()
    t0 = time.time()
    if not a.check_only:
        m = build(a.size)
        print(f"{a.size}: {m['documents']:,} documents, {m['chars']:,} characters, about {m['tokens_est']:,} tokens "
              f"(at {m['chars_per_token']} characters a token), {m['hash']}, in {time.time() - t0:.0f}s")
        for k, n in m["by_kind"].items():
            print(f"  {k:<18} {n:>6,}")
    res = check(a.size)
    print(f"checked {res['claims']:,} claims in {res['documents']:,} documents: {len(res['problems'])} problems")
    for p in res["problems"][:40]:
        print("  " + p)
    return 1 if res["problems"] else 0


if __name__ == "__main__":
    sys.exit(main())
