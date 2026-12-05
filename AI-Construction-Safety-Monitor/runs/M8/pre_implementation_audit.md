# M8 Pre-Implementation Audit: grouping, retention, live image test

Date: 2026-12-05 (local time UTC+2). Phase: **read-only**. Audience: Omar (project owner).

Approved decisions under investigation:
- 5-second grouping window for duplicate video incidents
- 7-day retention for Annotated Video outputs
- one live image upload, on the **test database only**
- no Git

This report is the only project file written. Simulation scripts and their outputs are in the session scratchpad (`…/scratchpad/m8/`): `simulate_grouping.py`, `grouping_sim.json`, `retention_dryrun.py`, `snapshot_m8.txt`. Nothing was implemented, uploaded, generated, reviewed or deleted.

---

## Executive summary

- **Duplicate video incidents.** The cause is now precisely known. The rules engine ends an "episode" whenever one sampled frame does not meet the missing-PPE rule. In every recorded case that frame was an **UNKNOWN** status (model flicker), never "worker seen wearing PPE" and never "worker lost". The tracking ID stayed stable throughout.
  - A 5-second rule keyed on (video, tracking ID, PPE type), measured from the **last** violating frame, reduces the 16 stored video incidents to **4**: source 9 from 11 to 2, source 7 from 4 to 1, source 4 stays at 1.
  - The in-memory replay reproduces the test-database records **exactly**.
- **Annotated Video retention.**
  - The storage layout is clean and isolated: `<annotated root>/<job uuid>/annotated.mp4` plus `status.json`.
  - `status.json` carries a server-written UTC `finished_at`, which is the right timestamp to use.
  - No cleanup code exists.
  - The annotated root is currently **empty**, so 0 files are eligible. All 642 MB observed in the previous audit was removed between about 01:29 and 01:35 today, outside the application.
- **Live image upload.** The path is `POST /predict/image`.
  - The running backend is verifiably connected only to `safety_monitor_test`: all 5 of its live MariaDB connections show `db = safety_monitor_test`.
  - **Main hazard:** the dashboard's "Save incidents for review" checkbox is **on by default**. A dashboard upload therefore writes to whatever database the backend is connected to.
  - The plan in section D handles this.
- **Safety blockers before implementation:**
  1. The unexplained deletion of the test uploads and annotated outputs needs your confirmation (section A.5).
  2. The backend's startup guard script exists only in a temporary scratchpad folder. Any approved restart needs a durable copy.
  3. Without Git, implementation needs an approved backup step for every file that will change.

---

## A. Environment and safety verification

### A.1 Processes and ports (inspected; nothing started or stopped)

| Service | PID | Listening | State |
|---|---|---|---|
| MariaDB `mysqld.exe` | 22016 | 0.0.0.0:3306 and [::]:3306 | running |
| Backend: `python.exe -B -m uvicorn src.api.main:app --host 127.0.0.1 --port 8000 --workers 1` | 13488 | 127.0.0.1:8000 | running; `/health` returns `{"status":"healthy","models_loaded":true,"database":"ok"}` |
| Vite dashboard `node.exe` | 3360 | 127.0.0.1:5173 | running; HTTP 200 |

The harness reported the background tasks of the earlier session as "stopped". The processes themselves are still alive with the same PIDs. **The backend is an orphan of an earlier session:** it is not supervised, and nobody here can restart it without your approval.

### A.2 Actual database target of the running backend

Three independent pieces of evidence:

