"""Plain English -> SQL over a sample company database, with layered safety.

1. The data is a throwaway in-memory SQLite database. It holds no user data.
2. SQLite's authorizer allows only reading the three sample tables.
3. Only one statement runs, with a time limit, a size limit and a row limit.
"""
import random
import sqlite3
import time
from datetime import date, timedelta

from google.genai import types

import rag

MAX_ROWS = 50
TIME_LIMIT = 2.0  # seconds
TABLES = {"departments", "employees", "sales"}
FUNCTIONS = {"count", "sum", "total", "avg", "min", "max", "round", "abs", "coalesce",
             "ifnull", "nullif", "lower", "upper", "length", "substr", "trim", "like",
             "date", "datetime", "strftime", "julianday", "cast", "row_number", "rank",
             "dense_rank", "current_date", "current_timestamp", "iif", "group_concat"}

SCHEMA = """departments(id INTEGER, name TEXT)
employees(id INTEGER, name TEXT, department_id INTEGER, role TEXT,
          salary INTEGER, hired_on TEXT)          -- yearly salary in rupees
sales(id INTEGER, employee_id INTEGER, amount INTEGER, sold_on TEXT,
      region TEXT)                                 -- amount in rupees
Dates are TEXT as YYYY-MM-DD. Regions are North, South, East, West."""


# How the tables link to each other.
LINKS = {("employees", "department_id"): "departments.id",
         ("sales", "employee_id"): "employees.id"}


def describe():
    """Tables, columns and keys, read from our own fresh database (no model SQL)."""
    conn = build_database()
    try:
        rows = []
        for table in sorted(TABLES):
            columns = []
            for _, name, _, _, _, is_primary in conn.execute(f"PRAGMA table_info({table})"):
                if is_primary:
                    name += " (primary key)"
                elif (table, name) in LINKS:
                    name += f" (links to {LINKS[table, name]})"
                columns.append(name)
            rows.append([table, ", ".join(columns)])
        return rows
    finally:
        conn.close()


class UnsafeQuery(Exception):
    pass


def build_database(today=None):
    """Fresh made-up data each time, dated relative to today."""
    today = today or date.today()
    rnd = random.Random(7)  # same data on every run
    conn = sqlite3.connect(":memory:")
    conn.executescript("""
        CREATE TABLE departments(id INTEGER PRIMARY KEY, name TEXT);
        CREATE TABLE employees(id INTEGER PRIMARY KEY, name TEXT, department_id INTEGER,
                               role TEXT, salary INTEGER, hired_on TEXT);
        CREATE TABLE sales(id INTEGER PRIMARY KEY, employee_id INTEGER, amount INTEGER,
                           sold_on TEXT, region TEXT);
    """)
    departments = ["Enterprise Sales", "Retail Sales", "Online Sales", "Engineering"]
    conn.executemany("INSERT INTO departments VALUES (?, ?)", enumerate(departments, 1))
    names = ["Aarav", "Diya", "Kabir", "Meera", "Rohan", "Sara", "Vikram", "Isha",
             "Arjun", "Nisha", "Dev", "Tara", "Kiran", "Anaya", "Farhan", "Leela"]
    for i, name in enumerate(names, 1):
        dept = (i - 1) % 4 + 1
        conn.execute("INSERT INTO employees VALUES (?, ?, ?, ?, ?, ?)", (
            i, name, dept, "Manager" if i <= 4 else "Associate",
            rnd.randrange(400, 2000) * 1000,
            (today - timedelta(days=rnd.randrange(100, 1500))).isoformat()))
    sellers = [i for i in range(1, 17) if (i - 1) % 4 + 1 != 4]  # not Engineering
    conn.executemany(
        "INSERT INTO sales(employee_id, amount, sold_on, region) VALUES (?, ?, ?, ?)",
        [(rnd.choice(sellers), rnd.randrange(5, 500) * 1000,
          (today - timedelta(days=rnd.randrange(0, 365))).isoformat(),
          rnd.choice(["North", "South", "East", "West"])) for _ in range(600)])
    conn.commit()
    return conn


def _authorize(action, arg1, arg2, _db, _source):
    """Called by SQLite for everything a statement tries to do."""
    if action == sqlite3.SQLITE_SELECT:
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_READ and arg1 in TABLES:
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_FUNCTION and arg2.lower() in FUNCTIONS:
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY  # writes, PRAGMA, ATTACH, system tables, recursion...


def run_query(sql, today=None):
    """Run one read-only query. Returns (columns, rows)."""
    conn = build_database(today)
    try:
        conn.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 10_000)
        conn.set_authorizer(_authorize)
        deadline = time.monotonic() + TIME_LIMIT
        conn.set_progress_handler(lambda: time.monotonic() > deadline, 1000)
        cursor = conn.execute(sql)  # refuses more than one statement
        if cursor.description is None:
            raise UnsafeQuery("Only SELECT queries are allowed")
        columns = [c[0] for c in cursor.description]
        return columns, [list(row) for row in cursor.fetchmany(MAX_ROWS)]
    except (sqlite3.Error, sqlite3.Warning) as e:
        raise UnsafeQuery(str(e)) from e
    finally:
        conn.close()


def write_sql(question):
    """Ask the model for a query. Returns None if the data can't answer."""
    response = rag.generate(
        contents=question,
        config=types.GenerateContentConfig(system_instruction=(
            f"Write one SQLite SELECT query that answers the question.\n{SCHEMA}\n"
            f"Today is {date.today().isoformat()}. 'Last month' means the previous "
            "calendar month. Reply with only the SQL, no explanation. If asked which "
            "tables, columns or keys exist, reply exactly SCHEMA. If these tables "
            "cannot answer it, or it asks to change data, reply exactly CANNOT.")),
    )
    sql = (response.text or "").strip()
    sql = sql.removeprefix("```sql").removeprefix("```").removesuffix("```").strip()
    return None if not sql or sql.upper() == "CANNOT" else sql