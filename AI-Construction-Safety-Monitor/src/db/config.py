"""Database and evidence-file configuration, read from environment variables.

SAFETY_DB_URL        SQLAlchemy URL, e.g. mysql+pymysql://user:pass@127.0.0.1:3306/safety_monitor?charset=utf8mb4
                     Unset: persistence is disabled and incident endpoints return 503.
SAFETY_EVIDENCE_DIR  Directory for evidence images (default <project>/runs/evidence).
"""
import os
from functools import lru_cache
from pathlib import Path

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker

from db.models import Base

PROJECT = Path(__file__).resolve().parents[2]
DATABASE_URL_ENV = "SAFETY_DB_URL"
EVIDENCE_DIR_ENV = "SAFETY_EVIDENCE_DIR"
DEFAULT_EVIDENCE_DIR = PROJECT / "runs" / "evidence"


class Database:
    """Engine, session factory and evidence directory for one database."""

    def __init__(self, url, evidence_dir=DEFAULT_EVIDENCE_DIR):
        self.url = url
        is_sqlite = url.startswith("sqlite")
        options = {"pool_pre_ping": True}
        if is_sqlite:
            options["connect_args"] = {"check_same_thread": False}
        else:
            options["pool_recycle"] = 3600
        self.engine = create_engine(url, **options)
        if is_sqlite:
            @event.listens_for(self.engine, "connect")
            def _enable_foreign_keys(connection, _record):
                cursor = connection.cursor()
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.close()
        self.Session = sessionmaker(self.engine, expire_on_commit=False)
        self.evidence_dir = Path(evidence_dir)

    def create_schema(self):
        Base.metadata.create_all(self.engine)

    def ping(self):
        with self.engine.connect() as connection:
            connection.execute(text("SELECT 1"))

    def dispose(self):
        self.engine.dispose()


@lru_cache(maxsize=1)
def get_database():
    """The configured database, or None when SAFETY_DB_URL is not set. Does not connect."""
    url = os.environ.get(DATABASE_URL_ENV, "").strip()
    if not url:
        return None
    return Database(url, os.environ.get(EVIDENCE_DIR_ENV, "").strip() or DEFAULT_EVIDENCE_DIR)
