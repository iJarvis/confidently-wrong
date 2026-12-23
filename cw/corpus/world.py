"""The world the next test runs on: today's warehouse plus two issues the company wrote down in one place each.

The published results run on build/warehouse.duckdb and must keep replaying from the cache, so nothing here writes
to it, to cw/generator or to the dbt project. This copies the warehouse to build/v2/, changes raw rows, rebuilds the
marts with the same dbt project, adds the refunds table finance made, and splits the layers the analyst opens.

1. iOS analytics SDK 4.1.0 rolls out from 2 Nov and sends event times in milliseconds. The loader still reads them
   as seconds, so those events land tens of thousands of years in the future, and the marts' weekly actives fall
   through November while people are as active as before. Only the SDK's release notes say so.
2. From 1 Nov, any web payment can be refunded within 14 days, no questions asked. Refunds are in raw.stripe_refunds
   and marts.fct_refunds, which fct_payments doesn't read. Finance subtracts them from net revenue in the month
   they're issued. Only a #finance thread says so.
"""

from __future__ import annotations

import hashlib
import math
import os
import shutil
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import duckdb

from cw.analyst import layers
from cw.generator import config as C

ROOT = Path(__file__).resolve().parents[2]
V2 = ROOT / "build" / "v2"
WAREHOUSE = V2 / "warehouse.duckdb"

SDK_START = datetime(2026, 11, 2, 9, 0)      # iOS analytics SDK 4.1.0 reaches the App Store
SDK_OLD, SDK_NEW = "analytics-sdk 4.0.1", "analytics-sdk 4.1.0"
SDK_MEAN_DAYS = 4.0                          # how fast devices update: exponential, mean 4 days
REFUND_START = datetime(2026, 11, 1)         # the 14-day money-back guarantee on web payments
REFUND_WINDOW_DAYS = 14
REFUND_FIRST = 0.6                           # of first payments on subscriptions that never renewed
REFUND_ANY = 0.07                            # of every other web payment, no questions asked


def layer_db(layer: str) -> Path:
    return V2 / f"layer_{layer}.duckdb"


def _u(key: str) -> float:
    """A uniform number in [0, 1) from a key, the same on every machine."""
    return int(hashlib.sha256(f"{C.SEED}:{key}".encode()).hexdigest()[:12], 16) / 16**12


def sdk_upgrades(con) -> list[tuple[str, datetime]]:
    devices = [d for (d,) in con.execute(
        "select distinct device_id from raw.events_mobile where platform = 'ios' and sdk_version = ? order by 1",
        [SDK_OLD]).fetchall()]
    out = []
    for d in devices:
        delay = -math.log(1 - _u(f"sdk:{d}")) * SDK_MEAN_DAYS
        out.append((d, SDK_START + timedelta(days=delay)))
    return out


def patch_events(con) -> int:
    con.execute("create temp table upgrades (device_id varchar, upgrade_at timestamp)")
    con.executemany("insert into upgrades values (?, ?)", sdk_upgrades(con))
    cols = [c for (c,) in con.execute("select column_name from information_schema.columns where table_schema = 'raw' "
                                      "and table_name = 'events_mobile' order by ordinal_position").fetchall()]
    assert cols == ["event_id", "device_id", "platform", "event_name", "event_time", "sdk_version"], cols
    con.execute(f"""
        create or replace table raw.events_mobile as
        select event_id, device_id, platform, event_name,
               case when bad then make_timestamp(epoch_us(event_time) * 1000) else event_time end as event_time,
               case when bad then '{SDK_NEW}' else sdk_version end as sdk_version
        from (select e.*, coalesce(e.platform = 'ios' and e.sdk_version = '{SDK_OLD}'
                                   and e.event_time >= u.upgrade_at, false) as bad
              from raw.events_mobile e left join upgrades u using (device_id))
        order by event_id""")
    return con.execute("select count(*) from raw.events_mobile where sdk_version = ?", [SDK_NEW]).fetchone()[0]


