"""Score the RAG pipeline on a set of questions with known answers.

    python evaluate.py Explore_Nashik.pdf            # retrieval only
    python evaluate.py Explore_Nashik.pdf --answers  # also check answers
"""
import argparse
import csv
import time

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

import rag
from db import Base


def with_retry(fn, *args, tries=4):
    """Retry dropped connections and busy errors. Returns None if all tries fail."""
    for attempt in range(1, tries + 1):
        try:
            return fn(*args)
        except Exception as e:
            print(f"  attempt {attempt} failed: {type(e).__name__}")
            if attempt < tries:
                time.sleep(15 * attempt)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("pdf")
    parser.add_argument("--questions", default="eval/questions.csv")
    parser.add_argument("--k", type=int, default=5)
    parser.add_argument("--answers", action="store_true")
    args = parser.parse_args()

    engine = create_engine("sqlite://")  # in memory, separate from the app's data
    Base.metadata.create_all(engine)
    db = Session(engine)
    with open(args.pdf, "rb") as f:
        rag.index(db, 0, 0, args.pdf, rag.read_pages(f))

    with open(args.questions, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    ranks, correct, answered = [], 0, 0
    for row in rows:
        q = row["question"]
        pages = {int(p) for p in row["pages"].split(";") if p}
        if pages:  # retrieval is only scored for answerable questions
            found = with_retry(rag.retrieve, db, 0, q, args.k)
            if found is None:
                print(f"SKIPPED: {q}")
                continue
            rank = next((i for i, s in enumerate(found, 1) if s["page"] in pages), 0)
            ranks.append(rank)
            if not rank:
                print(f"MISSED PAGE: {q}")
        if args.answers:
            result = with_retry(rag.answer, db, 0, q)
            if result is None:
                print(f"SKIPPED: {q}")
                continue
            answered += 1
            text = result[0].lower()
            if row["expected"]:
                ok = any(e.lower() in text for e in row["expected"].split("|"))
            else:  # unanswerable: the model should say it does not know
                ok = "know" in text or "not mentioned" in text
            correct += ok
            if not ok:
                print(f"CHECK: {q}\n  -> {text[:200]}")

    print(f"\nHit rate@{args.k}: {sum(map(bool, ranks)) / len(ranks):.0%}")
    print(f"MRR: {sum(1 / r for r in ranks if r) / len(ranks):.2f}")
    if args.answers:
        print(f"Answer accuracy (keyword check): {correct}/{answered} "
              f"({len(rows) - answered} skipped)")


if __name__ == "__main__":
    main()