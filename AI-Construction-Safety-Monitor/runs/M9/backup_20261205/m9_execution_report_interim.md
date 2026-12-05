# M9 Execution Report: Annotated Video retention and fresh end-to-end demo

Date: 2026-12-05 (local time UTC+2). Audience: Omar (project owner).

**Status of this report: INTERIM.** The read-only steps of the execution order are done:
1. retention audit;
2. retention dry run;
3. demo video inspection;
4. test backend and database verification.

Step 5 is "present findings and wait". **The demo has not been run**, because it needs your choice of video (section 4.3). Deletion is **not implemented**. This report will be completed after the demo runs.

---

## 1. Retention audit findings (details: `runs/M9/annotated_retention_audit.md`)

- **Storage:** outputs live only in `<SAFETY_ANNOTATED_DIR>/<job uuid>/` (test: `runs/test_env/annotated`) as `annotated.mp4`, `annotated.part.mp4`, `status.json` and `status.json.tmp`. The root is refused if it overlaps the upload or evidence directory. Uploads, `results.json`, evidence images and database rows are outside it.
- **Timestamps:** `status.json` `finished_at` is written once at completion by `_now()`, in UTC with a `Z` suffix. It is consistent and independent of the local timezone. On the live data it matches file times within 1 second. It is the right expiry basis; creation time, access time and database times are not.
- **Main risks:**
  - in-memory active renders;
  - regeneration of a *failed* output in the same folder (a race);
  - interrupted renders;
  - playback holding the file open (Windows);
  - look-alike `annotated.mp4` files elsewhere in `runs/`.

  All are handled by the design: run in-server under the service lock, rename to trash first, skip on error, manage only `<uuid>` folders.
- **Reachability:** under the rules in section 4 of the audit, cleanup **cannot** reach uploads, evidence, `results.json` or the database. A junction named like a job was not followed, and its target was untouched.

## 2. Dry-run candidates and exclusions

| Run | Entries | Would delete | Bytes | Kept | Excluded (active) | Skipped | Filesystem changed? |
|---|---|---|---|---|---|---|---|
| Live, `runs/test_env/annotated`, 2026-12-05T00:39:18Z | 4 | **0** | 0 | 4 (all ready, ages 0.008–0.017 d; earliest expiry 2026-12-12T00:14:27Z) | 0 | 0 | **No** |
| Synthetic 14-case tree (temporary folder), at 2026-12-12T00:00Z | 14 | 3 (expired ready, expired failed, ready with mp4 missing) | 1,189 | 1 | 2 (rendering; stale interrupted) | 8 (no status, unreadable, extra file, future time, time mismatch, junction, non-UUID folder, loose file) | **No** (tree hash identical) |

**Deletion implementation: still awaiting approval.** So are automatic cleanup and the backend restart needed to deploy it.

---

## 3. Test database and backend verification (all PASS)

| Check | Evidence | Result |
|---|---|---|
| Backend running | PID 13488 `uvicorn src.api.main:app` on 127.0.0.1:8000; `/health` returns `healthy, models_loaded true, database ok` | **PASS** |
| Exclusively `safety_monitor_test` | `SHOW PROCESSLIST` plus `netstat`: all 5 connections owned by PID 13488 have `db = safety_monitor_test`; none to `safety_monitor`. Startup guard: `PASS database name is exactly 'safety_monitor_test'`, `ALL STARTUP CHECKS PASS` | **PASS** |
| Annotated Video enabled | `GET /videos/1bc91c96…/annotated` returns `"enabled": true`; guard: `PASS SAFETY_ANNOTATED_DIR is runs/test_env/annotated` | **PASS** |
| Upload path isolated | Guard: `PASS SAFETY_UPLOAD_DIR resolves to the isolated path …\runs\test_env\uploads` and `is not, inside, or above the real directory …\runs\uploads`. Today's new jobs were stored under `runs/test_env/uploads/<job>/`. | **PASS** |
| Real database untouched | `CHECKSUM TABLE` on all 4 real tables is identical to every previous baseline (`sources 706998875`, `incidents 3746802015`, `evidence 3204235448`, `video_jobs 2537886794`). 19 incidents. **Incident #3: `confirmed`, reviewed 2026-12-02 22:30:34, untouched.** | **PASS** |

