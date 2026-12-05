# End-to-End System Audit: AI Construction Safety Monitor

Date: 2026-12-05. Auditor: Claude (read-only audit). Audience: Omar (project owner).

This report is the only file the audit wrote into the project. All other scratch output went to the session scratchpad: scripts, screenshots, test logs, the build output and a downloaded copy of an annotated video. No source, configuration, weights, dataset, database record, job or service was changed (see section 10).

---

## 1. Executive Summary

**Rating: READY WITH LIMITATIONS**

The system works end to end as a **supervised, human-review prototype**. It is **not** an autonomous safety monitor.

Every automated check passed:

| Check | Result |
|---|---|
| Backend unit tests | 178 passed |
| Frontend tests | 112 passed |
| Production build | succeeded |
| Python files parsed | 66, no syntax errors |
| API health | healthy |

All pages render without JavaScript errors at 1440 px. Error paths behave correctly: unknown IDs return 404, bad input returns 422, and a "not found" page is shown. The Annotated Video feature plays, seeks and downloads correctly from existing outputs. The UI consistently presents model output as "Needs review / Unverified model output" and never as confirmed.

Main limitations, in order of importance:

1. **The video incident count overstates violations.** One 12.7 s video produced 11 incidents. Worker #3's missing helmet is recorded 4 times (once per second, frames 210 to 300), and worker #1's missing vest 4 times. A demo audience will read "11 violations". This is the pending duplicate-counting decision, now confirmed on stored data.
2. **There is no authentication.** Anyone who can reach port 8000 can confirm or dismiss incidents, and upload or retry jobs. It is acceptable only on localhost.
3. **Accuracy is modest and validated only on still images.**
   - mAP50 is 0.627 on the labelled test split.
   - NoVest precision is 0.357 at the operating threshold.
   - The video results have no ground truth. No accuracy claim can be made for video.
4. **Annotated video output uses a lot of disk and has no retention policy.** 642 MB of annotated output already exceeds the 336 MB of uploads. One 76 s video produced 509 MB.
5. **The mobile layout (390 px) overflows to 619 px**, so the right-hand content is clipped.

The real database `safety_monitor` was not touched. Incident #3 still reads `confirmed`, reviewed 2026-12-02 22:30:34, unchanged since before this task. The running backend serves only `safety_monitor_test`.

---

## 2. Environment and Integrity

| Item | Finding |
|---|---|
| Version control | **Not a git repository** (project root and parents). There is no branch, commit or diff history, so changes cannot be attributed or rolled back with git. |
| MariaDB | `mysqld` PID 22016, listening on 0.0.0.0:3306 (all interfaces, root without password; see R-07). |
| Backend | uvicorn PID 13488 on **127.0.0.1:8000**. This is the guarded test backend started in an earlier session. Startup guard output: `PASS database name is exactly 'safety_monitor_test'`, `ALL STARTUP CHECKS PASS`. |
| Backend environment (names only) | `SAFETY_DB_URL` points to `safety_monitor_test`. `SAFETY_EVIDENCE_DIR`, `SAFETY_UPLOAD_DIR` and `SAFETY_ANNOTATED_DIR` are all under `runs/test_env/`. `SAFETY_ANNOTATED_VIDEO=1`. `YOLO_AUTOINSTALL=false`. `SAFETY_TEST_DB_URL` is unset. |
| Frontend | Vite dev server PID 3360 on 127.0.0.1:5173. `VITE_API_BASE_URL` is not set (no `.env.local`; only `.env.example`), so it defaults to `http://127.0.0.1:8000`. |
| CORS | Allowed origins default to localhost/127.0.0.1 on ports 5173 and 4173. Methods are GET and POST. A preflight from `http://evil.example` was rejected (400). A preflight from `http://127.0.0.1:5173` was allowed. |
| `/health` | `{"status":"healthy","models_loaded":true,"database":"ok"}` |
| Real database `safety_monitor` | 5 sources, 19 incidents, 19 evidence rows, 6 video jobs. **No running service points at it.** Table checksums are identical to the earlier M6 baseline and identical before and after this audit. |
| Test database `safety_monitor_test` | 9 sources, 29 incidents (all `unverified_model_output`), 29 evidence rows, 13 video jobs. Checksums identical before and after this audit. |
| Isolation | The backend serves the test database. The real database is reachable only via the MariaDB CLI. The backend tests ran with `SAFETY_DB_URL` and `SAFETY_TEST_DB_URL` unset and use temporary SQLite. |
| Models | `best.pt` 949868ad…3f23 and `yolov8n.pt` f59b3d83…3b36. Unchanged. |
| Inference config (loaded at runtime) | CPU. PPE imgsz 320, conf 0.25. Person imgsz 640, conf 0.25. Association min conf 0.5, min overlap 0.6, ambiguity margin 0.15. Rules match IoU 0.5, min conf 0.5. |
| Secrets | No `.env` with secrets in the project; the only one found is `frontend/.env.example`, which holds a URL. Database credentials are local root with no password (XAMPP default). None are reproduced here. |
| Backend log | 1,207 lines. 19 POSTs in total: 8 × `POST /videos` (user uploads) and 11 × `POST /videos/{id}/annotated` (earlier sessions). **No confirm, dismiss or retry POST has ever reached this backend.** The audit added no POST. |

