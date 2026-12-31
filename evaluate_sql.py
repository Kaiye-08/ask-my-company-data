"""Execution accuracy: does the generated query return the same data as a correct one?

    python evaluate_sql.py
"""
import csv

import sqltool
from evaluate import with_retry


def clean(value):
    return round(value, 1) if isinstance(value, float) else value


def matches(expected, actual):
    """Same number of rows, each containing the expected values (extra columns are fine)."""
    if len(expected) != len(actual):
        return False
    left = [[clean(v) for v in row] for row in actual]
    for row in expected:
        found = next((r for r in left if all(clean(v) in r for v in row)), None)
        if found is None:
            return False
        left.remove(found)
    return True


def main():
    with open("eval/sql_questions.csv", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    correct = answered = 0
    for row in rows:
        sql = with_retry(lambda q: sqltool.write_sql(q) or "CANNOT", row["question"])
        if sql is None:
            print(f"SKIPPED: {row['question']}")
            continue
        answered += 1
        try:
            ok = matches(sqltool.run_query(row["reference_sql"])[1], sqltool.run_query(sql)[1])
        except sqltool.UnsafeQuery:
            ok = False
        correct += ok
        if not ok:
            print(f"CHECK: {row['question']}\n  -> {sql}")
    print(f"\nSQL execution accuracy: {correct}/{answered} ({len(rows) - answered} skipped)")


if __name__ == "__main__":
    main()
