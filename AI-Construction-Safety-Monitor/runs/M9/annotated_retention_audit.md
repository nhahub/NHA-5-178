# M9: Annotated Video retention (7 days), read-only audit and dry run

Date: 2026-12-05 (local time UTC+2; all timestamps below are UTC unless marked local). Audience: Omar (project owner).

Status: **Phase 1 (audit) and Phase 2 (dry run) done. Deletion is NOT implemented and automatic cleanup is NOT enabled; both await your approval.**

Nothing in the project was changed for this audit except this file and `m9_execution_report.md`. The dry-run tool and its outputs are in the session scratchpad (`…/scratchpad/m9/`: `retention_dryrun.py`, `make_fixture.py`, `dryrun_live.json`, `dryrun_fixture.json`). The tool's full source is reproduced in the appendix, because that folder is temporary.

---

## 1. Storage structure (code: `src/processing/annotated_video.py`, `src/api/annotated_videos.py`)

| Item | Fact |
|---|---|
| Output root | `SAFETY_ANNOTATED_DIR`. The running test backend uses `runs/test_env/annotated` (guard log `PASS SAFETY_ANNOTATED_DIR is runs/test_env/annotated`). If unset, the default is `<upload dir parent>/annotated`. |
| Root isolation | `annotated_root()` refuses (HTTP 503) a root that equals, contains or lies inside the upload directory or the evidence directory. |
| Per job | `<root>/<job uuid>/`. `AnnotationService.job_dir()` resolves the path and refuses anything whose parent is not the root. |
| Generated files (the only four names the service writes) | `annotated.mp4` (final output); `annotated.part.mp4` (during rendering); `status.json` (state and metadata); `status.json.tmp` (a fraction of a second during an atomic status write). |
| Not in the root (never reachable) | Original uploads and `results.json` (`runs/test_env/uploads/<job>/`), evidence images (`runs/test_env/evidence/`), database rows. The service has no database access at all. |

**Current inventory (live, read-only):** 4 job folders, all created today by your new jobs: 147,932,263 bytes of video plus 2,538 bytes of `status.json` (147,934,801 bytes in total).

| Job | Files | Status | finished_at (UTC) |
|---|---|---|---|
| `9be96423-b9de-452b-a7f7-4204f1a08573` | `annotated.mp4` 19,584,168 B; `status.json` 637 B | ready | 2026-12-05T00:14:27Z |
| `69600654-bdc8-4550-8abc-f69d78793720` | `annotated.mp4` 8,228,471 B; `status.json` 631 B | ready | 2026-12-05T00:15:07Z |
| `74f0bdcc-5049-4f31-a3a3-8f748c5e7dfb` | `annotated.mp4` 60,059,812 B; `status.json` 635 B | ready | 2026-12-05T00:25:51Z |
| `1bc91c96-af60-42b5-9c8f-adc552319b3b` | `annotated.mp4` 60,059,812 B; `status.json` 635 B | ready | 2026-12-05T00:27:29Z |

## 2. How completion is recorded, and reliability

- `status.json` is written atomically (temporary file, then `os.replace`) at every state change: queued, then rendering, then ready or failed. Fields: `status`, `requested_at`, `started_at`, `finished_at`, `output.bytes` and frame counts, or `error`.
- **Every timestamp comes from one helper:** `_now()` = `time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())`. That is **UTC with an explicit `Z`**, one-second resolution, independent of the local timezone or daylight-saving time. This is consistent.
- `finished_at` is written once, when the render ends (ready or failed). Reads, playback and downloads never change it.
- Live check: for all 4 outputs, `finished_at` agrees with the file modification times to within 1 second (for example `74f0bdcc`: `finished_at` 00:25:51Z, `status.json` mtime 00:25:51Z, `annotated.mp4` mtime 00:25:50Z).
- Limitation: it is the system wall clock. A wrong clock or a clock jump would shift ages. The design guards against this (section 4: future timestamps are skipped, and file time and `finished_at` must agree).
- **Not reliable for retention:**
  - file creation time: on Windows it is the creation time of the `.part` file, so the render start;
  - file access time: playback changes it;
  - video-job times in the database: naive UTC, and not about the annotated output.