---

## 3. Feature-by-Feature Results

| # | Feature | Result | Evidence |
|---|---|---|---|
| F1 | Overview dashboard | **PASS** | Shows 29 total, 29 awaiting review, 0 confirmed, 0 dismissed, type breakdown, latest incidents and a "Review 29 pending" button. No console errors. |
| F2 | Incidents list and filters | **PASS** | UI filters status, type, date range and source_id; "Clear filters" works; the empty state reads "No incidents match these filters". API validation: unknown `type`, unknown `status`, `page=0` and `page_size=1000` all return 422 with a structured error. |
| F3 | Incident detail | **PASS** | #29 shows the evidence image, model confidence 55.0%, source, frame 300 at 00:10.01, person and detector confidence, supporting detections (NoHelmet 55.0%, overlap 82.4%) and the badge "Needs review". A missing ID shows "Incident #99999 does not exist" (API 404). |
| F4 | Evidence image | **PASS** | `GET /incidents/29/evidence-image` returns 200 image/jpeg (404 KB). A missing incident returns 404. The path is confined to the evidence directory (`repository.evidence_file`). |
| F5 | Review controls (confirm/dismiss) | **NOT TESTED (by rule)** | The buttons "Confirm violation" and "Dismiss" are present and were not clicked. The code shows a two-step confirmation and returns 409 on re-review. Covered by unit tests only. |
| F6 | Image detection page | **PARTIAL** (page only) | The page renders: limits shown (JPG/PNG, 10 MiB, 40 MP, 20 images), "Save incidents for review" option, AI debug toggle. Running detection requires an upload and was **NOT TESTED**. Earlier M6 evidence: identical inference to video, unit tests pass. |
| F7 | Video upload page and job list | **PARTIAL** | The page renders, with limits (200 MiB, 5 min, 4096 px). "Recent uploads 13 total" lists only **10** jobs, with no pagination, so 3 older jobs are unreachable from the UI (R-06). Upload itself is **NOT TESTED**. |
| F8 | Video processing (existing jobs) | **PASS** | All 13 jobs `completed`, `rules_status: complete`, 0 frame errors, processed = expected frames. Re-uploads of the same file are deduplicated by fingerprint ("0 new · 4 already recorded"). |
| F9 | Video job page | **PASS** | Progress, counts, an incident table for the source, video facts, and a link "Open in Incidents page". A zero-incident video shows "No PPE incidents detected". An unknown job shows "Video job not found". |
| F10 | Video incident counting | **FAIL (trustworthiness)** | Source #9: 11 incidents. Missing helmet for person 3 at 7.01 s, 8.01 s, 9.01 s and 10.01 s; missing vest for person 1 at 1.5 s, 4.0 s, 6.0 s and 8.0 s. The same worker is counted repeatedly (R-01). |
| F11 | Annotated Video: status | **PASS** | `GET /videos/{id}/annotated` reports `ready` for 8 jobs and `none` for 5. Ready outputs report analysed/held/not-analysed counts (e.g. 16 / 179 / 0). Unknown job returns 404. |
| F12 | Annotated Video: playback and seek | **PASS** | Headless Chrome on job 319a72f3: 1280×720, duration 7.8 s, played to 1.49 s, seek to 5.00 s worked, no media error. The frame at 5 s shows `ANALYSED t=5.00s frame 125` and worker labels. |
| F13 | Annotated Video: HTTP Range and download | **PASS** | `Range: bytes=0-99` returns 206 with `content-range: bytes 0-99/19584168` and `accept-ranges: bytes`. An out-of-range request returns 416. `?download=1` returns 200 with `content-disposition: attachment`. The downloaded file is **byte-identical** to the stored output. |
| F14 | Annotated Video: generate, in-progress and failure states | **NOT TESTED (by rule)** | Generating writes a new persistent output. The "Generate annotated video" button is shown for a `none` job and was not clicked. Covered by 29 backend tests and 8 frontend tests, and by the M1 report evidence. |
| F15 | Annotated Video: isolation from original results | **PASS** | No inference (M6 finding). The test-database checksums and job results were unchanged across all GETs. The output directory sits apart from uploads and evidence (overlap is refused at startup). |
| F16 | Error and empty states | **PASS** | Unknown route shows "Page not found"; unknown incident/job show dedicated states; empty filters show an empty state; the backend returns structured 404/422 JSON. |
| F17 | Responsive layout (390 px) | **PARTIAL** | Every page lays out at 619 px on a 390 px device. The top navigation, status badge and Refresh button are clipped (screenshot `incident_29@390.png`). |
| F18 | Console health | **PASS** | 0 JavaScript exceptions across 30 page loads. The only console entries are the expected 404 resource errors on the "not found" pages. |
| F19 | Authentication and authorisation | **FAIL (by design, documented)** | None on any endpoint. The code says so (`incidents.py`: "No authentication: reviewer is a free-text name"). |
| F20 | Upload validation (server side) | **PASS (by code and unit tests)** | Images: 10 MiB, 40 MP, decode check. Videos: 200 MiB, 5 min, 4096 px long side, extensions. A body-size guard returns 413. Not exercised live (it would need uploads). |

