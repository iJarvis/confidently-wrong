"""The two analyst tools and their guards: run_sql and fetch_context."""

from __future__ import annotations

import datetime as dt
import decimal
import threading
import time
from pathlib import Path

import duckdb
import sqlglot
from sqlglot import exp

MAX_ROWS = 200
TIMEOUT_S = 20
DENY_FUNCS = ("read_", "glob", "sniff_csv", "getenv", "current_setting", "query_table", "query", "parquet_", "duckdb_secrets")
LAYER_SCHEMAS = {"raw": {"raw"}, "modeled": {"marts"}}
ALWAYS = {"information_schema", "pg_catalog"}


class ToolError(Exception):
    pass


def check_sql(sql: str, layer: str) -> None:
    try:
        stmts = [s for s in sqlglot.parse(sql, read="duckdb") if s is not None]
    except sqlglot.errors.ParseError as e:
        raise ToolError(f"Could not parse the query: {str(e).splitlines()[0]}") from None
    if len(stmts) != 1:
        raise ToolError("Send exactly one statement.")
    stmt = stmts[0]
    if not isinstance(stmt, exp.Query):
        raise ToolError("Only SELECT and WITH queries are allowed.")
    ctes = {c.alias_or_name.lower() for c in stmt.find_all(exp.CTE)}
    allowed = LAYER_SCHEMAS[layer] | ALWAYS
    for t in stmt.find_all(exp.Table):
        if not isinstance(t.this, exp.Identifier):
            raise ToolError("Table functions aren't allowed; query tables by name.")
        schema = (t.db or "").lower()
        if schema and schema not in allowed:
            raise ToolError(f"Schema '{schema}' isn't available. Use: {', '.join(sorted(LAYER_SCHEMAS[layer]))}.")
        if not schema and t.name.lower() not in ctes:
            raise ToolError(f"Qualify table '{t.name}' with its schema ({', '.join(sorted(LAYER_SCHEMAS[layer]))}).")
    for f in stmt.find_all(exp.Func):
        name = (f.sql_name() if not isinstance(f, exp.Anonymous) else f.name).lower()
        if name.startswith(DENY_FUNCS):
            raise ToolError(f"Function '{name}' isn't allowed.")


def _fmt(v) -> str:
    if v is None:
        return "NULL"
    if isinstance(v, float):
        return f"{v:.6g}" if abs(v) < 1e6 else f"{v:.2f}"
    if isinstance(v, decimal.Decimal):
        return format(v.normalize(), "f")
    if isinstance(v, (dt.date, dt.datetime)):
        return v.isoformat(sep=" ") if isinstance(v, dt.datetime) else v.isoformat()
    return str(v).replace("\t", " ").replace("\n", " ")


def run_sql(sql: str, db: Path, layer: str) -> tuple[str, int]:
    """Run one guarded query. Returns (text for the model, total row count)."""
    check_sql(sql, layer)
    con = duckdb.connect(str(db), read_only=True, config={"enable_external_access": False, "lock_configuration": True})
    timer = threading.Timer(TIMEOUT_S, con.interrupt)
    timer.start()
    try:
        res = con.execute(sql)
        cols = [d[0] for d in res.description]
        rows = res.fetchmany(MAX_ROWS)
        total = len(rows)
        while chunk := res.fetchmany(50_000):
            total += len(chunk)
    except duckdb.InterruptException:
        raise ToolError(f"Query timed out after {TIMEOUT_S} s.") from None
    except duckdb.Error as e:
        raise ToolError(str(e).strip()[:800]) from None
    finally:
        timer.cancel()
        con.close()
    lines = ["\t".join(cols)] + ["\t".join(_fmt(v) for v in r) for r in rows]
    note = f"\n({total} rows" + (f"; showing the first {MAX_ROWS})" if total > MAX_ROWS else ")")
    return "\n".join(lines) + note, total


def fetch_context(item_id: str, permitted: dict[str, dict]) -> str:
    it = permitted.get(item_id)
    if it is None:
        raise ToolError(f"No context item with id '{item_id}'.")
    text = it.get("body") or it["summary"]
    return f'<context id="{it["id"]}" type="{it["type"]}">\n{it["label"]}\n{text}\n</context>'


def timed(fn, *args):
    t0 = time.perf_counter()
    try:
        return fn(*args), None, round((time.perf_counter() - t0) * 1000)
    except ToolError as e:
        return None, str(e), round((time.perf_counter() - t0) * 1000)
