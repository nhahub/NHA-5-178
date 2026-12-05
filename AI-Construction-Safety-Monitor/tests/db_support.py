"""Isolated test database: a temporary SQLite file by default.

Set SAFETY_TEST_DB_URL to run the same tests against a MySQL/MariaDB server. The database
name must end in "_test" because its tables are dropped and recreated for every test.
"""
import os
import sys
import tempfile
from pathlib import Path

from sqlalchemy.engine import make_url

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from db.config import Database  # noqa: E402
from db.models import Base  # noqa: E402

TEST_URL_ENV = "SAFETY_TEST_DB_URL"


class TestDatabase:
    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        url = os.environ.get(TEST_URL_ENV, "").strip()
        if url:
            name = make_url(url).database or ""
            if not name.endswith("_test"):
                raise RuntimeError(f"Refusing to run tests against non-test database {name!r}")
        else:
            url = f"sqlite:///{Path(self.tmp.name, 'test.db').as_posix()}"
        self.database = Database(url, Path(self.tmp.name) / "evidence")
        Base.metadata.drop_all(self.database.engine)
        self.database.create_schema()

    def close(self):
        Base.metadata.drop_all(self.database.engine)
        self.database.dispose()
        self.tmp.cleanup()


def person(pid=1, box=(0, 0, 100, 200), kind="vest", confidence=0.8):
    """An associated person whose PPE of `kind` is MISSING with explicit negative evidence."""
    negative = {"helmet": "NoHelmet", "vest": "NoVest"}[kind]
    other = "vest" if kind == "helmet" else "helmet"
    return {"person_id": pid, "person_box": list(map(float, box)), "person_confidence": 0.9,
            f"{kind}_status": "MISSING", f"{other}_status": "UNKNOWN",
            "associated_ppe": [{"detection_id": 7, "class_name": negative, "confidence": confidence,
                                "box": [box[0] + 10.0, box[1] + 60.0, box[2] - 10.0, box[3] - 40.0],
                                "region_overlap": 0.9}],
            "explanations": {"helmet": [], "vest": []}}


def frame(index, people, status="ok"):
    return {"frame_index": index, "timestamp_seconds": index * 0.5, "status": status, "people": people}