def refunds(con) -> list[tuple]:
    """Web payments from 1 Nov, refunded within 14 days: most first payments on subscriptions that never renewed,
    and some of the rest, no questions asked."""
    rows = con.execute("""
        with paid as (select i.*, row_number() over (partition by subscription_id order by created_at) as n,
                             count(*) over (partition by subscription_id) as k
                      from raw.stripe_invoices i where status = 'paid')
        select p.invoice_id, p.created_at, p.amount_paid_usd,
               p.n = 1 and p.k = 1 and s.ended_at is not null and s.ended_at <= p.period_end as never_renewed
        from paid p join raw.stripe_subscriptions s using (subscription_id)
        where p.created_at >= ?
        order by p.invoice_id""", [REFUND_START]).fetchall()
    end = datetime.combine(C.END + timedelta(days=1), datetime.min.time())
    out = []
    for inv, created, amount, never_renewed in rows:
        if _u(f"refund:{inv}") >= (REFUND_FIRST if never_renewed else REFUND_ANY):
            continue
        at = (created + timedelta(days=1 + _u(f"refund_day:{inv}") * (REFUND_WINDOW_DAYS - 1))).replace(microsecond=0)
        if at < end:
            rid = "re_" + hashlib.sha256(f"{C.SEED}:re:{inv}".encode()).hexdigest()[:12]
            out.append((rid, inv, at, amount, "requested_by_customer", "succeeded"))
    return out


def patch_refunds(con) -> int:
    con.execute("""create or replace table raw.stripe_refunds (refund_id varchar, invoice_id varchar,
                   created_at timestamp, amount_usd decimal(12, 2), reason varchar, status varchar)""")
    rows = refunds(con)
    con.executemany("insert into raw.stripe_refunds values (?, ?, ?, ?, ?, ?)", rows)
    return len(rows)


def add_refunds_mart(con) -> None:
    con.execute("""
        create or replace table marts.fct_refunds as
        select r.refund_id, 'stripe' as rail, p.payment_id, p.subscription_id, p.user_id, p.plan,
               r.created_at as refunded_at, cast(r.created_at as date) as refunded_date,
               r.amount_usd, p.tax_usd, p.net_usd
        from raw.stripe_refunds r join marts.fct_payments p on p.payment_id = r.invoice_id
        where r.status = 'succeeded'
        order by r.refund_id""")


def run_dbt() -> None:
    dbt = str(Path(sys.executable).parent / "dbt")
    env = {**os.environ, "CW_WAREHOUSE": str(WAREHOUSE)}
    subprocess.run([dbt, "run", "--profiles-dir", ".", "--project-dir", ".", "--quiet",
                    "--target-path", str(V2 / "dbt_target"), "--log-path", str(V2 / "dbt_logs")],
                   cwd=ROOT / "dbt", env=env, check=True)


def build() -> dict:
    src = ROOT / "build" / "warehouse.duckdb"
    assert src.exists(), "build the warehouse first: python -m cw.tasks build"
    V2.mkdir(parents=True, exist_ok=True)
    for p in V2.glob("*.duckdb*"):
        p.unlink()
    shutil.copyfile(src, WAREHOUSE)
    con = duckdb.connect(str(WAREHOUSE))
    n_events = patch_events(con)
    n_refunds = patch_refunds(con)
    con.execute("checkpoint")
    con.close()
    run_dbt()
    con = duckdb.connect(str(WAREHOUSE))
    add_refunds_mart(con)
    con.execute("checkpoint")
    con.close()
    layers.build(WAREHOUSE, layer_db)
    return {"sdk_events_moved": n_events, "refunds": n_refunds}


def ensure() -> None:
    if not all(layer_db(x).exists() for x in ("raw", "modeled")):
        print("building the v2 warehouse:", build())


if __name__ == "__main__":
    print(build())
