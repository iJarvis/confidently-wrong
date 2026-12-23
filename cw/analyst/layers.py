"""Split the warehouse into one read-only DuckDB file per data layer.

The analyst only ever opens one of these, so a raw-layer run can't see the models (not even in
information_schema) and a modeled-layer run can't see the raw tables.
"""

from __future__ import annotations

from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[2]
WAREHOUSE = ROOT / "build" / "warehouse.duckdb"
LAYER_SCHEMAS = {"raw": ["raw"], "modeled": ["marts"]}


def layer_db(layer: str) -> Path:
    return ROOT / "build" / f"layer_{layer}.duckdb"


WORLDS = ("v1", "v2")


def world_db(layer: str, world: str = "v1") -> Path:
    """v1 is today's warehouse. v2 is the next test's copy with the two buried issues (cw/corpus/world.py)."""
    assert world in WORLDS, world
    return layer_db(layer) if world == "v1" else ROOT / "build" / "v2" / f"layer_{layer}.duckdb"


def build(warehouse: Path = WAREHOUSE, path_for=layer_db) -> None:
    for layer, schemas in LAYER_SCHEMAS.items():
        out = path_for(layer)
        out.unlink(missing_ok=True)
        con = duckdb.connect(str(out))
        con.execute(f"attach '{warehouse}' as wh (read_only)")
        n = 0
        for schema in schemas:
            con.execute(f"create schema {schema}")
            tables = con.execute(
                "select table_name from information_schema.tables "
                "where table_catalog = 'wh' and table_schema = ? and table_type = 'BASE TABLE' order by 1",
                [schema],
            ).fetchall()
            for (t,) in tables:
                con.execute(f"create table {schema}.{t} as select * from wh.{schema}.{t}")
                n += 1
        con.execute("detach wh")
        con.execute("checkpoint")
        con.close()
        print(f"{out.relative_to(ROOT)}: {n} tables")


if __name__ == "__main__":
    build()
