"""Annotated Video retention (M9): expire generated Annotated Video outputs after N days (default 7).

Scope and safety rules:
- Only folders named `<job uuid>` directly inside the annotated-output root are managed, and only the four file
  names the Annotated Video service itself writes (annotated.mp4, annotated.part.mp4, status.json,
  status.json.tmp). Uploads, results.json, evidence images and database rows are outside that root (the service
  refuses a root that overlaps the upload or evidence directory) and are never touched. No database access.
- Symlinks and junctions are never followed. A folder with any other content is left untouched.
- Age = now - the later of status.json's `finished_at` (UTC, written once when a render ends) and status.json's
  modification time. Missing, unreadable, future or inconsistent timestamps mean SKIP: never guess.
- Queued/rendering outputs are never expired here; deletion runs inside the server under the service lock
  (AnnotationService.cleanup), which also excludes every job active in memory.
- DRY RUN IS THE DEFAULT. Nothing in the application calls the deleting mode yet: there is no startup or
  scheduled cleanup and no HTTP endpoint. Deletion first renames the folder to `.trash-<uuid>-<time>` (fails on
  Windows while a file is open for playback: the folder is then skipped), then removes only the known files.
- Every candidate is logged with its path, finished_at, age and reason.

Command line (dry run only):
    python -B -m processing.annotated_retention --root <annotated root> [--days 7] [--now 2026-12-12T00:00:00Z]
                                                [--forbid <upload dir>] [--forbid <evidence dir>] [--json <file>]
"""
import argparse
import json
import logging
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

logger = logging.getLogger("safety_monitor.annotated_video.retention")

DEFAULT_RETENTION_DAYS = 7
RETENTION_ENV = "SAFETY_ANNOTATED_RETENTION_DAYS"
OUTPUT, PART, STATUS, STATUS_TMP = "annotated.mp4", "annotated.part.mp4", "status.json", "status.json.tmp"
KNOWN_FILES = frozenset({OUTPUT, PART, STATUS, STATUS_TMP})
ACTIVE_STATES = ("queued", "rendering")
TRASH_PREFIX = ".trash-"
MAX_CLOCK_SKEW = timedelta(days=1)
FUTURE_TOLERANCE = timedelta(minutes=5)
JOB_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
UTC_STAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")

WOULD_DELETE, KEEP, EXCLUDE, SKIP = "WOULD DELETE", "KEEP", "EXCLUDE", "SKIP"


class RetentionConfigError(ValueError):
    pass


def retention_days_from_env(environ=None):
    """SAFETY_ANNOTATED_RETENTION_DAYS as an integer >= 1 (default 7). Invalid values raise RetentionConfigError."""
    raw = (os.environ if environ is None else environ).get(RETENTION_ENV, "").strip()
    if not raw:
        return DEFAULT_RETENTION_DAYS
    try:
        days = int(raw)
    except ValueError:
        raise RetentionConfigError(f"{RETENTION_ENV} must be a whole number of days, got {raw!r}") from None
    if days < 1:
        raise RetentionConfigError(f"{RETENTION_ENV} must be at least 1, got {days}")
    return days


def is_link(path):
    path = os.fspath(path)
    return os.path.islink(path) or (hasattr(os.path, "isjunction") and os.path.isjunction(path))


def parse_utc(value):
    if not isinstance(value, str) or not UTC_STAMP.match(value):
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def utc_now():
    return datetime.now(timezone.utc).replace(microsecond=0)


