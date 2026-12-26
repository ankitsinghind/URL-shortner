import os

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

# Reads variables from the .env file into your environment
load_dotenv()

# Looks for DATABASE_URL in .env/Render; falls back to local SQLite if not found
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./shortener.db")

# SQLAlchemy 2.1 defaults to psycopg3; explicitly use psycopg2 (matches psycopg2-binary)
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql+psycopg2://", 1)
elif DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg2://", 1)

# check_same_thread is only needed for SQLite, not PostgreSQL (Neon)
connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

engine = create_engine(DATABASE_URL, connect_args=connect_args)

# autocommit=False: changes are only saved when you explicitly call db.commit()
# autoflush=False: prevents SQLAlchemy from sending unfinished changes to the DB mid-query
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