1. **Live connections.** `SHOW PROCESSLIST` lists 5 connections from `localhost:25888/48550/62282/65422/65444`. `netstat` maps all 5 client ports to **PID 13488**, and every one has `db = safety_monitor_test`. There is **no** connection to `safety_monitor`.
2. **Startup guard output** (backend log): `PASS database name is exactly 'safety_monitor_test'`, `PASS database server is 127.0.0.1:3306`, `PASS SAFETY_EVIDENCE_DIR resolves to the isolated path …\runs\test_env\evidence`, `PASS SAFETY_UPLOAD_DIR resolves to … runs\test_env\uploads`, `PASS SAFETY_ANNOTATED_DIR is runs/test_env/annotated`, `ALL STARTUP CHECKS PASS`.
3. **Data fingerprint.** The API reports 16 video jobs and 29 incidents (latest #29, source 9). The test database has 16 jobs and 29 incidents. The real database has 6 jobs and 19 incidents.

### A.3 Real vs test database (read-only SELECT)

| Database | sources | incidents | evidence | video_jobs | Change vs end of previous audit |
|---|---|---|---|---|---|
| `safety_monitor` (real) | 5 | 19 | 19 | 6 | **none** (all four table checksums identical) |
| `safety_monitor_test` | 9 | 29 | 29 | 16 | sources, incidents and evidence identical; `video_jobs` +3 from your uploads (`7e7d60b1`, `23bdac48`, `b8c29124`, all 0 incidents), made before this phase |

Real incident #3: `confirmed`, `reviewed_at 2026-12-02 22:30:34`. Untouched.

### A.4 Feature configuration

| Setting (names only) | Value |
|---|---|
| `SAFETY_DB_URL` | the test database on 127.0.0.1:3306 (credential not reproduced) |
| `SAFETY_EVIDENCE_DIR` | `runs/test_env/evidence` |
| `SAFETY_UPLOAD_DIR` | `runs/test_env/uploads` |
| `SAFETY_ANNOTATED_VIDEO` | `1` (enabled) |
| `SAFETY_ANNOTATED_DIR` | `runs/test_env/annotated` |
| `YOLO_AUTOINSTALL` | `false` |
| Inference | CPU. PPE imgsz 320, conf 0.25. Person imgsz 640, conf 0.25. Association 0.5 / 0.6 / 0.15. Rules IoU 0.5, min conf 0.5. Model, code and config hashes unchanged. |

Code defaults that matter for safety:
- If `SAFETY_DB_URL` is unset, persistence is disabled.
- If `SAFETY_EVIDENCE_DIR` is unset, evidence goes to the **real** folder `runs/evidence`.
- If `SAFETY_ANNOTATED_DIR` is unset, output goes to `<upload dir parent>/annotated`.

### A.5 Storage state: **unexpected change since the previous audit**

| Location | Previous audit (01:09–01:14) | Now |
|---|---|---|
| `runs/test_env/annotated` | 642 MB; 8 job folders with `ready` outputs | **empty** (folder modified 01:29:16) |
| `runs/test_env/uploads` | 336 MB; one folder per job (video and `results.json`) | **only** `input_copies/` (one 22 MB video) and `7e7d60b1…/results.json` of **0 bytes** (folder and file both stamped 01:35:46) |
| `runs/test_env/evidence` | 29 files | 29 files, hashes identical |
| `runs/evidence` (real) | 19 files | identical (hash-verified) |
| `runs/uploads` (real backend's uploads) | 12 files | identical (hash-verified) |

**Cause unknown.** It was not done by this audit or the previous one, and the backend log shows no request that deletes files (the API has no delete endpoint). The last logged activity before it was playback of `b8c29124`'s annotated video. The 0-byte `results.json` recreated at 01:35:46 is also unexplained.

Consequences:
- All 16 test jobs now point to missing upload files. "Generate annotated video" would now fail for every test job, with 409 `source_unavailable`.
- `GET /videos/{id}/annotated` correctly reports `none`, and the video URL returns 404.
- The 0-byte `results.json` would make a future generation for `7e7d60b1` fail with 422. It cannot be reached at the moment, because the upload is also missing.

**Please confirm whether you deleted these folders.** If not, find out what else did (sync tool, antivirus, another session) before any cleanup code is written.

### A.6 Existing test results

From the previous audit, the same day:
- backend 178 tests OK;
- frontend 112 passed;
- production build OK.

Not re-run in this phase: no code changed since then (hashes identical), and the backend test suite briefly creates temporary folders inside the project (previous audit, R-11), which this phase does not allow.

---

## B. Duplicate video incident analysis

### B.1 Current behaviour (code facts)

| Question | Answer |
|---|---|
| 1. Where are video incidents created? | `safety_rules/ppe_rules.py`: `evaluate_report()` runs one `PPERules` instance over the job's frames, and `PPERules.process()` returns new incidents. It is called from `processing/video_worker.py` `persist_video_incidents()`, which passes the incidents unchanged to `db/persistence.py` `persist_incidents()`. |
| 2. Per frame, per second, or another mechanism? | Per **episode**, evaluated on sampled frames (2 per second, `monitoring/video.sample_indices`). An incident is created on the first sampled frame of a "contiguous MISSING episode" for a (track, PPE type). |
| 3. How is the same worker identified? | `PPERules` links a person to the previous sampled frame's person when their boxes overlap with IoU ≥ 0.5 **and** the match is unique and mutual. The result is `dedup_person_id` (the "track"). It is not a re-identification model. |
| 4. Are worker IDs stable? | **`person_id` is not stable.** It is the detection index within one frame; for the same worker it changed 5 → 4 → 3 (incidents 20, 24, 25). **`dedup_person_id` is stable only within one continuous track** in one evaluation. It restarts at 1 for every video and is never comparable across videos. A track ends when the worker is missing from a sampled frame, when the match is ambiguous, or when the rules reset (frame error or sampling gap). |
| 5. Are violation types consistent? | Yes. Two types: `helmet` → `missing_helmet` and `vest` → `missing_vest`, each with its own episode. A worker can have both at once. |
| 6. Effect of missing detections, Unknown states and intermittent detections | One sampled frame where the rule is not met (UNKNOWN status, MISSING without confident ≥ 0.5 negative evidence, or conflicting positive evidence) **ends the episode**. The next violating frame creates a **new incident** for the same track. This is the duplicate mechanism. A missing person, frame error or sampling gap ends the track itself. |
| 7. Shared with image uploads? | Partly. Images use the same `PPERules.process()` but a **fresh instance per image** (`api/main.py` `analyze_image`) on a single frame. `evaluate_report` is video-only, so grouping placed there cannot affect image incidents. |
| 8. Existing duplicate prevention and its scope | (a) **Within a video:** only for contiguous episodes of the same track (above). (b) **Across uploads:** `persistence.dedup_key` = SHA-256 of (file fingerprint, frame_index, PPE type, rounded person box). Re-uploading the *same file* gives the same keys, so incidents are recognised as "already recorded" (seen as `0 new · 4 already recorded`). It does nothing for repeats *within* one video. |

### B.2 Data used for the simulation

- **Per-frame results.** The test jobs' `results.json` files were deleted (A.5). The six distinct test videos also have stored per-frame results in `runs/uploads/*/results.json`, the real backend's earlier uploads of the same files. These were **read as files only**; the real database was not accessed. Their video SHA-256 fingerprints equal the test sources (source 4 `2e633994…`, source 7 `85224cd1…`, source 9 `b522f8ee…`). Inference is deterministic (M6: bit-identical).
- **Faithfulness check.** `evaluate_report()` on these files reproduces **exactly** the test-database incidents of sources 4, 7 and 9: frame, type, track and confidence (`replay_equals_test_db: true` for all three).
- **Method.** A replay of the production loop records the engine's own track for every person in every frame. Grouping variants are then applied in memory. No file or database write except the scratchpad JSON.

### B.3 Results

| Video (test source) | Frames | Current incidents | **B: recommended rule** | C: B without positive-split | D: B + spatial re-link | E: fixed 5 s window from start |
|---|---|---|---|---|---|---|
| `15282762_3840_2160_30fps.mp4` (src 9) | 26 | **11** | **2** | 2 | 2 | 4 |
| `WhatsApp…01_36_37.mp4` (src 7) | 16 | **4** | **1** | 1 | 1 | 2 |
| `8964295-uhd…25fps.mp4` (src 4) | 17 | 1 | 1 | 1 | 1 | **2** |
| `WhatsApp…01_31_05`, `5434223-hd…`, `WhatsApp…01_20_24` | 33 / 49 / 152 | 0 | 0 | 0 | 0 | 0 |
| **Total** | | **16** | **4** | 4 | 4 | 8 |

**Which incidents would be grouped:**

| Group (rule B) | Test-database incidents merged | Kept as the incident | Span | What the engine saw between repeats |
|---|---|---|---|---|
| src 9, track 2, missing helmet | #20, 22, 24, 25, 27, 28, 29 (7 → 1) | #20 (frame 75, 2.50 s) | 2.50 s → 10.51 s | Only `UNKNOWN` frames (1–3 in a row; longest gap between violating frames 2.0 s) |
| src 9, track 1, missing vest | #19, 21, 23, 26 (4 → 1) | #19 (frame 45, 1.50 s) | 1.50 s → 11.01 s | Only `UNKNOWN` frames (longest run 4 frames, gap 2.5 s) |
| src 7, track 2, missing vest | #11, 12, 13, 14 (4 → 1) | #11 (frame 0, 0.00 s) | 0.00 s → 7.52 s | Only `UNKNOWN` frames (longest gap 2.48 s) |
| src 4, track 2, missing vest | #5 (unchanged) | #5 | 0.00 s → 8.00 s | Already one continuous episode |

**Identity check.** Within each group the stored person boxes stay in place:
- src 9 helmet: centre x 1403–1534, height 1087–1265 px;
- src 9 vest: x 2098–2268;
- src 7 vest: x 2269–2707.

These are the same worker, not neighbours swapping IDs.

**Which would remain separate:** the helmet and vest groups of src 9 (different workers and types), and every incident of different videos.

### B.4 Edge cases

| Case | Observed in data? | Behaviour of rule B |
|---|---|---|
| Same source, same track, same type, violation re-seen ≤ 5 s after the last violating frame | **Yes**, 12 times | Grouped. This is the fix. |
| Violation disappears because the worker is **seen wearing the PPE** (confident ≥ 0.5 positive evidence) | **No** (0 cases) | Group closed; the next violation is a **new** incident even within 5 s. Never hides a "put on → took off" sequence. |
| Worker temporarily **disappears** (not detected in a sampled frame) | **No** (0 cases among violating tracks) | The current tracker gives a new track, so a **new** incident. Conservative: may still double-count, never hides. Spatial re-linking (D) changed nothing on this data and is not recommended. |
| Two workers with the same violation in the same frame | **No** (0 frames) | Separate tracks give separate incidents. The tracker refuses ambiguous matches. |
| Same worker, different violation types | **Yes** (src 9 has both types, on different workers) | Independent groups per type. |
| Different videos with similar workers | Yes (6 videos) | Never grouped: grouping lives inside one `evaluate_report` run, and track IDs restart per video. |
| Frame error or sampling gap | No (0 resets) | Engine reset gives a new track, so a new incident (unchanged, conservative). |
| Long continuous episode (> 5 s) | Yes (src 4: 8 s) | One incident. The **fixed-window** variant E wrongly splits it, so E is rejected. |

**Where grouping could incorrectly hide a new violation:**
1. A tracking ID switch in a crowd: two adjacent workers' boxes overlap ≥ 0.5 and the track jumps to a different worker who also lacks PPE within 5 s. The src 9 video has 231 tracks (a crowd scene), but the box check above found no switch in the grouped incidents. This cannot be measured further without tracking ground truth.
2. A worker who puts on PPE in a moment the model reports only as UNKNOWN (never a confident positive), then removes it again within 5 s. The model cannot distinguish this from flicker.

Both are inherent to a 5-second grouping window and are the approved trade-off.

### B.5 Recommended rule (precise)

1. **Scope:** video processing only. Implement inside `evaluate_report` (or a `PPERules` option used only by it). The image path keeps a fresh `PPERules` per image and does not change.
2. **Key:** (this video job's evaluation run, engine track `dedup_person_id`, PPE type). Track IDs are never compared across videos, uploads or evaluation runs.
3. **Gap measurement:** video timestamps (`frame_index / source fps`, as stored). Gap = current violating frame's timestamp − timestamp of the **last frame where the rule was met** for that key. Not from the incident start.
4. **Same incident** if gap ≤ 5.0 s, the track is unbroken, and no confident positive evidence was seen since. Frames with UNKNOWN status, or MISSING without confident negative evidence, **do not** close the group.
5. **New incident** when any of these holds:
   - gap > 5.0 s;
   - confident (≥ 0.5) positive evidence of that PPE for that track was observed since the last violating frame;
   - the track ended (worker missing from a sampled frame, ambiguous match, frame error or sampling-gap reset);
   - different PPE type;
   - different worker track.
6. **The stored incident is the first violating frame of the group.** Its frame index, timestamp, confidence, evidence image and therefore `dedup_key` are the same as today. Re-uploads of an already-processed file are still recognised.
7. **No schema change in phase 1.** Optional later, with approval: `last_seen_seconds`, `observations`, `max_confidence` columns.
8. **Existing records are not changed.** Old incidents stay as they are. If a processed file is uploaded again after the change, the grouped incidents match existing ones (src 9 frames 45 and 75 = #19 and #20; src 7 frame 0 = #11; src 4 frame 0 = #5), so the job reports "0 new · N already recorded". The 12 older extra records remain until you decide otherwise. This needs your decision if you want them cleaned, and it would be a database write.
9. Job counters (`incidents_detected`) become the grouped count. The method text in `evaluate_report`'s report should state the 5-second rule.

---

## C. Annotated Video retention analysis

### C.1 Storage facts (code: `processing/annotated_video.py`, `api/annotated_videos.py`)

| Question | Answer |
|---|---|
| Output directories | Root = `SAFETY_ANNOTATED_DIR` (now `runs/test_env/annotated`), or `<upload dir parent>/annotated` if unset (for the real configuration that would be `runs/annotated`, which does not exist). One folder per job: `<root>/<job uuid>/` containing `annotated.mp4`, temporary `annotated.part.mp4`, `status.json` and temporary `status.json.tmp`. |
| Association with jobs | Folder name = video job UUID (`AnnotationService.job_dir` refuses any path whose parent is not the root). |
| Shared with uploads or evidence? | **No.** `annotated_root()` refuses (503) a root that equals, contains or lies inside the upload or evidence directory. |
| Metadata and timestamps | `status.json` (server-written, atomic replace) holds `status`, `requested_at`, `started_at`, `finished_at` (UTC ISO-8601 `…Z`), `output.bytes` and frame counts. The file is checked against `output.bytes` before it is served. |
| Active vs completed | In-memory `self._active` (queued or rendering) plus `status.json`. A file status left `queued`/`rendering` by a stopped server is reported as **failed (interrupted)**. The final output appears only by `os.replace(part → annotated.mp4)` at the end. |
| Download or playback conflicts | `GET …/annotated/video` streams with `FileResponse` (Range supported). On Windows, an open file cannot be deleted or renamed, so deletion during playback raises `PermissionError`. There is also a small window between the "ready" check and the file being opened, where a deletion would make Starlette raise an error (HTTP 500). |
| Existing cleanup | **None** (no retention, expiry or purge code in `src/`). |

### C.2 Inventory and 7-day simulation (dry run, nothing deleted)

`retention_dryrun.py` was run against `runs/test_env/annotated` at 2026-12-04T23:42Z UTC:

| Entries | Eligible (> 7 days since `finished_at`) | Kept | Skipped |
|---|---|---|---|
| **0** (root is empty, see A.5) | **0** | 0 | 0 |

For reference, the 8 outputs seen in the previous audit finished between 2026-12-03 and 2026-12-05. Under a 7-day policy none would have expired before **2026-12-10**. For example, `319a72f3` finished 2026-12-04T21:36:01Z and would have expired 2026-12-11T21:36:01Z.

**Look-alike files that a cleanup must never touch** (outside the annotated root, not Annotated Video outputs):

| File | Modified |
|---|---|
| `runs/PPE/step5_video/sample_01/annotated.mp4` | 2026-12-02 |
| `runs/PPE/step5_video/smoke_p0_01/annotated.mp4` | 2026-12-02 |
| `runs/PPE/step5_video/runtime_check_debugview_20261204/annotated.mp4` | 2026-12-04 |
| `runs/M6/annotated_video_m1_20261204/browser_*/downloads/*_annotated.mp4` (2 files, M1 evidence) | 2026-12-04 |

A cleanup that matched files by name or age anywhere under `runs/` would delete these.

Disk: 437 GB free of 925 GB.

### C.3 Proposed cleanup design

1. **Timestamp.** Use `status.json` `finished_at`: server-written, UTC, set at completion, not changed by reads.
   - Do **not** use file creation time: on Windows it is the creation time of the `.part` file.
   - Do **not** use access time: playback changes it, and it may be disabled.
   - Do not fall back to mtime. Missing or unreadable metadata means **skip and log**.
   - Retention = 7 days after `finished_at`, applied to `ready` and `failed` outputs alike.
2. **Exclude active work.** Skip any job in `AnnotationService._active`, checked under the service lock. A `status.json` saying `queued`/`rendering` with no in-memory entry (interrupted) is eligible only when its `requested_at` is older than 7 days.
3. **Only Annotated Video outputs:**
   - work only inside `AnnotationService.root` (already overlap-checked against uploads and evidence);
   - only direct child folders whose name is a UUID;
   - only if they contain nothing but the four known file names;
   - never follow symbolic links or Windows junctions;
   - re-resolve every path and require `parent == root`.
   - No database rows are touched, and no upload, evidence or `results.json`.
4. **Safe deletion sequence**, under the service lock:
   1. re-check that the job is not active;
   2. atomically rename `<root>/<uuid>` to `<root>/.trash-<uuid>-<timestamp>`. On Windows this **fails if a file is open for playback or download**, which is the desired protection; skip and retry next cycle;
   3. delete the files in the trash folder; a leftover trash folder is retried at the next run.

   After deletion the status reads `none`, and the UI offers "Generate" again. Regeneration still requires the original upload and `results.json`.
5. **Failure handling.** `PermissionError`, `FileNotFoundError` or other `OSError` on one job means: log a WARNING, continue with the next job, and never stop the server. If the root is missing or misconfigured, log and do nothing.
6. **When it runs:**
   - at server start and then every 6 hours, in the existing service's background thread, only when `SAFETY_ANNOTATED_VIDEO` is enabled;
   - plus a **dry-run command-line mode** that prints what would be deleted;
   - **no HTTP delete endpoint** (there is no authentication).
   - New setting `SAFETY_ANNOTATED_RETENTION_DAYS`: default 7, must be an integer ≥ 1; if invalid, cleanup is disabled with a logged error.
7. **Logging** (server log, logger `annotated.retention`):
   - one INFO line per deleted job (job id, bytes, `finished_at`, age in days);
   - one WARNING per skipped job with the reason;
   - one INFO summary per run (scanned, deleted, bytes freed, skipped).
8. Optional UI line in the panel: "Kept until <date>".

---

## D. Live image upload test plan (test database only; **not executed**)

### D.1 Path

| Step | Code |
|---|---|
| Frontend action | `pages/ImageDetection.jsx`, "Run detection", calls `api.js` `detectImage(file, { persist: save, cameraLabel, debug })`, which sends `POST {VITE_API_BASE_URL or http://127.0.0.1:8000}/predict/image?persist=true[&camera_label=…][&debug=true]` as multipart field `file` (original bytes). |
| **Default** | **"Save incidents for review" is ON** (`EMPTY_IMAGE_SESSION.save = true`). The API default is `persist=false`. |
| Validation | Frontend: `.jpg/.jpeg/.png`, ≤ 10 MiB, ≤ 20 images per session. Backend: content type jpeg/png/bmp/webp; ≤ 10 MiB (request-size guard returns 413); header pixel check before decoding; ≤ 40 MP after decoding; empty or undecodable returns 400. |
| Inference | `analyze_image` uses the cached pipeline (`best.pt` at 320, `yolov8n.pt` at 640, CPU) under the inference lock, then **a fresh `PPERules`** (single frame). |
| Persistence (only with `persist=true` **and** at least one incident) | `persist_incidents()`, one transaction: a `sources` row (`kind=image`, `uri=upload:<name>`, fingerprint = SHA-256 of the bytes) plus `incidents` (`review_status=unverified_model_output`) plus `evidence` rows, and one JPEG per incident in `SAFETY_EVIDENCE_DIR/source_<id>/`. **The uploaded image itself is not stored.** No incidents means nothing is written. The same image again is recognised via `dedup_key`, so no new rows. |
| Wrong-database risk | The target is fixed when the backend process starts (`SAFETY_DB_URL`); an upload cannot choose it. The risk is a backend **restarted** with the real URL, or with `SAFETY_EVIDENCE_DIR` unset (which falls back to the real `runs/evidence`). Combined with the default-on checkbox, such an upload would write real records. |

### D.2 Execution sequence (for after approval)

**Preconditions (all must pass, else stop):**
1. Backend PID unchanged (13488), or, if it was restarted with your approval, its log shows the guard's `ALL STARTUP CHECKS PASS` with `safety_monitor_test`.
2. `SHOW PROCESSLIST`: every connection owned by the backend PID (matched via `netstat`) shows `db = safety_monitor_test`, and none shows `safety_monitor`.
3. `GET /videos` total = test-database `video_jobs` count (16), and `GET /incidents` total = test count (29). Both differ from real (6 / 19).
4. Guard log line: `SAFETY_EVIDENCE_DIR` = `runs/test_env/evidence`.

**Baseline:** run `snapshot.sh` into the scratchpad. It captures checksums, counts and every incident's status for **both** databases, model, code and config hashes, and a hash manifest of `runs/evidence`, `runs/uploads` and `runs/test_env/evidence`. Also record the test database's max ids (sources 9, incidents 29, evidence 29) and the backend log's POST count (25).

**Image:** you choose one image (JPG/PNG ≤ 10 MiB, ≤ 40 MP). I read and hash it before sending; it is sent unmodified.

**Upload (exactly one request).** Recommended: through the dashboard (`#/images`), to test the real journey:
- "Save incidents for review" **ON** (decide explicitly);
- camera label `M8 test (test DB)`, so the source is traceable;
- "Collect AI debug data" ON.

Alternative with zero database writes: run it once with the box unticked (`persist=false`); this tests detection only.

**Verify detections and UI:**
- worker count;
- per-worker Helmet/Vest PRESENT / MISSING / UNKNOWN;
- PPE boxes;
- Debug View layers labelled ESTIMATED / LOW CONFIDENCE;
- the incident list in the result card;
- `persistence.created_incident_ids` and `duplicate_incident_ids`;
- screenshot at 1440 px; no console errors.

**Verify unverified status:** for every created id, `GET /incidents/{id}` must show `review_status = unverified_model_output`, `review.reviewed_by = null`, and an evidence image served with 200. In the dashboard the badge must read "Needs review". **No confirm or dismiss.**

**Post-checks:**
1. Run `snapshot.sh` again and diff against the baseline.
   - The real database section and the `runs/evidence` and `runs/uploads` hashes must be **identical**.
   - In the test database, only these additions are allowed: +1 `sources` (only if incidents > 0), +N `incidents` all `unverified_model_output`, +N `evidence`, +N files in `runs/test_env/evidence/source_<new id>/`.
   - All pre-existing rows and statuses must be unchanged.
2. Backend log: POST count +1 (`/predict/image`).
3. Real incident #3 unchanged.

### D.3 Clean-up (needs a separate approval; not part of the test)

- Option 1 (recommended): **keep** the records as labelled test data. They are in the test database and marked with the camera label.
- Option 2: delete exactly the created ids. Run `DELETE FROM evidence WHERE incident_id IN (…)`, then `incidents`, then the new `sources` row, in `safety_monitor_test` only, inside one transaction. Then delete the JPEG files listed in the response.

The exact statements will be written with the real ids and shown to you before anything is run.

---

## E. Risks and unresolved questions

1. **Unexplained deletion** of test uploads and annotated outputs (A.5). It needs your confirmation. Consequences:
   - no test job can regenerate an annotated video;
   - an end-to-end retention test will need **a new video upload and a new annotated output**, which needs approval;
   - a 0-byte `results.json` exists for `7e7d60b1`.
2. **Small evidence base for grouping.** 3 videos with incidents, 16 incidents. The positive-evidence split, worker-disappearance and two-workers cases did **not occur** in the data and must be covered by synthetic unit tests. Tracking ID switches in crowds cannot be measured without tracking ground truth.
3. **Timestamps** are `frame_index / fps` estimates (variable-frame-rate video would skew the 5 s measurement slightly).
4. **Historical duplicates stay** in both databases unless you approve a cleanup. The real database keeps its earlier repeats; this phase did not read it beyond counts, checksums and incident #3.
5. **Backend lifecycle.** The running backend belongs to an earlier, finished session. Its guard script (`scratchpad/m4/startup_guard.py`) lives in a temporary folder that a reboot can clear. Deploying the grouping or retention code **requires a backend restart**, which needs your approval and a durable copy of the guard (for example under `runs/M8/`, also needing approval).
6. **No Git (decision: do not initialise).** Rollback must rely on an explicit backup copy of each file before it is edited (proposed `runs/M8/backup_<date>/`, needs approval).
7. **Default-on save checkbox** (D.1). Harmless on the test backend, dangerous on a backend pointed at the real database. A UI change (for example a visible "Database: test" indicator, or default off) is a possible follow-up, not part of the approved scope.
8. **No authentication** (unchanged). The retention design deliberately adds no HTTP delete endpoint.
9. The backend test suite writes temporary folders inside the project (previous audit R-11). Running it during implementation is a project-folder write (transient) and should be explicitly allowed.

---

## F. Proposed implementation order (each task independently testable)

| # | Task | Change | How it is tested | Persistent effects |
|---|---|---|---|---|
| T0 | Safety prerequisites | Back up the files to be edited; durable copy of the startup guard | Hash comparison of the backups | New files under `runs/M8/` |
| T1 | **Live image upload test** (no code change) | None | Plan D.2 | +≤ N test-database rows and evidence files |
| T2 | **Grouping rule** in `evaluate_report` (video only) + method text | `safety_rules/ppe_rules.py` | Unit tests: synthetic cases for every row of B.4; regression on the three recorded videos (16 → 4, first frames = #19, #20, #11, #5); image path unchanged (existing tests); full backend suite | None until deployed |
| T3 | Deploy T2 | Backend restart with the guard | `/health`; read-only checks; optional re-upload of the src 9 video (needs approval): expect "0 new · 2 already recorded" | Restart; optional new job |
| T4 | **Retention core** (`AnnotationService.cleanup(dry_run)`) | `processing/annotated_video.py` | Unit tests in a temporary folder: expired / fresh / active / interrupted / failed / missing or unreadable status / unknown files / non-UUID folders / junction or symlink / file held open (Windows `PermissionError`) / look-alike files outside the root untouched | None |
| T5 | **Retention schedule and setting** (startup + every 6 h, `SAFETY_ANNOTATED_RETENTION_DAYS`) + dry-run command | `processing/annotated_video.py`, `api/annotated_videos.py` (wiring only) | Unit tests with an injected clock; dry run on the real root | Restart |
| T6 | Optional: "Kept until" line in the Annotated Video panel | `AnnotatedVideoPanel.jsx` | Frontend test | None |

T1 can run before any code change, which gives a clean baseline. T2 to T3 and T4 to T5 are independent.

---

## G. Approval checklist (still needed from Omar)

- [ ] Confirm whether you deleted `runs/test_env/annotated/*` and the test upload folders (about 01:29–01:35), and whether the 0-byte `results.json` may stay.
- [ ] **Run the live image upload** (T1): the chosen image file, and "Save incidents for review" ON or OFF.
- [ ] Clean-up of the image test records afterwards: keep, or delete by id.
- [ ] Rule B as specified (B.5), including **closing a group on confident positive evidence** and **no spatial re-linking**.
- [ ] Leave historical duplicate incidents in the test and real databases unchanged (recommended), or approve a separate cleanup.
- [ ] Retention design C.3: timestamp `finished_at`, 7 days, startup + every 6 h, dry-run command, no HTTP endpoint, the new setting.
- [ ] Creating backup copies and a durable copy of the startup guard under `runs/M8/` (T0).
- [ ] Editing `src/safety_rules/ppe_rules.py`, `src/processing/annotated_video.py`, `src/api/annotated_videos.py` and the corresponding tests (and optionally `AnnotatedVideoPanel.jsx`).
- [ ] Running the backend test suite (creates and removes temporary folders inside the project).
- [ ] **Restarting the backend** (needed to deploy T2 and T5).
- [ ] Optional: one new video upload and annotated generation on the test backend, to test grouping and retention end to end.

---

## Integrity record for this phase

- **Project writes:** only this report (and its folder `runs/M8/`).
  - Simulation scripts, JSON outputs and the snapshot are in the session scratchpad.
  - A `find -newer` scan showed no project file changed by this phase before the report was written.
- **Database access:** read-only `SELECT`s and `SHOW PROCESSLIST` only.
  - The real database: counts, checksums and incident #3 only; identical to the end of the previous audit.
  - Test database: sources, incidents and evidence checksums unchanged.
- **API:** GET requests only (`/health`, `/incidents`, `/videos`, `/videos/{id}/annotated`, `/videos/{id}/annotated/video` returning 404). The backend POST count stayed at 25.
- **Not done:** no uploads, jobs, renders, reviews, deletions, restarts, installs or Git; no change to environment variables.
