# Ask My Company Data

Ask questions in plain English about your PDFs or a company database. Answers from documents cite the page; answers from data show the SQL.

**Live demo:** https://ask-my-company-data.onrender.com/
*(Free hosting: the first visit may take a minute to wake up. Do not upload private documents.)*

![Screenshot of the app]
<img width="958" height="435" alt="Screenshot 2026-12-31 103106" src="https://github.com/user-attachments/assets/4468b68c-0b72-42b8-9994-d597c98be459" />

## Features

- **Document Q&A** with page citations, across multiple PDFs
- **OCR** for scanned pages (up to 10 per file)
- **Text-to-SQL** over a sample company database
- **Routing**: the model picks documents or database for each question
- **Accounts**: hashed passwords, and each user sees only their own files
- **Limits and fallbacks**: daily usage caps, and backup models when one is busy

## How it works

```mermaid
flowchart LR
    Q[Question] --> R{Router}
    R -->|documents| S[Search the user's chunks<br>Postgres + pgvector]
    S --> A[Gemini answers<br>with page citations]
    R -->|data| W[Gemini writes SQL]
    W --> G[Read-only checks]
    G --> D[(Sample database)]
```

PDFs are split into overlapping chunks and embedded. Small libraries (up to 120 chunks) are sent to the model in full, because top-k search missed items on "list everything" questions. Larger ones are searched by similarity.

**Stack:** Python, FastAPI, PostgreSQL + pgvector, Gemini API, plain HTML/CSS/JavaScript, Docker, Render and Neon.

## SQL safety

Model-written SQL is not trusted.

- It runs on a separate in-memory SQLite database of made-up data, with no user data.
- SQLite's authorizer allows only reads of three tables and a short list of functions.
- One statement per question, with time, size and row limits.

## Evaluation

| Test | Questions | Result |
|---|---|---|
| Retrieval hit rate@5 | 28 | 100% |
| Retrieval MRR | 28 | 0.79 |
| Text-to-SQL execution accuracy | 12 | 12/12 |
| Tool routing accuracy | 20 | 20/20 |

These test sets are small and were written alongside the app. Retrieval uses a single 27-page PDF, so treat the results as a sanity check, not a benchmark.

```bash
python evaluate.py Explore_Nashik.pdf --answers
python evaluate_sql.py
python evaluate_router.py
```

## Limitations

- Text inside images on a page that also has typed text is not read.
- Complex tables can lose their layout.
- The database is sample data; you cannot connect your own.

## Run with Docker

1. Copy `.env.example` to `.env` and fill in the three values ([get a Gemini key](https://aistudio.google.com/apikey)).
2. `docker compose up --build`
3. Open http://localhost:8000

## Run without Docker

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
export GEMINI_API_KEY=your-key   # PowerShell: $env:GEMINI_API_KEY="your-key"
export SECRET_KEY=any-random-string-of-32-characters-or-more
uvicorn main:app
```

API docs are at `/docs`. Tests need no API key: `pytest`