---

## 4. User Journey Findings

**A. Dashboard and navigation**
- Navigation is clear: Overview, Incidents (with pending count), Image detection, Upload video.
- A health indicator ("System online", "DB ok") and the API URL are shown in the sidebar.
- A "decision-support prototype" disclaimer is shown on the Overview and in the sidebar.
- At 390 px the layout overflows (R-05).

**B. Image detection**
- The page clearly says "Results are model output and need human review".
- Saving incidents is opt-in.
- Per the M6 report, the image page shows every worker, including Unknown statuses. This is more honest than the video page, but it looks "worse" to users (see section 5).

**C. Video processing**
- The journey is good: upload, progress, then a job page with incidents and video facts.
- Duplicate re-uploads are handled well and explained in the UI.
- Gaps:
  - The job list shows only the last 10 jobs (R-06).
  - Incidents are over-counted (R-01).
  - The job page lists only incidents, not per-worker statuses, so a reviewer cannot see what was Unknown.

**D. Annotated video**
- The strongest demo feature.
- Labels are clear: `ANALYSED t=…`, HELD, NOT ANALYSED, dashed boxes for "No helmet / No vest".
- The panel carries an "Unverified model output: it requires human review" notice and analysed/held counts.
- One labelling ambiguity (R-08): `W1 H:PRESENT V:MISSING 92%` shows the **person-detector** confidence next to the PPE status, which reads as "92% sure the vest is missing". The actual No-vest box is 60%.

**E. Incidents and review**
- Model output is never shown as confirmed. The badges say "Needs review". The Overview hint says "Unverified model output". The detail page asks the reviewer to "decide whether this model output shows a real PPE violation".
- Confirmation is two-step, and a second review returns 409.
- Gap: the incident detail has **no link to its video job or annotated video**. The reviewer sees one still frame and cannot jump to the moment in the video (R-09). The reverse link (job to incidents) exists.

**F. Backend and API**
- 15 routes. Validation is consistent: structured 422/404, 413 for oversized bodies, 416 for bad ranges.
- Path handling is safe:
  - evidence paths are confined;
  - job IDs are typed as UUID (a traversal attempt returned 404);
  - the annotated directory overlap check is in place.
- Risks:
  - no authentication (R-02);
  - the incident detail API returns the **absolute server path** of the uploaded video in `source.uri` (R-10);
  - 13 harmless `ConnectionResetError` tracebacks in the log, from browsers aborting video Range requests (Windows asyncio). This is log noise (R-12).

---

## 5. AI Pipeline Findings

What each layer does, and how far it is validated:

