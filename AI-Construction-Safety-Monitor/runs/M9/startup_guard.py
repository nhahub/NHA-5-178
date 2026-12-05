"""Abort the backend start unless it is configured for the isolated test environment only.

Usage: python startup_guard.py <project dir>; reads the same environment the backend will get.
Exit 0 only when every check passes.
"""
import os
import sys
from pathlib import Path

from sqlalchemy.engine import make_url

project = Path(sys.argv[1]).resolve()
expected = {
    "evidence": (project / "runs" / "test_env" / "evidence").resolve(),
    "uploads": (project / "runs" / "test_env" / "uploads").resolve(),
}
real = {"evidence": (project / "runs" / "evidence").resolve(), "uploads": (project / "runs" / "uploads").resolve()}
failures = []


def check(ok, message):
    print(("PASS " if ok else "FAIL ") + message)
    if not ok:
        failures.append(message)


url = os.environ.get("SAFETY_DB_URL", "")
try:
    parsed = make_url(url)
    check(parsed.database == "safety_monitor_test", f"database name is exactly 'safety_monitor_test' (got {parsed.database!r})")
    check((parsed.host, parsed.port) == ("127.0.0.1", 3306), f"database server is 127.0.0.1:3306 (got {parsed.host}:{parsed.port})")
except Exception as exc:  # noqa: BLE001
    check(False, f"SAFETY_DB_URL parses ({exc})")

for kind, env in (("evidence", "SAFETY_EVIDENCE_DIR"), ("uploads", "SAFETY_UPLOAD_DIR")):
    raw = os.environ.get(env, "").strip()
    check(bool(raw), f"{env} is set (no default storage directory)")
    path = Path(raw).resolve() if raw else None
    check(path == expected[kind], f"{env} resolves to the isolated path {expected[kind]} (got {path})")
    for other in real.values():
        check(path is not None and path != other and other not in path.parents and path not in other.parents,
              f"{env} is not, inside, or above the real directory {other}")
    check(path is not None and path.is_dir(), f"{env} exists")

check(os.environ.get("YOLO_AUTOINSTALL", "").lower() == "false", "YOLO_AUTOINSTALL=false")

if failures:
    print(f"ABORT: {len(failures)} check(s) failed; the backend will not start.")
    sys.exit(1)
print("ALL STARTUP CHECKS PASS")
