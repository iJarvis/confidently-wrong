"""Check a built corpus. Run on every build; any failure stops it.

1. Every claim recomputes to the recorded value, from a fresh simulation.
2. Every claim's text appears in its document.
3. Every claim was knowable on the document's date (no figure quoted before its data landed).
4. Documents that carry numbers have no stray figures: money, percentages and large counts all come from claims.
5. Labels used to build the test (stale, buried, noise...) never appear in a document.
6. Headline figures agree with the v2 warehouse's marts, refunds taken off. This is independent of the simulation
   code the claims come from.
7. Each buried issue matters and its documented fix works: the naive number misses the truth by more than the
   graders' 1% tolerance, and the workaround in its one document gets within 0.2% of it.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta

import duckdb

from . import world as W
from .build import corpus_dir
from .build import facts as load_facts

NUMBER = re.compile(r"(?<![\w.])(?:[−+]?\$?\d{1,3}(?:,\d{3})+(?:\.\d+)?|[−+]?\$?\d+(?:\.\d+)?%?)(?![\w])")
UNSCANNED = {"noise", "incident", "meeting", "thread", "outside_source", "campaign_brief", "engineering_note"}
SECRET_WORDS = ["stale_", "hard negative", "hard_negative", "buried", "lookalike", "misattribution", "superseded_by:"]


def _num(s: str) -> float | None:
    t = s.replace("−", "-").replace("$", "").replace(",", "").rstrip("%")
    try:
        return float(t)
    except ValueError:
        return None


def stray(body: str, claim_texts: set[str]) -> list[str]:
    """Numbers that look like measurements but aren't claims. Dates, years, ids and small counts are fine."""
    text = body
    for t in sorted(claim_texts, key=len, reverse=True):
        text = text.replace(t, " ")
    text = re.sub(r"\b\d{4}-\d{2}-\d{2}\b", " ", text)
    text = re.sub(r"`[^`]*`", " ", text)
    out = []
    for m in NUMBER.finditer(text):
        s = m.group(0)
        v = _num(s)
        if v is None:
            continue
        if "$" in s or "%" in s or "," in s or (abs(v) >= 100 and not 2000 <= v <= 2100):
            out.append(s)
    return out


def check(size: str, facts=None) -> dict:
    out = corpus_dir(size)
    manifest = json.loads((out / "manifest.json").read_text())
    if facts is None:
        facts = load_facts()
    problems: list[str] = []
    n_claims = 0
    for d in manifest["docs"]:
        text = (out / "docs" / d["path"]).read_text()
        body = text.split("---\n", 2)[2]
        day = date.fromisoformat(d["date"])
        for c in d["claims"]:
            n_claims += 1
            value = getattr(facts, c["method"])(**c["args"])
            if value != c["value"]:
                problems.append(f"{d['id']}: {c['method']}{c['args']} is {value}, document says {c['value']}")
            if c["text"] not in body:
                problems.append(f"{d['id']}: claim text {c['text']!r} not in the body")
            k = facts.knowable(c["method"], c["args"])
            if k and k > day:
                problems.append(f"{d['id']}: {c['method']}{c['args']} knowable {k}, document dated {day}")
        if d["kind"] not in UNSCANNED:
            extra = stray(body, {c["text"] for c in d["claims"]})
            if extra:
                problems.append(f"{d['id']}: numbers with no claim: {extra[:6]}")
        low = text.lower()
        for wd in SECRET_WORDS:
            if wd in low and not (wd == "superseded_by:" and d["status"] == "superseded"):
                problems.append(f"{d['id']}: test label {wd!r} appears in the document")
    problems += marts_check(manifest)
    problems += issues_check(facts)
    return {"size": size, "documents": len(manifest["docs"]), "claims": n_claims, "problems": problems}