| Layer | What it does | Validated against ground truth? |
|---|---|---|
| **Detected (models)** | `yolov8n.pt` finds persons (imgsz 640, conf 0.25). `best.pt` finds Helmet / NoHelmet / Vest / NoVest boxes (imgsz 320, conf 0.25). | **Yes, for PPE boxes on still images only.** M6.1 eval, test split: see the table below. |
| **Inferred (backend)** | `associate_ppe` assigns PPE boxes to persons by region (head = top 40%, torso = 20–80%), with min confidence 0.5, min overlap 0.6 and ambiguity margin 0.15. Each worker gets PRESENT / MISSING / UNKNOWN. `PPERules` raises an incident only for MISSING with negative evidence ≥ 0.5 and no conflicting positive evidence. Video incidents are deduplicated only across *adjacent* analysed frames (person IoU ≥ 0.5). | **No direct ground truth.** Worker-level labels do not exist; M7 used derived labels only for diagnosis. |
| **Estimated (frontend)** | The AI Debug View's binary layer is an estimate, labelled ESTIMATED / LOW CONFIDENCE. | No. It is presentation only. |
| **Presented (annotated video)** | Draws stored results. No inference. HELD frames repeat the last result for up to 1 s. | Not applicable (no new predictions). |
| **Human review** | `unverified_model_output` until a person confirms or dismisses. | This is the only ground truth the system produces. |

**Per-class detection quality** (`runs/M6/m6_1_eval_20261204_001933/summary.csv`, `best.pt` at 320):

| Class | P @0.25 | R @0.25 | AP50 |
|---|---|---|---|
| Helmet | 0.502 | 0.780 | 0.648 |
| NoHelmet | 0.567 | 0.735 | 0.600 |
| NoVest | **0.357** | 0.728 | 0.428 |
| Vest | 0.661 | 0.851 | 0.832 |
| **mAP50** | | | **0.627** (0.623 with production NMS) |

Key facts:
- **Image and video run the same inference**, bit-identical on the same frame (M6 report).
- The perceived quality gap comes from:
  - worker size at the 320 px input (below about 60 px tall the model decides almost nothing);
  - video showing only confident incidents gathered over many frames.
- **NoVest is the weakest class.** About 2 in 3 raw NoVest boxes at the operating threshold are false positives on the test split. The 0.5 rule threshold filters many of them, but missing-vest incidents deserve the most reviewer scrutiny.
- **No accuracy claim can be made for video.** Video frames are unlabelled. The 29 test-database incidents are unreviewed model output.
- Duplicate counting (R-01) is a rules/aggregation issue, not a detection issue. It inflates counts even when each individual detection is correct.

---

## 6. Bugs and Risks

