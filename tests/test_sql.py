import types

import pytest

from test_api import client, login  # noqa: F401  (also sets up the environment)

import rag
import sqltool


@pytest.mark.parametrize("sql", [
    "DROP TABLE sales",
    "DELETE FROM sales",
    "UPDATE employees SET salary = 0",
    "INSERT INTO departments VALUES (9, 'x')",
    "CREATE TABLE t(x)",
    "SELECT 1; DELETE FROM sales",
    "WITH t AS (SELECT 1) DELETE FROM sales",
    "ATTACH DATABASE 'x.db' AS x",
    "PRAGMA table_info(sales)",
    "SELECT * FROM sqlite_master",
    "SELECT load_extension('x')",
    "SELECT randomblob(1000000000)",
    "WITH RECURSIVE r(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM r) SELECT sum(n) FROM r",
    "SELECT count(*) FROM sales a, sales b, sales c, sales d",
    "",
])
def test_unsafe_queries_are_blocked(sql):
    with pytest.raises(sqltool.UnsafeQuery):
        sqltool.run_query(sql)


def test_reads_work_and_rows_are_capped():
    assert sqltool.run_query("SELECT count(*) FROM employees")[1] == [[16]]
    assert len(sqltool.run_query("SELECT * FROM sales")[1]) == sqltool.MAX_ROWS


def test_ask_data_endpoint(client):  # noqa: F811
    h = login(client, "asha")

    def reply(text):
        rag._client.models.generate_content = lambda **kw: types.SimpleNamespace(text=text)
        return client.post("/ask-data", headers=h, json={"question": "q"})

    assert client.post("/ask-data", json={"question": "q"}).status_code == 401
    assert reply("```sql\nSELECT name FROM departments\n```").json()["rows"][0] == ["Enterprise Sales"]
    assert reply("DELETE FROM sales").status_code == 400
    assert reply("CANNOT").status_code == 400


def test_column_names_are_shown_without_running_model_sql(client):  # noqa: F811
    h = login(client, "asha")
    rag._client.models.generate_content = lambda **kw: types.SimpleNamespace(text="SCHEMA")
    rows = client.post("/ask-data", headers=h, json={"question": "columns?"}).json()["rows"]
    assert ["departments", "id (primary key), name"] in rows and len(rows) == 3
