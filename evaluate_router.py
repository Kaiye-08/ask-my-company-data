"""How often does the router pick the right tool?

    python evaluate_router.py
"""
import csv

import router
from evaluate import with_retry

FILES = ["Explore_Nashik.pdf", "HR_Policy.pdf", "Annual_Report.pdf", "Scanned_Notice.pdf"]


def main():
    with open("eval/routing_questions.csv", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    correct = answered = 0
    for row in rows:
        tool = with_retry(router.route, row["question"], FILES)
        if tool is None:
            print(f"SKIPPED: {row['question']}")
            continue
        answered += 1
        correct += tool == row["tool"]
        if tool != row["tool"]:
            print(f"WRONG: {row['question']} -> {tool}")
    print(f"\nRouting accuracy: {correct}/{answered} ({len(rows) - answered} skipped)")


if __name__ == "__main__":
    main()
