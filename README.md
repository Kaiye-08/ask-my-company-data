# Ask My Company Data

Log in, upload PDFs and get answers with page citations. Each user sees only their own files.

## Run with Docker

1. Copy `.env.example` to `.env` and fill in the three values.
2. `docker compose up --build`
3. Open http://localhost:8000

## Run without Docker

1. Get a free API key at https://aistudio.google.com/apikey
2. Set up (Python 3.10+):

       python -m venv .venv
       source .venv/bin/activate        # Windows: .venv\Scripts\activate
       pip install -r requirements-dev.txt

3. Start the app:

       export GEMINI_API_KEY=your-key
       export SECRET_KEY=$(python -c "import secrets; print(secrets.token_hex(32))")
       uvicorn main:app

   PowerShell:

       $env:GEMINI_API_KEY="your-key"
       $env:SECRET_KEY=python -c "import secrets; print(secrets.token_hex(32))"
       uvicorn main:app

4. Open http://localhost:8000

API docs: http://localhost:8000/docs
Tests (no API key needed): `pytest`

Docker Compose uses PostgreSQL with pgvector for the search index. Without Docker, SQLite is used.
Do not upload private documents on the free API tier.

Scanned pages (up to 10 per file) are read by Gemini as OCR.

## Ask the company database

Ask in plain English. A router picks your documents or the company database, and the answer says which it used. The generated SQL is shown with the result.

Safety: the data is made up and lives in a separate in-memory SQLite database with no user data. SQLite's authorizer allows only reads of three tables and a short list of functions, one statement at a time, with time, size and row limits.

Run the evaluations: `python evaluate_sql.py` and `python evaluate_router.py`

## Evaluation

30-question test set on one 27-page PDF (`eval/questions.csv`):

| Metric | Result |
|---|---|
| Retrieval hit rate@5 (28 answerable questions) | 100% |
| Retrieval MRR | 0.79 |
| Answer accuracy (keyword check) | 30/30 |

This is a small, simple test set. Harder multi-document questions are next.

Run: `python evaluate.py Explore_Nashik.pdf --answers`

**Live demo:** https://ask-my-company-data.onrender.com/