**Observed activity by others since the last report (not by this test run, which sent only GET requests):**
- 7 new test jobs (23 jobs total).
- Test incidents went from 29 to 62.
- **10 test incidents were confirmed through the dashboard:** #30, 38, 42, 56, 57, 58, 59, 60, 61, 62.
- One new 31-second video (`WhatsApp Video 2026-12-05 at 02.22.58.mp4`, jobs `74f0bdcc` and `1bc91c96`) produced **33 incidents**. This is the still-unfixed duplicate counting from M8.
- Backend log POST count: 46.

---

## 4. Demo video selection

### 4.1 Every video file available in the project (read-only probe: SHA-256, size, OpenCV metadata)

| SHA-256 (prefix) | Size (B) | Resolution | fps | Frames | Duration | Location(s) | Already in test database? |
|---|---|---|---|---|---|---|---|
| `2e633994b2a2f205` | 24,134,881 | 3840×2160 | 25.000 | 206 | 8.24 s | **`videos/8964295-uhd_3840_2160_25fps.mp4`** (project sample folder); `runs/uploads/205ebc4e…/` (real storage) | yes: source 4, 1 incident (#5, missing vest) |
| `85224cd19b7ac7f3` | 23,429,894 | 3840×2160 | 25.000 | 195 | 7.80 s | `runs/test_env/uploads/input_copies/…01_36_37.mp4`; 4 test job folders (2 named `EL_LOLO.mp4`); `runs/uploads/f5fc7285…/` | yes: source 7, 4 incidents |
| `b522f8ee756bc49f` | 77,455,449 | 3840×2160 | 29.970 | 382 | 12.75 s | `runs/uploads/8ded1644…/` (real storage only) | yes: source 9, 11 incidents |
| `8217047cc02211e3` | 5,270,198 | 1092×576 | 25.000 | 783 | 31.32 s | test jobs `74f0bdcc`, `1bc91c96` (yours, today) | yes: source 10, 33 incidents |
| `237572fd90efd0dd` | 1,361,987 | 608×342 | 25.000 | 333 | 13.32 s | test job `69600654` (yours, today) | yes: 0 incidents |
| `205809618ec69efe` | 12,585,636 | 1920×1080 | 59.940 | 4548 | 75.88 s | `runs/uploads/5b8cd3a5…/` (real storage only) | yes: 0 incidents |
| `df2f645caad8d90e` | 18,041,361 | 1920×1080 | 23.976 | 577 | 24.07 s | `runs/uploads/30f53f4e…/` (real storage only) | yes: 0 incidents |
| `4bcd06d8ec27fb86` | 42,634,887 | 1920×1080 | 29.970 | 490 | 16.35 s | `runs/uploads/0199ef07…/` (real storage only) | yes: 0 incidents |

All files are regular files; none is a link.

### 4.2 Proposed demo video

**`videos/8964295-uhd_3840_2160_25fps.mp4`**

| Property | Value |
|---|---|
| SHA-256 | `2e633994b2a2f205c3a68786bb33940889cbf614d6b01bf96cdefcf2045cd8e5` |
| Size | 24,134,881 B |
| Resolution | 3840×2160 |
| Frame rate | 25 fps |
| Frames | 206 |
| Duration | 8.24 s |
| Last modified | 2026-12-02 01:59 (local) |

Why this one:
- It is the project's own sample folder, not the real upload storage and not an existing job's file.
- It is within all upload limits (200 MiB, 5 min, ≤ 4096 px).
- It shows workers with PPE.
- It is short, so processing and rendering are quick.

**Safe use:** the browser or HTTP client only **reads** the file and sends its bytes. The server stores its own copy under `runs/test_env/uploads/<new job id>/`. The original is never moved, renamed or written, and its SHA-256 is checked before and after.

### 4.3 Blocker that needs your decision

**No video in the project is new to the test database.** Every file's SHA-256 matches a source that `safety_monitor_test` has already processed.

A demo with `videos/8964295…` therefore creates a **new job, new processing run, new results and a new annotated video**. But incident persistence deduplicates by file content, so the job will report **"0 new · 1 already recorded"**: it links to existing incident #5 instead of creating a new incident record.

Options:
- **A.** Run the demo with `videos/8964295…` and accept that the incident step shows "already recorded" (#5 is inspected, never reviewed).
- **B.** Provide a video that has never been processed, if you want the demo to create **new** incident records.

### 4.4 Demo steps prepared (NOT RUN)

| # | Step | How it will be done and verified | Status |
|---|---|---|---|
| 0 | Baseline | Snapshot of both databases (checksums, counts, every incident status), storage hash manifest, source video SHA-256, backend POST count | NOT RUN |
| 1 | Upload one video as a fresh job | Dashboard `#/videos`, file selected by headless Chrome (only `POST /videos`); record the new job id | NOT RUN |
| 2 | Processing completes | Poll `GET /videos/{id}` until `completed`, `rules_status complete`, processed = expected frames, 0 frame errors | NOT RUN |
| 3 | Worker and PPE detections | Read the new job's `results.json` (read-only): per-frame workers, Helmet/Vest status, PPE boxes | NOT RUN |
| 4 | Incidents, never reviewed | Job page and `GET /incidents?source_id=…`: `review_status unverified_model_output`; no confirm or dismiss request | NOT RUN |
| 5 | Generate the annotated video | Panel button (only `POST /videos/{id}/annotated`); poll until `ready` | NOT RUN |
| 6 | Browser playback and seeking | `<video>` plays; seek to several points; no media error | NOT RUN |
| 7 | Download the MP4 | Panel link (`?download=1`), saved to a temporary folder | NOT RUN |
| 8 | Integrity, duration, resolution, frame count | Download SHA-256 = server file; `Range` 206; OpenCV: 1280×720, 25 fps, 206 frames, 8.24 s; matches `status.json` `output` | NOT RUN |
| 9 | Original upload unchanged | SHA-256 of `videos/8964295…` and of the stored upload = job fingerprint, before and after | NOT RUN |
| 10 | After-checks | Real database identical; existing test rows and statuses unchanged; only the expected new test rows and files | NOT RUN |

The browser will block, at the protocol level, any request other than GET, the one `POST /videos` and the one `POST /videos/{id}/annotated`. Confirm, dismiss and retry are impossible.

---

## 5. Before/after integrity for this phase

| Item | Result |
|---|---|
| Project files changed | Only `runs/M9/annotated_retention_audit.md` and this report (`find -newer` after the dry runs: no changes) |
| Real database | Checksums identical; incident #3 untouched |
| Test database | Read-only `SELECT`s only; the test requests were GET only |
| Model, code | `best.pt` `949868ad…`, `yolov8n.pt` `f59b3d83…`, `video_worker.py` `879b4c77…`, `ppe_rules.py` `2398bb10…` unchanged; `annotated_video.py` `8534e422…`, `annotated_videos.py` `9dba1adc…` recorded as the pre-edit baseline |
| Annotated outputs | Listing identical before and after the live dry run |

## 6. Limitations and blockers

1. **Demo video choice (4.3).** It is waiting for your decision.
2. **Deletion, automatic cleanup and the backend restart** are waiting for approval.
3. The **backend is an unsupervised process from an earlier run**, and its startup guard script lives in a temporary folder. A restart (needed to deploy retention) requires a durable copy of the guard, with approval.
4. Duplicate video incidents (33 for one 31-second video) remain until the approved 5-second grouping is implemented.
5. 10 test incidents are now `confirmed` (your dashboard actions). The demo will not alter any review status.

---

## Appendix A: `retention_dryrun.py` (SHA-256 `276ce6a8a755c72be56409e2bcb7fe363369658663e96928516a44291811f41c`)

```python
"""M9 Annotated Video retention: DRY RUN ONLY. Never deletes, renames, creates or edits anything.

It reads the annotated-output root and reports, for every entry, whether a 7-day retention policy would expire it,
with the exact paths, timestamps, ages and reasons. Optionally it asks the running backend (GET only) for the
live in-memory state of each job, because an active render is only fully visible inside the server process.

Usage:
  python -B -I retention_dryrun.py --root <annotated root> [--days 7] [--now 2026-12-12T00:00:00Z]
         [--forbid <upload dir> --forbid <evidence dir>] [--api http://127.0.0.1:8000] [--json <out file>]
"""
import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
OUTPUT, PART, STATUS, STATUS_TMP = "annotated.mp4", "annotated.part.mp4", "status.json", "status.json.tmp"
KNOWN = {OUTPUT, PART, STATUS, STATUS_TMP}
ACTIVE = ("queued", "rendering")
MAX_CLOCK_SKEW = timedelta(days=1)   # status.json mtime vs finished_at must agree within this


def is_link(path):
    return os.path.islink(path) or (hasattr(os.path, "isjunction") and os.path.isjunction(path))


def parse_utc(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", value):
        return None
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def api_state(api, job_id):
    if not api:
        return None
    try:
        with urllib.request.urlopen(f"{api}/videos/{job_id}/annotated", timeout=10) as r:   # GET only
            return json.loads(r.read().decode("utf-8")).get("status")
    except urllib.error.HTTPError as exc:
        return f"http_{exc.code}"
    except Exception as exc:  # noqa: BLE001
        return f"unreachable ({type(exc).__name__})"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--now")
    ap.add_argument("--forbid", action="append", default=[])
    ap.add_argument("--api")
    ap.add_argument("--json")
    a = ap.parse_args()
    if a.days < 1:
        sys.exit("refused: --days must be >= 1")
    keep = timedelta(days=a.days)
    now = parse_utc(a.now) if a.now else datetime.now(timezone.utc).replace(microsecond=0)
    if now is None:
        sys.exit("refused: --now must look like 2026-12-12T00:00:00Z")
    raw_root = Path(a.root)
    report = {"mode": "DRY RUN - nothing is deleted or modified", "root": str(raw_root), "now_utc": now.isoformat(),
              "retention_days": a.days, "entries": []}

    # ---- root safety
    if not raw_root.exists():
        report["refused"] = "root does not exist"
    elif is_link(raw_root):
        report["refused"] = "root is a symlink or junction"
    elif not raw_root.is_dir():
        report["refused"] = "root is not a directory"
    else:
        root = raw_root.resolve()
        report["root_resolved"] = str(root)
        for f in a.forbid:
            other = Path(f).resolve()
            if root == other or other in root.parents or root in other.parents:
                report["refused"] = f"root overlaps a protected directory: {other}"
    if "refused" in report:
        return finish(report, a)

    for entry in sorted(os.scandir(root), key=lambda e: e.name):
        path = Path(entry.path)
        row = {"entry": entry.name, "path": str(path)}
        report["entries"].append(row)
        if is_link(path):
            row.update(decision="SKIP", reason="symlink or junction: never followed")
            continue
        if not entry.is_dir(follow_symlinks=False):
            row.update(decision="SKIP", reason="not a directory (only <job uuid> folders are managed)")
            continue
        if not UUID.match(entry.name):
            row.update(decision="SKIP", reason="folder name is not a job UUID")
            continue
        if path.resolve().parent != root:
            row.update(decision="SKIP", reason="resolves outside the root")
            continue
        children = list(os.scandir(path))
        unexpected = [c.name for c in children if c.name not in KNOWN or is_link(c.path) or not c.is_file(follow_symlinks=False)]
        files = {c.name: c for c in children if c.name in KNOWN and c.is_file(follow_symlinks=False) and not is_link(c.path)}
        row["files"] = [{"name": n, "bytes": c.stat(follow_symlinks=False).st_size,
                         "mtime_utc": datetime.fromtimestamp(c.stat(follow_symlinks=False).st_mtime, timezone.utc)
                         .replace(microsecond=0).isoformat()} for n, c in sorted(files.items())]
        if unexpected:
            row.update(decision="SKIP", reason=f"unexpected content {unexpected}: folder left untouched")
            continue
        if STATUS not in files:
            row.update(decision="SKIP", reason="no status.json: age cannot be established (log, never guess)")
            continue
        try:
            status = json.loads(Path(files[STATUS].path).read_text(encoding="utf-8"))
            if not isinstance(status, dict):
                raise ValueError("not an object")
        except (OSError, ValueError) as exc:
            row.update(decision="SKIP", reason=f"status.json unreadable ({type(exc).__name__}): never guess")
            continue
        st = status.get("status")
        row["status"] = st
        live = api_state(a.api, entry.name)
        if live is not None:
            row["live_api_status"] = live
        if st in ACTIVE or live in ACTIVE:
            req = parse_utc(status.get("requested_at"))
            stale = req is not None and now - req > keep
            row.update(decision="EXCLUDE", reason=("active render (queued/rendering)" if not stale else
                       "status says queued/rendering but requested more than the retention period ago: interrupted "
                       "render; only an in-server check under the service lock may treat it as expired"))
            continue
        if st not in ("ready", "failed"):
            row.update(decision="SKIP", reason=f"unknown status {st!r}")
            continue
        finished = parse_utc(status.get("finished_at"))
        row["finished_at"] = status.get("finished_at")
        if finished is None:
            row.update(decision="SKIP", reason="finished_at missing or malformed")
            continue
        if finished > now + timedelta(minutes=5):
            row.update(decision="SKIP", reason="finished_at lies in the future (clock problem)")
            continue
        status_mtime = datetime.fromtimestamp(files[STATUS].stat(follow_symlinks=False).st_mtime, timezone.utc)
        if abs(status_mtime - finished) > MAX_CLOCK_SKEW:
            row.update(decision="SKIP", reason=f"status.json mtime {status_mtime.replace(microsecond=0).isoformat()} "
                                               "disagrees with finished_at by more than 1 day")
            continue
        reference = max(finished, status_mtime)   # the later of the two: never expires early
        age = now - reference
        row.update(age_days=round(age.total_seconds() / 86400, 3), expires_at=(reference + keep).replace(microsecond=0).isoformat())
        if st == "ready" and OUTPUT not in files:
            row["note"] = "status ready but annotated.mp4 is missing (already removed?)"
        if age > keep:
            row.update(decision="WOULD DELETE",
                       reason=f"status={st}, finished_at={status.get('finished_at')}, age {row['age_days']} d > {a.days} d",
                       would_delete=[str(path / n) for n in sorted(files)] + [str(path) + "  (folder, once empty)"],
                       would_free_bytes=sum(f["bytes"] for f in row["files"]))
        else:
            row.update(decision="KEEP", reason=f"age {row['age_days']} d <= {a.days} d")
    return finish(report, a)


def finish(report, a):
    rows = report["entries"]
    report["summary"] = {
        "entries": len(rows),
        "would_delete": sum(r.get("decision") == "WOULD DELETE" for r in rows),
        "would_free_bytes": sum(r.get("would_free_bytes", 0) for r in rows),
        "keep": sum(r.get("decision") == "KEEP" for r in rows),
        "excluded_active": sum(r.get("decision") == "EXCLUDE" for r in rows),
        "skipped": sum(r.get("decision") == "SKIP" for r in rows),
        "refused": report.get("refused"),
    }
    text = json.dumps(report, indent=1)
    print(text)
    if a.json:
        Path(a.json).write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
```
