"""Database management for the configured SAFETY_DB_URL.

    .venv\\Scripts\\python.exe src/db/manage.py init    create missing tables (existing tables are left untouched)
    .venv\\Scripts\\python.exe src/db/manage.py check   connect and list tables
"""
import argparse
import sys
from pathlib import Path

from sqlalchemy import inspect

PROJECT = Path(__file__).resolve().parents[2]
if str(PROJECT / "src") not in sys.path:
    sys.path.insert(0, str(PROJECT / "src"))

from db.config import get_database  # noqa: E402


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("init", "check"))
    args = parser.parse_args(argv)
    database = get_database()
    if database is None:
        parser.error("SAFETY_DB_URL is not set")
    if args.command == "init":
        database.create_schema()
    database.ping()
    tables = sorted(inspect(database.engine).get_table_names())
    print(f"Connected: {database.engine.url.render_as_string(hide_password=True)}")
    print(f"Tables: {', '.join(tables) or '(none)'}")
    print(f"Evidence directory: {database.evidence_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