| ID | Severity | Component | Reproduction | Expected | Actual | Evidence | Recommended fix |
|---|---|---|---|---|---|---|---|
| R-01 | **High** | Rules / video aggregation (`evaluate_report`) | Open job ff9dbb51 (source #9) or `GET /incidents?source_id=9` | One incident per worker violation episode | 11 incidents. Person 3 missing helmet ×4 at 1 s intervals (frames 210–300); person 1 missing vest ×4 (1.5–8.0 s). | Test-database query (section 3, F10) | Merge across short gaps (Omar to choose 3, 5 or 10 s), as previously proposed. Already awaiting decision. |
| R-02 | **High** (Low on localhost only) | API | Any client: `POST /incidents/{id}/confirm` | Only authorised reviewers can review | No authentication; the reviewer name is free text | Route list, `incidents.py` docstring | Add a simple auth layer (API key or login) before any non-local use. Keep the backend bound to 127.0.0.1 until then. |
| R-03 | Medium | Model | n/a | Reliable NoVest | NoVest P = 0.357, AP50 0.428 | M6.1 eval | Communicate as a limitation in the demo. Longer term: more labelled NoVest data or a higher NoVest threshold, after evaluation. |
| R-04 | Medium | Annotated video storage | Generate for a 76 s 1080p video | Proportionate size and a retention policy | 509 MB for one job; 642 MB annotated in total vs 336 MB of uploads; no clean-up | `du`, status API | Decide a disk policy (pending): lower bitrate, cap or auto-expire outputs, and a delete endpoint. |
| R-05 | Medium | Frontend CSS | Open any page at 390 px width | Fits the viewport | Layout is 619 px wide; nav, badges and Refresh are clipped | `incident_29@390.png`; scrollWidth 619 on all 15 pages | Wrap or collapse the top navigation and header actions below 620 px. |
| R-06 | Low | Frontend, video upload page | Open `#/videos` with 13 jobs | All jobs reachable | Only the 10 most recent are listed, with no pagination | Page text "Recent uploads 13 total", 10 rows | Add pagination or "show more" (the API already supports `page`). |
| R-07 | Low (local) | Database server | n/a | Bound to localhost and password-protected | MariaDB listens on 0.0.0.0:3306 as root with no password | `netstat`; XAMPP defaults | Bind to 127.0.0.1 and set a password before any networked use. |
| R-08 | Low | Annotated video labels | Job 319a72f3 at 5 s | The percentage reflects PPE evidence | `W1 H:PRESENT V:MISSING 92%`, where 92% is person confidence | Screenshot `job_ready_seek5s@1440.png` | Label it `person 92%` or move it. |
| R-09 | Low | Frontend, incident detail | Open #29 | Link to the job, the video moment and the annotated video | Shows only source name and frame; no navigation | Page text | Add a link to the job page (and to the annotated video at the timestamp). |
| R-10 | Low | API | `GET /incidents/29` | No server filesystem layout exposed | `source.uri` contains the absolute upload path | Response body | Return the filename or a relative ID only. |
| R-11 | Low | Tests | `python -m unittest discover -s tests` | Tests write only to the system temp folder | 3 tests create temporary folders inside the project (`test_pipeline.py:164`, `:196`, `test_video.py:69`); removed afterwards, but folder timestamps change | `find -newer` after the run | Use the system temp folder, or monkeypatch the demo root. |
| R-12 | Info | Server log | Seek or close the annotated video in the browser | Quiet log | `ConnectionResetError` tracebacks (13) from asyncio Proactor on aborted Range requests | Backend log | Harmless. Optionally filter the logger, or run with the selector event loop. |
| R-13 | Info | Process | n/a | Version history | No git repository | `git` reports none | `git init` plus a first commit (with `.gitignore` for weights, runs and data), with Omar's approval. |

---

## 7. Prioritized Action Plan

**P0: before any demo where counts matter**
1. **Decide and fix video duplicate counting (R-01).** Choose the gap value (3, 5 or 10 s). This is the single biggest credibility issue.
2. **Keep the demo on localhost with the test database (R-02, R-07).** Do not expose ports 8000 or 3306. No code change needed; it is an operating rule.

**P1: next milestone**
3. Annotated video disk policy (R-04): bitrate, cap, expiry or delete.
4. Incident-to-job/video navigation (R-09) and job-list pagination (R-06). Small UI changes with high reviewer value.
5. Mobile header overflow (R-05).
6. Label clarity in the annotated video (R-08).
7. Put the project under git (R-13).

**P2: hardening**
8. Authentication for review endpoints (R-02) before any shared deployment.
9. Remove the absolute paths from the API (R-10). Tidy the test temporary folders (R-11) and log noise (R-12).
10. Model improvement for NoVest (R-03), only through a documented, evaluated training milestone.

---

## 8. Demonstration Readiness

The demo can be given **today** on the running test backend (`safety_monitor_test`) with existing data. It needs no upload, no review action and no new render.

Suggested sequence (about 8 minutes):

1. **Overview** (`#/`): 29 candidates, all "Awaiting review". Point out the "decision-support prototype" disclaimer.
2. **Incidents** (`#/incidents`): filter by type "Missing safety vest", then status "Confirmed violation" (empty state).
3. **Incident #29** (`#/incidents/29`): evidence image, NoHelmet 55%, region overlap 82%, frame 300 at 10.01 s. Show the review panel but **do not click**. Explain the two-step confirmation and that a second review is refused.
4. **Upload video page** (`#/videos`): show the limits and the job list, including "0 new · 4 already recorded" for a duplicate upload.
5. **Job 319a72f3** (`#/videos/319a72f3-34f3-4611-b01b-55a77d58b857`): 4 incidents, then the **annotated video**. Play, pause and seek; point out ANALYSED vs HELD; Download MP4.
6. **Job cbb494a0** (`#/videos/cbb494a0-0a18-46fe-ac26-c110c0809b4f`): a 76 s video with **no incidents**, as a negative example, with a ready annotated video.
7. Optionally, **job ff9dbb51** (`#/videos/ff9dbb51-cd01-46eb-8a1b-2bdcfc04c1a8`): only if you present the duplicate-count limitation openly. Otherwise skip it until R-01 is fixed.
8. Close with the evaluation table (section 5) and say plainly: still-image AP50 0.627; video is unlabelled; every output needs review.

Avoid in the demo:
- the 390 px mobile view (R-05);
- clicking Generate on `none` jobs (it creates persistent output and takes time);
- any confirm or dismiss on the real database.

The image-detection journey needs an upload. It does not persist unless "Save incidents" is ticked, but by the audit rules it was not run. Omar can decide whether to include a live image upload in the demo.

---

## 9. Explicitly Untested Items

| Item | Reason |
|---|---|
| Image upload and detection, AI Debug View with live data | Requires an upload (forbidden) |
| Video upload, processing progress, retry | Requires new jobs (forbidden) |
| Confirm / dismiss, review notes, 409 on re-review (live) | Review actions forbidden; covered by unit tests only |
| Annotated video generate, queued/rendering progress, failure state, 409 on double request (live) | Would create persistent output; covered by unit tests and the M1 report |
| Server-side upload limits (413, duration, resolution) live | Requires uploads; verified by code and unit tests |
| Behaviour against the real database through the API | No backend serves it; starting one requires a service change |
| Backend startup guard and failure modes | Requires a restart |
| Browsers other than headless Chrome; real mobile devices | Not available; emulation only |
| Accuracy on video | No ground-truth labels exist |
| Concurrency and load (multiple simultaneous jobs) | Would create jobs |
| GPU path | Production config is CPU; not in scope |

---

## 10. Integrity Confirmation

- **Project writes:** only this file. A `find -newer` scan after all checks found **no** new or modified project files, excluding this report. Excluded from the scan: `.venv`, `dataset`, `.tools`, `frontend/node_modules`, `runs/test_env/uploads`.
- **Transient effects disclosed:**
  - The backend test suite created and removed temporary folders inside the project. No files remain, but the root and `runs/PPE/step4_person_association` folder timestamps changed (R-11).
  - Vite touched its own lock folder `frontend/node_modules/.vite/lock`.
  - Vitest ran with `--no-cache --no-fsModuleCache`.
  - The build went to the scratchpad (`--outDir`), not `frontend/dist`.
- **Databases:** a full snapshot before and after this audit (checksums, counts and every incident's review status in both databases, model and code hashes, config, storage manifest) is **identical**. The real-database section also matches the earlier M6 baseline.
- **Incident #3 (real database):** `confirmed`, reviewed 2026-12-02 22:30:34. Unchanged and not touched.
- **Requests:** only GET, HEAD and OPTIONS were sent. The browser script blocked any other method at the protocol level, and none was attempted. The backend POST count is unchanged (19, all from earlier sessions).
- **Services:** none started, stopped or reconfigured. Nothing installed. No model training or evaluation was run.
- **Credentials:** none reproduced in this report.

### Commands run (automated checks)

| Check | Command | Exit | Result |
|---|---|---|---|
| Backend tests | `.venv/Scripts/python.exe -B -m unittest discover -s tests` (with `SAFETY_DB_URL` and `SAFETY_TEST_DB_URL` unset, `YOLO_AUTOINSTALL=false`, `PYTHONDONTWRITEBYTECODE=1`) | 0 | `Ran 178 tests in 25.186s — OK` (one expected FFmpeg "moov atom not found" message from a corrupt-file test) |
| Frontend tests | `node node_modules/vitest/vitest.mjs run --no-cache --no-fsModuleCache` | 0 | `Tests 112 passed (112)` |
| Production build | `node node_modules/vite/bin/vite.js build --outDir <scratchpad>/audit/dist --emptyOutDir` | 0 | 31 modules; JS 327.05 kB (97.23 kB gzip); CSS 35.50 kB |
| Python syntax | `python -B -I` with `ast.parse` over `src/`, `tests/`, `scripts/` | 0 | 66 files parsed, 0 errors |
| API health | `curl http://127.0.0.1:8000/health` | 0 | healthy, models loaded, database ok |
| Browser walkthrough | `node browse.mjs` (headless Chrome, CDP, 15 pages × 2 widths) | 0 | 0 JavaScript exceptions; 0 non-GET requests; video play and seek OK |
