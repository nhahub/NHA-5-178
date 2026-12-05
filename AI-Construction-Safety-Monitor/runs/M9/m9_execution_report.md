# M9 Execution Report: Annotated Video retention and fresh end-to-end demo

Date: 2026-12-05 (local time UTC+2; times below are UTC unless marked). Audience: Omar (project owner).

**Status: FINAL for the approved M9 scope.**

| Decision you made | Outcome |
|---|---|
| 1. Demo: option A, `videos/8964295…`, "already recorded" accepted | **Done. Every demo step PASS** (section 8) |
| 2. Retention: implement with tests, Dry Run by default, no actual deletion | **Done.** 20 new tests; full suite 198 tests OK (1 skipped). Only dry runs on real data; would delete 0 |
| 3. Automatic cleanup | **Not enabled.** No startup run, no 6-hour schedule; nothing in `src` calls `cleanup()` |
| 4. Backend restart | **Done.** Permanent guard copy verified; test backend only; all checks PASS (section 6) |
| 5. Incident integrity (#30, 38, 42, 56–62) | **Investigated read-only** (section 3). Nothing was modified |

The interim version of this report is kept as `runs/M9/backup_20261205/m9_execution_report_interim.md` (SHA-256 `0e9206e2…`).

---

## 1. Retention audit findings (details: `runs/M9/annotated_retention_audit.md`)

- **Storage:** outputs live only in `<SAFETY_ANNOTATED_DIR>/<job uuid>/` (test: `runs/test_env/annotated`) as `annotated.mp4`, `annotated.part.mp4`, `status.json` and `status.json.tmp`. Uploads, `results.json`, evidence images and database rows are outside it.
- **Timestamps:** `status.json` `finished_at` is written once by `_now()` in UTC with a `Z` suffix. It is the expiry basis, together with the `status.json` file time (the later of the two counts).
- **Main risks handled:**
  - in-memory active renders;
  - the race when a failed output is regenerated in the same folder;
  - interrupted renders;
  - Windows playback holding the file open;
  - look-alike `annotated.mp4` files elsewhere.

## 2. Retention implementation (approved: Dry Run by default, no actual deletion)

### 2.1 Files

| File | Change | SHA-256 |
|---|---|---|
| `src/processing/annotated_video.py` | **Additive only** (+40 lines, 0 removed): new method `AnnotationService.cleanup(dry_run=True, …)` | before `8534e422f488fa1d425c3c85843af8dac53b86bcd8e4ef9dbc85333b481ab498`, after `a4bce47541b39348e22ce525a7439a82bc9c0b9612420bbc4164685fe4160a7c` |
| `src/processing/annotated_retention.py` | **New**: scanning, decisions, logging, trash and purge helpers, dry-run-only command line | `c7d6c63f7f46561e0a2f5112362dce744e36029c270a5d400a44c9a95f89ff84` |
| `tests/test_annotated_retention.py` | **New**: 20 tests | `937ded9bb3e04cd47d03789de18fcc41b284b83619e4ce0001252fc5bd2298f3` |
| Backup (before editing) | `runs/M9/backup_20261205/src/processing/annotated_video.py` + `SHA256SUMS.txt` | `8534e422…` (identical to the original) |

**Unchanged (verified by hash):**
- `src/api/annotated_videos.py` `9dba1adc…`
- `src/api/main.py` `9dfcb267…`
- `best.pt` `949868ad…`, `yolov8n.pt` `f59b3d83…`
- `video_worker.py` `879b4c77…`, `ppe_rules.py` `2398bb10…`

No database schema change and no migration. No UI change. No new HTTP endpoint.

### 2.2 Behaviour

- **`cleanup()` defaults to `dry_run=True`.** The retention period comes from `SAFETY_ANNOTATED_RETENTION_DAYS` (default 7, integer ≥ 1; an invalid value is refused).
- **Root safety.** The root is refused before any listing if:
  - it is missing, a symlink or junction, or not a directory;
  - it overlaps a protected directory (uploads, evidence).
- **Entries.** Only direct children named as a job UUID that are real directories are considered. Links and junctions are never followed. Any unknown file, subfolder or link inside means the folder is skipped and left untouched.
- **Age.** Age = now − later of (`finished_at`, `status.json` file time). Only `ready` or `failed` outputs can expire. A folder is skipped if its status is missing or unreadable, or if a timestamp is in the future or inconsistent.
- **Active jobs are excluded.** That covers jobs in the service's in-memory active set (read under the service lock) and jobs whose status says `queued` or `rendering`.
- **Logging.** Every candidate is logged with its path, files, sizes, `finished_at`, age, expiry time, decision and reason, followed by a summary line. Logger: `safety_monitor.annotated_video.retention`.
- **Deleting mode (`dry_run=False`): exists in code, but nothing calls it.**
  1. Under the service lock, each candidate is evaluated again.
  2. The folder is renamed to `.trash-<uuid>-<time>`.
  3. Only the four known regular files are removed, then the empty folder.

  An open file (Windows) means "skip, retry next run"; nothing fails.
- **Command line: dry run only.** `python -B -m processing.annotated_retention --root … [--days] [--now] [--forbid …] [--json]`, run from `src`. It has no option to delete.

### 2.3 Tests

**`tests/test_annotated_retention.py`: 20 tests, all in system temporary folders.** Results: OK, 1 skipped. The skipped test is the file-symlink case, which needs a Windows privilege; a junction test covers the same rule.

Covered:
- Every decision case.
- A dry run leaves the tree unchanged (hash before and after).
- The exact 7-day boundary.
- The later timestamp wins.
- A junction at root level and one inside a job folder are never followed.
- Root refusals.
- Deleting mode on synthetic folders only:
  - only expired known files are removed;
  - an active job is excluded;
  - the recheck under the lock works;
  - a file open for playback is skipped, then retried;
  - status reads `none` after removal;
  - leftover trash with unknown content is kept;
  - a concurrent reservation is respected.
- The command line.
- **No automatic cleanup:** a test asserts that no `.cleanup(` call exists anywhere in `src`.

**Full backend suite** (`python -B -m unittest discover -s tests`, database environment unset): **Ran 198 tests, OK (skipped=1)**, exit 0. No residue in the project.

**How "no actual deletion during testing" was applied:**
- The deleting code path was exercised **only on synthetic folders the tests create in the system temp directory**.
- **No real or test annotated output was deleted.**
- Every run against `runs/test_env/annotated` was a dry run, and its listing was compared before and after.

## 3. Incident integrity: #30, 38, 42, 56–62 (read-only)

Nothing was confirmed, dismissed, reset or modified. Sources: `SELECT`s on `safety_monitor_test` and the backend access log.

| Fact | Evidence |
|---|---|
| Origin | All 10 come from source 10 (`WhatsApp Video 2026-12-05 at 02.22.58.mp4`), job `74f0bdcc`, created 2026-12-05 00:25:30 |
| Confirmed | Between 00:28:30 and 00:30:18, in this order: 30, 62, 61, 60, 59, 58, 38, 42, 56, 57 |
| Reviewer | `reviewed_by` = "Unnamed reviewer (dashboard)", the dashboard's anonymous-reviewer constant (`frontend/src/pages/IncidentDetail.jsx:9`); no notes |
| Request pattern | For each incident, the same sequence: `GET /incidents/{id}`, then the evidence image, then `OPTIONS` (browser CORS preflight), then `POST /incidents/{id}/confirm` 200. Requests came from loopback, 5–49 s apart: **a person using the dashboard in a browser** |
| Not by this test run | The test scripts sent no confirm, dismiss or reset requests. No dismiss requests appear in the log at all |
| Current statuses | Test database: 10 `confirmed`, 52 `unverified_model_output`. Unchanged by the demo (diff of all 62 ids and statuses before and after: identical) |
| Limitation | No authentication exists, so the log cannot identify *who* clicked; only that it was the dashboard on this machine |

## 4. Dry-run candidates and exclusions (real data, nothing deleted)

| Run | Entries | Would delete | Kept | Excluded (active) | Skipped | Root changed? |
|---|---|---|---|---|---|---|
| Temporary tool, 00:39:18Z | 4 | **0** | 4 | 0 | 0 | No |
| New module, 00:53:53Z | 4 | **0** | 4 | 0 | 0 | No |
| New module after the demo, 00:58:30Z | 5 | **0** (0 B) | 5 | 0 | 0 | **No** (listing of names, sizes and times identical) |
| Synthetic 14-case tree (temporary folder) at a fixed 2026-12-12T00:00Z | 14 | 3 | 1 | 2 | 8 | No (tree hash identical) |

After-demo detail (all `ready`, all KEEP):

| Job | Expires at (UTC) |
|---|---|
| `9be96423` | 2026-12-12T00:14:27Z |
| `69600654` | 2026-12-12T00:15:07Z |
| `74f0bdcc` | 2026-12-12T00:25:51Z |
| `1bc91c96` | 2026-12-12T00:27:29Z |
| `1d78d685` (demo) | 2026-12-12T00:57:50Z |

**Deletion on real outputs and automatic cleanup (startup + every 6 hours) are still awaiting approval.** Today nothing in the running application calls `cleanup()`, in either mode.

## 5. Startup guard: permanent copy and verification

- **Copy:** `runs/M9/startup_guard.py`, made with `cp -n` after checking that the target did not exist. SHA-256 `1787b6065ad99ae658ca534e39bade565d7c16927aebf6dccfadb29471d5f49b`, byte-identical to the temporary original (`cmp`).
- **What it checks:**
  - the database name is exactly `safety_monitor_test` on `127.0.0.1:3306`;
  - `SAFETY_EVIDENCE_DIR` and `SAFETY_UPLOAD_DIR` are set, resolve to `runs/test_env/{evidence,uploads}`, are not equal to, inside or above the real `runs/evidence` or `runs/uploads`, and exist;
  - `YOLO_AUTOINSTALL=false`.
- **What it does not check:** the Annotated Video settings. The launch command therefore adds an inline check that `SAFETY_ANNOTATED_VIDEO=1` and that `SAFETY_ANNOTATED_DIR` resolves to `runs/test_env/annotated`.
- **Behaviour verified without starting a server:**

| Case | Result | Exit code |
|---|---|---|
| Correct test environment | `ALL STARTUP CHECKS PASS` | 0 |
| Database `safety_monitor` (real) | ABORT, 1 failed | 1 |
| Upload directory = real `runs/uploads` | ABORT, 2 failed | 1 |
| Evidence directory = real `runs/evidence` | ABORT, 2 failed | 1 |
| Upload directory unset | ABORT, 5 failed | 1 |
| `YOLO_AUTOINSTALL=true` | ABORT, 1 failed | 1 |
| Database host `10.0.0.5` | ABORT, 1 failed | 1 |

## 6. Backend restart (test backend only)

**Pre-checks:**
- all 23 test jobs `completed`;
- all 4 annotated outputs `ready`;
- the process was confirmed to be PID 13488 (`uvicorn src.api.main:app … --port 8000`), with no child processes.

**Restart:**
- Only PID 13488 was stopped.
- The new process is **PID 36448**, launched as: environment exported, then `runs/M9/startup_guard.py`, then the annotated-settings check, then `uvicorn src.api.main:app --host 127.0.0.1 --port 8000 --workers 1`.
- `SAFETY_TEST_DB_URL` and `SAFETY_ANNOTATED_RETENTION_DAYS` were unset.
- MariaDB and Vite were not touched.

| Post-restart check | Evidence | Result |
|---|---|---|
| Guard | `ALL STARTUP CHECKS PASS`, `PASS SAFETY_ANNOTATED_DIR is runs/test_env/annotated`, `PASS SAFETY_ANNOTATED_VIDEO=1` | **PASS** |
| Health | `{"status":"healthy","models_loaded":true,"database":"ok"}` | **PASS** |
| Database target | `SHOW PROCESSLIST` + `netstat`: every connection owned by PID 36448 has `db = safety_monitor_test`. After restart: 1 connection; after the demo: 5 connections, all on the test database. None on `safety_monitor` | **PASS** |
| Annotated Video enabled | `GET /videos/74f0bdcc…/annotated` returns `"enabled": true, "status": "ready"` | **PASS** |
| Real database unchanged | `CHECKSUM TABLE`: `sources 706998875`, `incidents 3746802015`, `evidence 3204235448`, `video_jobs 2537886794`, identical to every baseline. Incident #3 `confirmed`, 2026-12-02 22:30:34 | **PASS** |
| New code on disk | `annotated_video.py` `a4bce475…`, `annotated_retention.py` `c7d6c63f…` (loaded at process start; inert until called) | **PASS** |

## 7. Demo video

`videos/8964295-uhd_3840_2160_25fps.mp4`:

| Property | Value |
|---|---|
| SHA-256 | `2e633994b2a2f205c3a68786bb33940889cbf614d6b01bf96cdefcf2045cd8e5` |
| Size | 24,134,881 B |
| Format | 3840×2160, 25 fps, 206 frames, 8.24 s |
| Last modified | 2026-12-02 01:59:01 (local) |

As agreed (option A), its content is already test source 4, so incident deduplication reports "already recorded".

## 8. End-to-end demo: results

**How it was run:**
- Headless Chrome on the real dashboard (`http://127.0.0.1:5173`) against the guarded test backend.
- The script is the temporary folder's `m9demo/demo.mjs`.
- At the protocol level it allowed GET/HEAD/OPTIONS plus **exactly one** `POST /videos` and **exactly one** `POST /videos/{id}/annotated`.
- Allowed POSTs: exactly those two. Blocked: none were attempted. Backend log: exactly 2 POSTs since the restart (`POST /videos` 202, `POST /videos/1d78d685…/annotated` 202).
- Browser console errors: 0.

**New job: `1d78d685-c9fe-444f-a64c-a5a21f80529a`.**

| # | Step | Actual result | Status |
|---|---|---|---|
| 0 | Baseline | Snapshot (database checksums, counts, statuses; model and code hashes; storage manifest), list of all 62 test incident statuses, 86 files under `runs/test_env`, source video SHA-256 | **PASS** |
| 1 | Upload as a fresh job | File chosen in the dashboard form, "Upload and process"; uploaded in 0.8 s; the page moved to `#/videos/1d78d685…` | **PASS** |
| 2 | Processing completes | `completed` after 8.9 s; `rules_status complete`; **processed 17 / expected 17** (2 fps sampling of 8.24 s); decoded 206; **0 frame errors**; source metadata 3840×2160, 25 fps, 206 frames | **PASS** |
| 3 | Worker and PPE detections | `results.json` (read-only): 17 frames all `ok`, 2 workers in every frame. PPE detections: Helmet 34, Vest 17, NoVest 17. Per-worker status: worker 1: helmet present in 17/17, vest missing in 15 and present in 2. Worker 2: vest present in 15 and missing in 2; helmet present in 15 and UNKNOWN in 2 | **PASS** (detections present and consistent; model output, not verified ground truth) |
| 4 | Incidents, not reviewed | Job: detected 1, **0 new, 1 already recorded** (expected). Links to existing incident **#5** (source 4, `missing_vest`, `unverified_model_output`), unchanged. No new incident rows (max id still 62). No confirm or dismiss request was made | **PASS** |
| 5 | Generate Annotated Video | Panel button; `ready` 7.3 s after the click (render 6.8 s). Panel: 1280 × 720, 25 fps (206 frames, original rate), analysed / held / not analysed 17 / 189 / 0, 20.8 MiB, no audio | **PASS** |
| 6 | Browser playback and seeking | Video metadata: 1280×720, duration 8.24 s, no media error. Playback advanced from 0 to 1.50 s in 1.5 s. Seeks to 5.0, 1.2, 0.2 and 7.5 s each landed exactly (4–43 ms). Video requests used `Range`, with 5 responses of 206 | **PASS** |
| 7 | Download MP4 | "Download MP4" link: `8964295-uhd_3840_2160_25fps_annotated.mp4`, 21,811,499 B (`?download=1`, 200) | **PASS** |
| 8 | Integrity, duration, resolution, frame count | Download SHA-256 `0b65d03559279e133301bacdb76820884e9530136b810497532d4424551d9f2f` = server file `runs/test_env/annotated/1d78d685…/annotated.mp4`. A `Range: bytes=0-1023` request returns `206`, `content-range: bytes 0-1023/21811499`, `video/mp4`. OpenCV on the download: **1280×720, 25.0 fps, 206 frames reported and 206 decoded (0 bad), 8.240 s, h264**. All match `status.json` `output` (frames 206, readback 206, bytes 21,811,499) | **PASS** |
| 9 | Original video unchanged | `videos/8964295…` SHA-256 and size/mtime identical before and after (`2e633994…`, 24,134,881 B, 2026-12-02 01:59:01). The stored copy `runs/test_env/uploads/1d78d685…/8964295….mp4` has SHA-256 `2e633994…`, equal to the job fingerprint | **PASS** |
| 10 | After-checks | See section 9 | **PASS** |

## 9. Before/after integrity (whole M9 execution)

| Item | Before | After | Result |
|---|---|---|---|
| Real database (4 tables) | `706998875 / 3746802015 / 3204235448 / 2537886794`, 5/19/19/6 rows | identical | **Unchanged** |
| Real incident #3 | `confirmed`, 2026-12-02 22:30:34 | identical | **Unchanged** |
| Test `sources`, `incidents`, `evidence` | `3123465292 / 1866309121 / 1934943643`, 10/62/62 rows | identical | **Unchanged** |
| Test incident statuses (all 62 ids) | 10 confirmed, 52 unverified | identical (diff empty) | **Unchanged** |
| Test `video_jobs` | `2759707144`, 23 rows | `2757955198`, 24 rows | **+1 row: the demo job (expected)** |
| `runs/test_env` files | 86 | 90 | **+4 (expected):** `uploads/1d78d685…/{8964295….mp4, results.json}`, `annotated/1d78d685…/{annotated.mp4, status.json}`. Nothing removed or modified |
| Models, detection code, `main.py`, `annotated_videos.py` | hashes in section 2.1 | identical (snapshot diff) | **Unchanged** |
| Original demo video | `2e633994…` | identical | **Unchanged** |
| Existing annotated outputs (4) | listing | identical (plus the new folder) | **Unchanged** |
| Project files written in M9 | — | the 3 retention files (section 2.1), backup folder `runs/M9/backup_20261205/`, `runs/M9/startup_guard.py`, the two M9 reports | As approved |

The snapshot diff (230 lines) showed only the `video_jobs` checksum and count and the two new upload files. Nothing else differed.

## 10. Limitations and open items

1. **Deletion on real outputs and automatic cleanup (startup and every 6 hours) are not enabled.** Both are awaiting your decision after you review this dry-run output. Wiring them in will need an edit to start the scheduler and a backend restart.
2. **Incident step of the demo.** As agreed, it shows "already recorded" (#5), not new incidents. Creating new incidents in a demo needs a video the test database has never seen.
3. **Detections are model output.** Step 3 checks that detections exist and are consistent. It does not check that they are correct; for example, worker 1's vest is reported missing in 15 of 17 frames, which a person must review.
4. **Harmless log noise.** The backend log has two `ConnectionResetError [WinError 10054]` tracebacks from Python's asyncio Windows transport. They occurred while the browser aborted Range requests during seeking. All responses were 200/206, and the app code is not involved.
5. **Duplicate video incidents** (for example 33 for one 31-second video) remain until the approved 5-second grouping is implemented. That is not in this scope.
6. **No authentication**, so the 10 confirmations can be attributed to a dashboard browser on this machine but not to a person.
7. **The backend is a background process started by this test run** (PID 36448). Its output goes to a temporary log file. Restarting it later should use `runs/M9/startup_guard.py` plus the annotated-settings check (section 6).
8. **Temporary artifacts.** The demo artifacts (screenshots, `demo_result.json`, the downloaded MP4, dry-run JSON) are in a temporary folder outside the project (`…/m9demo/`). Their key values are reproduced in this report.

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
