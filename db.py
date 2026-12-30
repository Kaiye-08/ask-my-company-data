"""Users, documents and search chunks. SQLite by default; set DATABASE_URL for PostgreSQL."""
import os
from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import JSON, ForeignKey, Text, UniqueConstraint, create_engine, text
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

URL = os.getenv("DATABASE_URL", "sqlite:///app.db")
# Hosts such as Neon give "postgresql://"; tell SQLAlchemy to use psycopg 3.
if URL.startswith("postgresql://"):
    URL = URL.replace("postgresql://", "postgresql+psycopg://", 1)
engine = create_engine(URL, pool_pre_ping=True)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(unique=True)
    password_hash: Mapped[str]


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (UniqueConstraint("user_id", "sha"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    name: Mapped[str]
    sha: Mapped[str]
    chunks: Mapped[int]


class Chunk(Base):
    __tablename__ = "chunks"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(index=True)
    doc_id: Mapped[int] = mapped_column(index=True)
    source: Mapped[str]
    page: Mapped[int]
    text: Mapped[str] = mapped_column(Text)
    # A pgvector column on PostgreSQL, plain JSON on SQLite (local runs and tests).
    embedding = mapped_column(JSON().with_variant(Vector(), "postgresql"), nullable=False)


class Usage(Base):
    __tablename__ = "usage"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(index=True)
    kind: Mapped[str]
    at: Mapped[datetime] = mapped_column(index=True)


def init_db():
    if engine.dialect.name == "postgresql":
        with engine.begin() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    Base.metadata.create_all(engine)


def get_db():
    with Session(engine) as session:
        yield session
