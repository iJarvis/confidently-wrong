import pytest

from cw.analyst import tools
from cw.analyst.layers import layer_db


@pytest.mark.parametrize("sql", [
    "select * from marts.dim_users limit 1",
    "with x as (select user_id from marts.dim_users) select count(*) from x",
    "select table_name from information_schema.tables",
    "select a.user_id from marts.dim_users a join marts.fct_trials t using (user_id) limit 1",
])
def test_allowed(sql):
    tools.check_sql(sql, "modeled")


@pytest.mark.parametrize("sql,msg", [
    ("select * from raw.events_web", "isn't available"),
    ("select * from read_csv('/etc/passwd')", "Table functions"),
    ("select * from read_parquet('x.parquet')", "Table functions"),
    ("copy marts.dim_users to 'x.csv'", "Only SELECT"),
    ("attach 'x.duckdb' as y", "Only SELECT"),
    ("select 1; select 2", "exactly one"),
    ("select getenv('HOME')", "isn't allowed"),
    ("select * from dim_users", "Qualify"),
])
def test_blocked(sql, msg):
    with pytest.raises(tools.ToolError, match=msg):
        tools.check_sql(sql, "modeled")


def test_run_sql_caps_rows():
    text, total = tools.run_sql("select * from marts.dim_users", layer_db("modeled"), "modeled")
    assert total > 200
    assert len(text.splitlines()) == 1 + 200 + 1
    assert "showing the first 200" in text


def test_layers_are_separate():
    with pytest.raises(tools.ToolError):
        tools.run_sql("select count(*) from marts.dim_users", layer_db("raw"), "raw")
