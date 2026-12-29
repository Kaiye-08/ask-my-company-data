# Ask My Company Data

Log in, upload PDFs and get answers with page citations. Each user sees only their own files.

## Run

1. Get a free API key at https://aistudio.google.com/apikey
2. Set up (Python 3.10+):

       python -m venv .venv
       source .venv/bin/activate        # Windows: .venv\Scripts\activate
       pip install -r requirements-dev.txt

3. In one terminal, start the backend:

       export GEMINI_API_KEY=your-key
       export SECRET_KEY=$(python -c "import secrets; print(secrets.token_hex(32))")
       uvicorn main:app

   PowerShell:

       $env:GEMINI_API_KEY="your-key"
       $env:SECRET_KEY=python -c "import secrets; print(secrets.token_hex(32))"
       uvicorn main:app

4. In a second terminal (with .venv activated): `streamlit run app.py`

API docs: http://localhost:8000/docs
Tests (no API key needed): `pytest`

The database is SQLite for now. PostgreSQL comes with the Docker setup.
Do not upload private documents on the free API tier.