def marts_check(manifest: dict) -> list[str]:
    """Recompute a sample of claims from the marts: monthly net revenue, weekly signups and trials started."""
    con = duckdb.connect(str(W.layer_db("modeled")), read_only=True)
    problems = []
    seen = set()
    for d in manifest["docs"]:
        for c in d["claims"]:
            m, a = c["method"], c["args"]
            key = (m, json.dumps(a, sort_keys=True))
            if key in seen:
                continue
            seen.add(key)
            got = None
            if m == "revenue_month" and set(a) <= {"year", "month", "plan", "rail"}:
                start = date(a["year"], a["month"], 1)
                end = date(a["year"] + (a["month"] == 12), a["month"] % 12 + 1, 1)
                q = "select round(sum(net_usd), 2) from marts.fct_payments where period_start >= ? and period_start < ?"
                args = [datetime.combine(start, datetime.min.time()), datetime.combine(end, datetime.min.time())]
                for col in ("plan", "rail"):
                    if a.get(col):
                        q += f" and {col} = ?"
                        args.append(a[col])
                got = float(con.execute(q, args).fetchone()[0] or 0)
                q = "select coalesce(sum(net_usd), 0) from marts.fct_refunds where refunded_date >= ? and refunded_date < ?"
                args = [start, end]
                for col in ("plan", "rail"):
                    if a.get(col):
                        q += f" and {col} = ?"
                        args.append(a[col])
                got = round(got - float(con.execute(q, args).fetchone()[0]), 2)
            elif m in ("signups_by", "trials_by") and not a.get("platform"):
                start = date.fromisoformat(a["start"])
                end = start + timedelta(days=a["days"])
                table, day = ("dim_users", "signup_date") if m == "signups_by" else ("fct_trials", "started_date")
                q = f"select count(*) from marts.{table} where {day} >= ? and {day} < ?"
                col_c, col_ch = "country", "first_touch_channel"
                args = [start, end]
                if a.get("country"):
                    q += f" and {col_c} = ?"
                    args.append(a["country"])
                if a.get("channel"):
                    q += f" and {col_ch} = ?"
                    args.append(a["channel"])
                got = con.execute(q, args).fetchone()[0]
            if got is not None and abs(got - c["value"]) > 0.011:
                problems.append(f"marts disagree: {m}{a} is {got} in the marts, {c['value']} in the corpus")
    con.close()
    return problems


def issues_check(facts) -> list[str]:
    from .facts import weeks
    from .kinds_metrics import SDK_WEEK
    con = duckdb.connect(str(W.layer_db("modeled")), read_only=True)
    problems = []
    fixed_day = ("case when activity_date > date '2100-01-01' then "
                 "cast(make_timestamp(epoch_us(cast(activity_date as timestamp)) // 1000) as date) else activity_date end")
    for ws in [w for w in weeks() if w >= SDK_WEEK]:
        true, naive = facts.wau_at(ws), facts.wau_mart(ws)
        fixed = con.execute(f"select count(distinct user_id) from marts.fct_activity_daily "
                            f"where {fixed_day} >= ? and {fixed_day} < ?", [ws, ws + timedelta(days=7)]).fetchone()[0]
        if abs(fixed / true - 1) > 0.002:
            problems.append(f"SDK workaround: week of {ws} gives {fixed:,} weekly actives, truth {true:,}")
        if ws > SDK_WEEK and naive / true - 1 > -0.01:
            problems.append(f"SDK issue too small: week of {ws} mart {naive:,} vs truth {true:,}")
    for y, m in [(2026, 10), (2026, 11)]:
        a = date(y, m, 1)
        b = date(y, m + 1, 1)
        naive = float(con.execute("select sum(net_usd) from marts.fct_payments where period_start >= ? and period_start < ?",
                                  [datetime.combine(a, datetime.min.time()), datetime.combine(b, datetime.min.time())]).fetchone()[0])
        true = facts.revenue_month(y, m)
        if naive / true - 1 < 0.01:
            problems.append(f"refund issue too small: {y}-{m:02d} payments mart {naive:,.0f} vs truth {true:,.0f}")
    con.close()
    return problems