def _stamp(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def check_root(root, protected=()):
    """Resolved root, or RetentionConfigError if it is missing, a link, not a directory or overlaps a protected dir."""
    raw = Path(root)
    if not raw.exists():
        raise RetentionConfigError(f"annotated root does not exist: {raw}")
    if is_link(raw):
        raise RetentionConfigError(f"annotated root is a symlink or junction: {raw}")
    if not raw.is_dir():
        raise RetentionConfigError(f"annotated root is not a directory: {raw}")
    resolved = raw.resolve()
    for item in protected:
        if item is None:
            continue
        other = Path(item).resolve()
        if resolved == other or other in resolved.parents or resolved in other.parents:
            raise RetentionConfigError(f"annotated root overlaps a protected directory: {other}")
    return resolved


def evaluate_entry(root, path, now, keep, is_active=lambda job_id: False):
    """Decision for one direct child of the (resolved) root. Reads only."""
    path = Path(path)
    row = {"entry": path.name, "path": str(path)}
    if path.name.startswith(TRASH_PREFIX):
        return {**row, "decision": SKIP, "reason": "pending trash folder of an earlier deletion"}
    if is_link(path):
        return {**row, "decision": SKIP, "reason": "symlink or junction: never followed"}
    if not path.is_dir():
        return {**row, "decision": SKIP, "reason": "not a directory (only <job uuid> folders are managed)"}
    if not JOB_UUID.match(path.name):
        return {**row, "decision": SKIP, "reason": "folder name is not a job UUID"}
    if path.resolve().parent != root:
        return {**row, "decision": SKIP, "reason": "resolves outside the annotated root"}
    try:
        children = list(os.scandir(path))
    except OSError as exc:
        return {**row, "decision": SKIP, "reason": f"folder could not be listed ({type(exc).__name__})"}
    unexpected = sorted(c.name for c in children
                        if c.name not in KNOWN_FILES or is_link(c.path) or not c.is_file(follow_symlinks=False))
    files = {c.name: c for c in children
             if c.name in KNOWN_FILES and not is_link(c.path) and c.is_file(follow_symlinks=False)}
    row["files"] = []
    for name in sorted(files):
        st = files[name].stat(follow_symlinks=False)
        row["files"].append({"name": name, "path": str(path / name), "bytes": st.st_size,
                             "mtime_utc": _stamp(datetime.fromtimestamp(st.st_mtime, timezone.utc))})
    if unexpected:
        return {**row, "decision": SKIP, "reason": f"unexpected content {unexpected}: folder left untouched"}
    if is_active(path.name):
        return {**row, "decision": EXCLUDE, "reason": "job is active in the Annotated Video service"}
    if STATUS not in files:
        return {**row, "decision": SKIP, "reason": "no status.json: age cannot be established"}
    try:
        status = json.loads(Path(files[STATUS].path).read_text(encoding="utf-8"))
        if not isinstance(status, dict):
            raise ValueError("status.json is not an object")
    except (OSError, ValueError) as exc:
        return {**row, "decision": SKIP, "reason": f"status.json unreadable ({type(exc).__name__})"}
    state = status.get("status")
    row["status"] = state
    if state in ACTIVE_STATES:
        return {**row, "decision": EXCLUDE, "reason": f"status.json says {state}: never expired by retention"}
    if state not in ("ready", "failed"):
        return {**row, "decision": SKIP, "reason": f"unknown status {state!r}"}
    finished = parse_utc(status.get("finished_at"))
    row["finished_at"] = status.get("finished_at")
    if finished is None:
        return {**row, "decision": SKIP, "reason": "finished_at missing or malformed"}
    if finished > now + FUTURE_TOLERANCE:
        return {**row, "decision": SKIP, "reason": "finished_at lies in the future (clock problem)"}
    status_mtime = datetime.fromtimestamp(files[STATUS].stat(follow_symlinks=False).st_mtime, timezone.utc)
    if abs(status_mtime - finished) > MAX_CLOCK_SKEW:
        return {**row, "decision": SKIP,
                "reason": f"status.json modified {_stamp(status_mtime)}, more than 1 day from finished_at"}
    reference = max(finished, status_mtime)
    age = now - reference
    row["age_days"] = round(age.total_seconds() / 86400, 3)
    row["expires_at"] = _stamp(reference + keep)
    row["bytes"] = sum(f["bytes"] for f in row["files"])
    if age > keep:
        return {**row, "decision": WOULD_DELETE,
                "reason": f"status {state}, finished_at {status.get('finished_at')}, age {row['age_days']} days "
                          f"> {keep.days} days"}
    return {**row, "decision": KEEP, "reason": f"age {row['age_days']} days <= {keep.days} days"}


def scan(root, retention_days=DEFAULT_RETENTION_DAYS, now=None, protected=(), is_active=lambda job_id: False):
    """Read-only report of what a cleanup would do. Never modifies anything."""
    if not isinstance(retention_days, int) or retention_days < 1:
        raise RetentionConfigError("retention_days must be an integer >= 1")
    now = now or utc_now()
    keep = timedelta(days=retention_days)
    resolved = check_root(root, protected)
    entries = [evaluate_entry(resolved, Path(e.path), now, keep, is_active)
               for e in sorted(os.scandir(resolved), key=lambda e: e.name)]
    report = {"root": str(resolved), "now_utc": _stamp(now), "retention_days": retention_days, "dry_run": True,
              "entries": entries}
    report["summary"] = summarize(entries)
    return report


def summarize(entries):
    count = lambda decision: sum(1 for e in entries if e["decision"] == decision)  # noqa: E731
    return {"entries": len(entries), "would_delete": count(WOULD_DELETE),
            "would_free_bytes": sum(e.get("bytes", 0) for e in entries if e["decision"] == WOULD_DELETE),
            "keep": count(KEEP), "excluded_active": count(EXCLUDE), "skipped": count(SKIP),
            "deleted": sum(1 for e in entries if e.get("deleted")),
            "delete_failed": sum(1 for e in entries if e.get("delete_error"))}


def log_report(report):
    for e in report["entries"]:
        if e["decision"] == WOULD_DELETE:
            for f in e.get("files", []):
                logger.info("Retention candidate %s (%d bytes): %s", f["path"], f["bytes"], e["reason"])
        elif e["decision"] in (SKIP, EXCLUDE):
            logger.info("Retention %s %s: %s", e["decision"].lower(), e["path"], e["reason"])
    logger.info("Retention %s: %s", "dry run" if report.get("dry_run", True) else "run", report["summary"])


def move_to_trash(root, entry, now):
    """Rename <root>/<uuid> to <root>/.trash-<uuid>-<time>. Raises OSError (e.g. a file open on Windows)."""
    source = Path(root) / entry
    target = Path(root) / f"{TRASH_PREFIX}{entry}-{now.strftime('%Y%m%dT%H%M%SZ')}"
    os.rename(source, target)
    return target


def purge_trash(root):
    """Remove the known files and the empty folder of every pending trash folder. Returns (removed, problems)."""
    removed, problems = [], []
    for e in os.scandir(root):
        if not e.name.startswith(TRASH_PREFIX) or is_link(e.path) or not e.is_dir(follow_symlinks=False):
            continue
        folder = Path(e.path)
        for child in os.scandir(folder):
            if child.name in KNOWN_FILES and not is_link(child.path) and child.is_file(follow_symlinks=False):
                try:
                    os.remove(child.path)
                    removed.append(child.path)
                except OSError as exc:
                    problems.append(f"{child.path}: {type(exc).__name__}")
            else:
                problems.append(f"{child.path}: unexpected content left in place")
        try:
            folder.rmdir()
        except OSError as exc:
            problems.append(f"{folder}: {type(exc).__name__}")
    for p in problems:
        logger.warning("Retention could not remove %s", p)
    return removed, problems


def main(argv=None):
    ap = argparse.ArgumentParser(description="Annotated Video retention report (dry run only; deletes nothing).")
    ap.add_argument("--root", required=True)
    ap.add_argument("--days", type=int, default=None, help=f"default: {RETENTION_ENV} or {DEFAULT_RETENTION_DAYS}")
    ap.add_argument("--now", help="evaluation time in UTC, e.g. 2026-12-12T00:00:00Z (default: now)")
    ap.add_argument("--forbid", action="append", default=[], help="protected directory (upload, evidence)")
    ap.add_argument("--json", help="also write the report to this file")
    args = ap.parse_args(argv)
    try:
        days = args.days if args.days is not None else retention_days_from_env()
        now = parse_utc(args.now) if args.now else None
        if args.now and now is None:
            raise RetentionConfigError("--now must look like 2026-12-12T00:00:00Z")
        report = scan(args.root, days, now, protected=args.forbid)
    except RetentionConfigError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    text = json.dumps(report, indent=1)
    print(text)
    if args.json:
        Path(args.json).write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
