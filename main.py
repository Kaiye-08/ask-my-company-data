"""FastAPI backend."""
import hashlib
import io
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.security import OAuth2PasswordRequestForm
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import auth
import rag
import router
import sqltool
from db import Chunk, Document, Usage, User, get_db, init_db

STATIC = Path(__file__).parent / "static"
MAX_BYTES = 10 * 1024 * 1024
MAX_CHUNKS = 500
# Daily limits (per user, everyone together) to protect the free API quota.
LIMITS = {"ask": (30, 300), "upload": (10, 60)}
log = logging.getLogger("askdata")


@asynccontextmanager
async def lifespan(app):
    init_db()
    yield


app = FastAPI(title="Ask My Company Data", lifespan=lifespan)


app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/", include_in_schema=False)
def home():
    # Only allow scripts and styles from this server.
    return FileResponse(STATIC / "index.html",
                        headers={"Content-Security-Policy": "default-src 'self'"})


class Signup(BaseModel):
    username: str = Field(pattern=r"^[A-Za-z0-9_]{3,30}$")
    password: str = Field(min_length=8, max_length=72)


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=1000)


def use_quota(db, user_id, kind):
    """Record one request, or refuse it if a daily limit is reached."""
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    recent = select(func.count()).select_from(Usage).where(
        Usage.kind == kind, Usage.at > now - timedelta(days=1))
    per_user, total = LIMITS[kind]
    if db.scalar(recent.where(Usage.user_id == user_id)) >= per_user:
        raise HTTPException(429, "You've reached today's limit. Try again tomorrow.")
    if db.scalar(recent) >= total:
        raise HTTPException(429, "The demo is at today's limit. Try again tomorrow.")
    db.add(Usage(user_id=user_id, kind=kind, at=now))
    db.commit()


@app.post("/signup", status_code=201)
def signup(body: Signup, db: Session = Depends(get_db)):
    if len(body.password.encode()) > 72:
        raise HTTPException(422, "Password is too long")
    db.add(User(username=body.username, password_hash=auth.hash_password(body.password)))
    try:
        db.commit()
    except IntegrityError:
        raise HTTPException(409, "Username already taken")
    return {"username": body.username}


@app.post("/login")
def login(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.username == form.username))
    if not user or not auth.check_password(form.password, user.password_hash):
        raise HTTPException(401, "Wrong username or password")
    return {"access_token": auth.make_token(user.id), "token_type": "bearer"}


@app.post("/documents", status_code=201)
def upload(file: UploadFile, user: User = Depends(auth.current_user),
           db: Session = Depends(get_db)):
    data = file.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "File is larger than 10 MB")
    if not data.startswith(b"%PDF"):
        raise HTTPException(400, "Not a PDF file")
    sha = hashlib.sha256(data).hexdigest()
    if db.scalar(select(Document).where(Document.user_id == user.id, Document.sha == sha)):
        raise HTTPException(409, "You already uploaded this file")
    try:
        extracted = rag.extract(io.BytesIO(data))
    except Exception:
        log.exception("Could not read PDF")
        raise HTTPException(400, "PDF is damaged or password protected")
    scanned = sum(1 for _, _, scan in extracted if scan)
    if scanned > rag.MAX_SCANNED_PAGES:
        raise HTTPException(413, f"Too many scanned pages (limit {rag.MAX_SCANNED_PAGES})")
    if not scanned and not any(text.strip() for _, text, _ in extracted):
        raise HTTPException(400, "No text found in this PDF")

    use_quota(db, user.id, "upload")
    try:
        pages = rag.to_chunks(extracted)  # OCR happens here
        if not pages:
            raise HTTPException(400, "No text found in this PDF")
        if len(pages) > MAX_CHUNKS:
            raise HTTPException(413, "Document is too long")
        doc = Document(user_id=user.id, name=file.filename or "file.pdf",
                       sha=sha, chunks=len(pages))
        db.add(doc)
        db.flush()  # get doc.id; nothing is saved unless indexing succeeds
        rag.index(db, user.id, doc.id, doc.name, pages)
    except HTTPException:
        raise
    except Exception:
        log.exception("Indexing failed")
        db.rollback()
        raise HTTPException(502, "The AI service failed. Try again shortly.")
    db.commit()
    return {"id": doc.id, "name": doc.name, "chunks": doc.chunks}


@app.get("/documents")
def list_documents(user: User = Depends(auth.current_user), db: Session = Depends(get_db)):
    docs = db.scalars(select(Document).where(Document.user_id == user.id))
    return [{"id": d.id, "name": d.name, "chunks": d.chunks} for d in docs]


@app.delete("/documents/{doc_id}", status_code=204)
def delete_document(doc_id: int, user: User = Depends(auth.current_user),
                    db: Session = Depends(get_db)):
    doc = db.get(Document, doc_id)
    if doc is None or doc.user_id != user.id:
        raise HTTPException(404, "Document not found")
    db.execute(delete(Chunk).where(Chunk.doc_id == doc_id))
    db.delete(doc)
    db.commit()


def from_documents(db, user_id, question):
    try:
        text, sources = rag.answer(db, user_id, question)
    except Exception:
        log.exception("Answering failed")
        raise HTTPException(502, "The AI service failed. Try again shortly.")
    return {"answer": text, "sources": sources}


def from_data(question):
    try:
        sql = sqltool.write_sql(question)
    except Exception:
        log.exception("Writing SQL failed")
        raise HTTPException(502, "The AI service failed. Try again shortly.")
    if sql is None:
        raise HTTPException(400, "I can only read the sample data: departments, "
                                 "employees and sales.")
    if sql.upper() == "SCHEMA":
        return {"sql": "-- no query needed: this is the table layout",
                "columns": ["table", "columns"], "rows": sqltool.describe()}
    try:
        columns, rows = sqltool.run_query(sql)
    except sqltool.UnsafeQuery:
        log.warning("Rejected query: %r", sql)
        raise HTTPException(400, "That query was blocked or could not run.")
    return {"sql": sql, "columns": columns, "rows": rows}


@app.post("/chat")
def chat(body: Question, user: User = Depends(auth.current_user),
         db: Session = Depends(get_db)):
    """Pick the right tool, then answer."""
    use_quota(db, user.id, "ask")
    names = db.scalars(select(Document.name).where(Document.user_id == user.id)).all()
    try:
        tool = router.route(body.question, names)
    except Exception:
        log.exception("Routing failed")
        raise HTTPException(502, "The AI service failed. Try again shortly.")
    result = (from_data(body.question) if tool == "data"
              else from_documents(db, user.id, body.question))
    return {"tool": tool, **result}


@app.post("/ask")
def ask(body: Question, user: User = Depends(auth.current_user),
        db: Session = Depends(get_db)):
    use_quota(db, user.id, "ask")
    return from_documents(db, user.id, body.question)


@app.post("/ask-data")
def ask_data(body: Question, user: User = Depends(auth.current_user),
             db: Session = Depends(get_db)):
    use_quota(db, user.id, "ask")
    return from_data(body.question)