## 3. Risks: active rendering, concurrency, partial outputs

| Risk | Detail | Mitigation in the design |
|---|---|---|
| Active render | Jobs being queued or rendered are tracked **in memory** (`AnnotationService._active`) and mirrored in `status.json` (`queued`/`rendering`). Progress updates are memory-only. | Excluded. A standalone process can only see the file status, so the real deletion must run **inside the server process, under the service lock**. |
| Regenerating a **failed** output in the same folder | `start()` reserves the job in memory (under the lock), then later rewrites `status.json`. For a moment the folder still holds the **old** `failed` status with an old `finished_at`. A cleanup running outside the lock could delete the folder of a render that is just starting. | Hold the service lock across "check not active + rename to trash". `start()` waits for the lock; a rename that has already happened simply makes `start()` create a fresh folder. |
| A `ready` output is never regenerated | `start()` returns the existing ready result (HTTP 200). | Nothing to do. |
| Interrupted render (server stopped) | `status.json` stays `queued`/`rendering`, possibly with a partial `annotated.part.mp4`. After a restart the API reports `failed (interrupted)`. | Treated as active by the dry run. Expires only through the in-server check when `requested_at` is older than 7 days. |
| Playback or download at deletion time | `FileResponse` keeps `annotated.mp4` open while streaming. On Windows an open file cannot be deleted, and its folder cannot be renamed. There is a small gap between the "ready" check and the file being opened. | Rename the folder to `<root>/.trash-<uuid>-<time>` first. If the rename fails because the file is open, skip it and retry next run. After the rename the status reads `none` and the video URL returns 404 (not 500). The trash folder is deleted afterwards; leftovers are retried. |
| Partial or temporary files | `annotated.part.mp4` and `status.json.tmp` exist only during writes. A failed render removes its `.part` and `.mp4`. | Deleted only together with an expired folder; never on their own in a live folder. |
| Look-alike files elsewhere | `annotated.mp4` files exist in `runs/PPE/step5_video/*` and M1 evidence downloads under `runs/M6/…`. | Never matched by file name; only `<root>/<uuid>/` folders. |

## 4. Can cleanup reach uploads, evidence, results or the database?

No, provided the rules below are kept. They are verified by the dry run (section 5).

1. **Root:** must exist, must not be a symlink or junction, and is resolved. It is refused if it equals, contains or lies inside the upload or evidence directory (the same rule as `annotated_root()`).
2. **Entries:** only direct children whose name is a job UUID and that are real directories. Symlinks and junctions are never followed or entered. A child must re-resolve to `<root>/<uuid>`.
3. **Contents:** only the four known file names, all regular files. Any other file, subfolder or link means **the whole folder is left untouched**, and this is logged.
4. **Age:** `status.json` must be readable, with status `ready` or `failed` and a well-formed UTC `finished_at` that is not in the future. Its file time must agree within 1 day. Age = now − later of the two. Expired when age > 7 days.
5. **Never:** database access, `results.json`, anything under the upload or evidence directories, or a fallback guess when metadata is missing (skip and log instead).

## 5. Dry run (Phase 2): executed, zero changes

**Tool:** `retention_dryrun.py` (appendix). It only lists and reads.
- Optional `--api` performs GET requests against the backend, so jobs that are active in memory are also excluded.
- Optional `--forbid` names protected directories.
- Output is the exact paths, file sizes, file times, `finished_at`, age, expiry time, decision (WOULD DELETE / KEEP / EXCLUDE / SKIP) and the reason, plus a summary.

### 5.1 Live run on the test annotated root

`--root runs/test_env/annotated --days 7 --forbid runs/test_env/uploads --forbid runs/test_env/evidence --forbid runs/uploads --forbid runs/evidence --api http://127.0.0.1:8000`, at 2026-12-05T00:39:18Z:

| Job | Live API status | Age (days) | Expires at (UTC) | Decision |
|---|---|---|---|---|
| `1bc91c96…` | ready | 0.008 | 2026-12-12T00:27:29 | KEEP |
| `69600654…` | ready | 0.017 | 2026-12-12T00:15:07 | KEEP |
| `74f0bdcc…` | ready | 0.009 | 2026-12-12T00:25:51 | KEEP |
| `9be96423…` | ready | 0.017 | 2026-12-12T00:14:27 | KEEP |

**Summary:** 4 entries; **0 would be deleted (0 bytes)**; 4 kept; 0 active; 0 skipped. The directory listing before and after is identical, and a project-wide `find -newer` shows no change.

### 5.2 Edge-case run on a synthetic tree (scratchpad only)

14 cases, evaluated at a fixed time of 2026-12-12T00:00:00Z. A hash of the tree's names, sizes and times was **identical before and after** the run (zero writes).

| Case | Decision | Reason given |
|---|---|---|
| ready, finished 2026-12-01 | **WOULD DELETE** | age 10.583 d > 7 d |
| failed (status only), finished 2026-12-01 | **WOULD DELETE** | age 10.583 d > 7 d |
| ready, mp4 already missing | **WOULD DELETE** | age 10.583 d (only the existing files are listed) |
| ready, finished 2026-12-10 | KEEP | age 1.583 d ≤ 7 d |
| `rendering`, requested yesterday | EXCLUDE | active render |
| `rendering`, requested 2026-11-20 (interrupted) | EXCLUDE | stale; only the in-server check may expire it |
| no `status.json` | SKIP | age cannot be established, never guess |
| unreadable `status.json` | SKIP | never guess |
| extra file `notes.txt` | SKIP | unexpected content, folder left untouched |
| `finished_at` in the future | SKIP | clock problem |
| file time 9 days off `finished_at` | SKIP | timestamps disagree by more than 1 day |
| **junction named like a job, pointing to a fake upload folder** | SKIP | never followed; the target file was untouched |
| folder `not-a-job` containing `annotated.mp4` | SKIP | not a job UUID |
| loose `stray.mp4` in the root | SKIP | not a directory |

Root refusals, also tested:
- root overlapping a protected folder;
- `runs/test_env` with uploads protected;
- root missing;
- root being a junction;
- `--days 0`.

All five were **refused** before any listing.

## 6. Proposed deletion design (NOT implemented; awaiting approval)

1. `AnnotationService.cleanup(dry_run=True)` in `annotated_video.py`, applying exactly the rules of sections 4 and 5. For each candidate, under the service lock:
   1. re-check that the job is not in `_active`;
   2. rename the folder to `.trash-<uuid>-<time>`;
   3. then delete only the known files and the empty folder.

   `PermissionError` or other `OSError` means log a WARNING and continue.
2. Setting `SAFETY_ANNOTATED_RETENTION_DAYS`: default 7, integer ≥ 1. Invalid values disable cleanup with a logged error.
3. Runs at startup and every 6 hours in the existing background thread, only when the feature is enabled. A dry-run mode prints the same report as section 5. **No HTTP delete endpoint** (there is no authentication).
4. Logging (`annotated.retention`):
   - one INFO line per candidate: path, `finished_at`, age, reason, bytes;
   - one INFO line per deletion;
   - one WARNING per skip because of an error;
   - one summary line per run.
5. Tests in a temporary folder: every row of 5.2, plus a file held open (Windows) and a regeneration racing the cleanup.

**Files that would change** (backup and SHA-256 first): `src/processing/annotated_video.py` (current SHA-256 prefix `8534e422f488fa1d`), `src/api/annotated_videos.py` (`9dba1adc0ad61c86`, wiring only), new tests. Deploying requires a **backend restart**, which needs your approval.

---

## Appendix: dry-run tool source (`retention_dryrun.py`, run from the scratchpad)

Run with `python -B -I retention_dryrun.py --root <annotated root> [--days 7] [--now <UTC>] [--forbid <dir>]… [--api <url>] [--json <out>]`.

The full source is printed in `m9_execution_report.md`, appendix A.
