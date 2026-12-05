
# AI Construction Safety Monitor

An AI-powered system for monitoring Personal Protective Equipment (PPE) compliance at construction sites using Computer Vision.

## Project Overview

The system aims to detect workers and identify whether they are wearing the required safety equipment.

## PPE Detection Classes

| Class ID | Class Name |
|---|---|
| 0 | Helmet |
| 1 | NoHelmet |
| 2 | NoVest |
| 3 | Vest |

## Dataset

**Dataset:** Personal Protective Equipment (PPE)

**Source:** Mendeley Data

https://data.mendeley.com/datasets/zkzghjvpn2/6

- Total images: 2,286
- Original classes: 4
- Annotation format: YOLO

Dataset images are maintained locally and are not included in this repository.

## Technology Stack

- Python
- YOLOv8n
- OpenCV
- PyTorch
- FastAPI
- MySQL
- React

## Project Structure

Folders that exist today:

- `dataset/`: Dataset configuration and local data (not committed).
- `src/pipeline/`: Shared person/PPE inference pipeline (class map, canonical weights and settings).
- `src/person_detection/`, `src/monitoring/`, `src/safety_rules/`: Person detection, PPE association, video sampling and incident rules.
- `src/detection/`, `src/data_preparation/`: Training, evaluation, analysis scripts and the image/video runners.
- `src/api/`: FastAPI prototype: image analysis, optional incident persistence, incident review endpoints.
- `src/db/`: SQLAlchemy models, incident persistence, queries/review lifecycle, video-incident ingest and table setup.
- `frontend/`: React + Vite incident review dashboard (overview, incidents table, incident detail with human review).
- `tests/`: Unit tests.
- `best.pt`, `yolov8n.pt` (project root): canonical PPE checkpoint and COCO person checkpoint.

The database was developed against a local MariaDB 10.4 server (XAMPP) because Docker is not installed on the development machine; a Docker MySQL setup has not been created.

## Implementation Plan

1. Dataset Preparation — **complete for prototype use**; annotation quality and scene leakage remain open.
2. YOLO Model Training — **baseline complete**; no retraining justified yet.
3. Model Evaluation — **complete for prototype progression**; label verification remains partial.
4. Person Detection and Association — **partial**; image prototype and synthetic tests exist, but PPE ownership needs independent human verification.
5. Video Processing — **partial**; local-file prototype, focused tests and one sample run exist; broader video validation remains pending.
6. Safety Rules — **partial**; experimental PPE incident rules and tests exist; event-level validation remains pending.
7. Backend and Database — **MVP implemented (P1)**: incidents, detection evidence and image/video sources are stored in MySQL/MariaDB; evidence images are files. Endpoints list/filter incidents, return details with evidence, and record human confirm/dismiss reviews. No authentication, streaming or alerting.
8. Frontend Integration — **MVP implemented (P2)**: React dashboard with live statistics, filterable incident table, evidence images and confirm/dismiss review against the real API. No authentication.
9. Final System Integration — not started.

## Canonical inference configuration

The API, the image demo (`src/detection/demo_person_ppe.py`) and the video runner (`src/detection/process_video.py`) all run inference through one shared module, [`src/pipeline/ppe_pipeline.py`](src/pipeline/ppe_pipeline.py). Settings are defined only there.

| Setting | Value | Basis |
|---|---|---|
| PPE checkpoint | `best.pt` (project root), SHA-256 `949868ad6938a30ac1b380c25e0ceb6eebb17ece9fbf0a00953b453143503f23` | Identical to `runs/detect/runs/PPE/balanced_30_epochs/weights/best.pt`, the checkpoint in the saved Step 3 evaluation. |
| PPE image size | 320 | Evaluated image size (mAP50 0.6815 on validation). |
| PPE detector confidence | 0.25 | The only operating threshold at which `best.pt`@320 has a saved fixed-threshold evaluation (`runs/PPE/step3_evaluation/review_20261118_01/small_object_fixed_threshold.txt`: 649 TP / 581 FP / 180 FN at IoU 0.5) and the setting of the saved video run `sample_01`. The 0.001 used for mAP is a metric sweep, not an operating threshold. |
| PPE NMS IoU | 0.7 (Ultralytics default) | As in the evaluation. |
| Person detector | `yolov8n.pt`, image size 640, confidence 0.25 | Unchanged. |
| Association | min confidence 0.5, min region overlap 0.6, ambiguity margin 0.15 | Unchanged defaults of `associate_ppe`. |
| Incident rules | match IoU 0.5, min confidence 0.5 | Unchanged defaults of `PPERules`. |
| Device | CPU | Unchanged. |

**Change from earlier behaviour:** the API and image demo previously used `best_416.pt` at image size 416 and confidence 0.30. That checkpoint has no training run or evaluation in the repository and is **not** canonical; the file is retained but unused. API/demo outputs therefore differ from earlier runs. The video runner's default weights path moved from `../runs/detect/.../best.pt` to the byte-identical root `best.pt`; its detection settings are unchanged. The 0.25 threshold is a documented evaluated setting, not a tuned or validated safety operating point.

## Prototype API

```powershell
$env:SAFETY_DB_URL = "mysql+pymysql://root@127.0.0.1:3306/safety_monitor?charset=utf8mb4"   # optional, see below
.\.venv\Scripts\python.exe -m uvicorn src.api.main:app --host 127.0.0.1 --port 8000
```

Interactive documentation is served at `http://127.0.0.1:8000/docs`.

| Endpoint | Purpose |
|---|---|
| `GET /health` | 200 when both checkpoints load and the database (if configured) answers; otherwise 503. Reports `models_loaded` and `database` (`ok`, `unavailable`, `not_configured`). |
| `POST /predict/image` | JPEG/PNG/BMP/WebP up to 10 MiB and 40 megapixels. Returns detections, per-person PPE statuses and incident candidates, plus (since P4) `image` (decoded width, height, size, content type) and `processing_ms`. With `?persist=true` (optional `&camera_label=...`), incidents and evidence images are also stored and a `persistence` block lists created and duplicate incident IDs and `incident_ids`, where `incident_ids[i]` is the stored incident of `incidents[i]`. Without `persist`, nothing is stored. Rejections keep their HTTP status and message, with the codes `unsupported_image_type`, `empty_image`, `invalid_image` (400) and `image_too_large` (413). |
| `GET /incidents` | Newest first. Filters: `status` (`unverified_model_output`, `confirmed`, `dismissed`), `type` (`missing_helmet`, `missing_vest`), `date_from`/`date_to` (inclusive UTC dates `YYYY-MM-DD` on detection time), `source_id`. Pagination: `page` (from 1), `page_size` (1–100, default 20). |
| `GET /incidents/{id}` | Incident details, supporting detections (`evidence`), source and review metadata. |
| `GET /incidents/{id}/evidence-image` | Evidence JPEG: the frame with the person (yellow) and the NoHelmet/NoVest box (red). |
| `POST /incidents/{id}/confirm`, `POST /incidents/{id}/dismiss` | Body `{"reviewer": "name", "note": "optional"}`. Only an `unverified_model_output` incident can be reviewed, exactly once; a second review returns 409. |

- Inference runs in a worker thread and is serialised across requests; database and file I/O also run in worker threads, never on the event loop.
- Every error response has the shape `{"detail": "<message>", "code": "<machine code>"}`; validation errors (422) also include `errors`. Codes include `validation_error`, `invalid_date_range`, `incident_not_found`, `already_reviewed`, `database_not_configured`, `database_unavailable`, `payload_too_large`. Internal details are logged server-side only.
- **Every new incident is stored as `unverified_model_output`.** Only a person calling confirm/dismiss changes it. There is no authentication: `reviewer` is a free-text name recorded with the review time and note.

## Dashboard (React + Vite)

The dashboard in `frontend/` reads everything from the API; it has no built-in data.

- **Overview**: the counts (total, awaiting review, confirmed, dismissed and per violation type) are the `total` values of filtered `GET /incidents` queries, plus the latest incidents.
- **Incidents**: filters for review status, type and UTC date range, and pagination with 10–100 rows. They are kept in the URL, e.g. `#/incidents?status=confirmed`. The search box only searches the rows loaded on the current page: ID, type, status, source or camera. An ID can also be opened directly.
- **Incident detail**: the evidence image from `/incidents/{id}/evidence-image`, type, confidence, detection time, source, frame and offset, supporting detections, and the review record.
- **Human review**: Confirm or Dismiss with an optional reviewer name and note. Each decision needs a second click, buttons are disabled while saving, and a double click sends one request. API errors are shown with their code; a 409 reloads the current state. After a review, the incident, list and statistics reload from the API. The API requires a reviewer name, so a blank name is recorded as `Unnamed reviewer (dashboard)`.

**Node.js**: the dashboard needs Node.js 20+. Development used the portable Node.js 26.14.0 LTS in `.tools/node/` (official zip, SHA-256 checked against nodejs.org). It is not installed system-wide; prefix `PATH` with it as below, or use any installed Node.js 20+.

**API address**: set `VITE_API_BASE_URL`; the default is `http://127.0.0.1:8000`. See `frontend/.env.example`. For a production build the value is fixed when you build. The backend accepts browser requests only from origins listed in `SAFETY_CORS_ORIGINS` (comma-separated). The default covers `http://localhost` and `http://127.0.0.1` on ports 5173 (dev) and 4173 (preview).

### Run the full application (Windows PowerShell, from the project root)

```powershell
# 1. Database: start MariaDB (XAMPP control panel, or:)
C:\xampp\mysql\bin\mysqld.exe --defaults-file=C:\xampp\mysql\bin\my.ini --standalone

# 2. Backend (new terminal)
$env:SAFETY_DB_URL = "mysql+pymysql://root@127.0.0.1:3306/safety_monitor?charset=utf8mb4"
.\.venv\Scripts\python.exe -m uvicorn src.api.main:app --host 127.0.0.1 --port 8000

# 3. Dashboard (new terminal)
$env:Path = "$PWD\.tools\node;$env:Path"
cd frontend
npm install          # first time only (uses package-lock.json)
npm run dev          # development: http://127.0.0.1:5173
# or: npm run build; npm run preview   -> production build at http://127.0.0.1:4173

# Frontend tests (mocked API, no backend needed)
npm test
```

## Database setup (MySQL/MariaDB)

The schema has three tables:

- `sources`: an analysed image upload or video file, identified by the SHA-256 of its content, with an optional camera label.
- `incidents`: type, confidence, frame index and time offset, detection time, person box, evidence-image path, and review status/reviewer/time/note.
- `evidence`: the NoHelmet/NoVest detections that support an incident.

Evidence images are JPEG files under `runs/evidence/` (override with `SAFETY_EVIDENCE_DIR`). Only their relative paths are stored in the database; no image or video bytes are.

1. Start a MySQL 8 or MariaDB 10.4+ server. Development used XAMPP's MariaDB 10.4.32: start it from the XAMPP control panel, or run `C:\xampp\mysql\bin\mysqld.exe --defaults-file=C:\xampp\mysql\bin\my.ini --standalone`.
2. Create the databases. A dedicated user is recommended over `root`:
   ```sql
   CREATE DATABASE safety_monitor CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
   CREATE DATABASE safety_monitor_test CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;  -- for tests only
   CREATE USER 'safety_app'@'localhost' IDENTIFIED BY '<choose a password>';
   GRANT ALL PRIVILEGES ON safety_monitor.* TO 'safety_app'@'localhost';
   GRANT ALL PRIVILEGES ON safety_monitor_test.* TO 'safety_app'@'localhost';
   ```
3. Point the application at the database and create the tables:
   ```powershell
   $env:SAFETY_DB_URL = "mysql+pymysql://safety_app:<password>@127.0.0.1:3306/safety_monitor?charset=utf8mb4"
   .\.venv\Scripts\python.exe src/db/manage.py init     # creates missing tables; never drops anything
   .\.venv\Scripts\python.exe src/db/manage.py check
   ```
4. Store the incidents of a processed video. Incidents come from the unchanged `evaluate_report` rules, so one contiguous episode across consecutive frames is one incident. Running it again on the same input stores nothing new.
   ```powershell
   .\.venv\Scripts\python.exe src/db/ingest_video.py runs/PPE/step5_video/<run>/results.json --video path\to\source.mp4 --camera-label "Gate 1"
   ```

If `SAFETY_DB_URL` is unset, image analysis still works, while `persist=true` and the `/incidents` endpoints return 503 `database_not_configured`. Duplicate protection: each incident has a unique key built from the source content hash, frame, incident type and person box. Re-uploading the same image or re-ingesting the same video therefore never duplicates incidents, including under concurrent requests. Separate uploads of *different* images are independent analyses; there is no cross-image person tracking.

Tests use a temporary SQLite database by default and never touch `safety_monitor`. To run the database tests against a server, use a database whose name ends in `_test`; its tables are dropped and recreated:

```powershell
$env:SAFETY_TEST_DB_URL = "mysql+pymysql://safety_app:<password>@127.0.0.1:3306/safety_monitor_test?charset=utf8mb4"
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

## Video upload and processing (P3, backend)

Upload a construction-site video; a background worker runs it through the existing pipeline (2 FPS sampling, person/PPE detection, association, `evaluate_report` rules) and stores the incidents and evidence images exactly as `ingest_video.py` does. New incidents are always `unverified_model_output` and need human review.

| Endpoint | Purpose |
|---|---|
| `POST /videos` | multipart `file` (+ optional `camera_label`) → `202` with a queued job |
| `GET /videos/{job_id}` | `queued` → `processing` → `completed` or `failed`, with processed/expected frames, progress, incident counts, `source_id` and error |
| `GET /videos` | recent jobs, newest first |
| `POST /videos/{job_id}/retry` | re-queue a `failed` job (`409` otherwise) |

The incidents of a job are `GET /incidents?source_id=<job.source_id>`.

- **Limits:** `.mp4 .mov .avi .mkv`, at most 200 MiB (enforced while the request is received, also for chunked uploads), 5 minutes, and 4096 px on the longest side. The first frame must decode. At most 5 jobs can be queued or processing at once (`429 queue_full`).
- **Storage:** `runs/uploads/<job uuid>/<sanitised name>` (override with `SAFETY_UPLOAD_DIR`). The client's file name is only displayed. The per-frame `results.json` is kept next to the video. No annotated video is written.
- **Status values:** a job with some failed frames is `completed` with `frame_errors > 0` and `rules_status: "partial"`. If no frame succeeds, the job is `failed`. A job interrupted by a server restart becomes `failed` and can be retried.
- **Re-processing:** the same file can be uploaded again. Deduplication keys make the re-run store no duplicates (`incidents_already_recorded`), and existing reviews are kept.
- **Memory:** evidence frames are decoded one at a time (`SequentialFrames`), not all held in memory as `ingest_video.read_frames` does.
- **Timing:** about 0.4 s per sampled 4K frame on CPU in the M2 demo, so roughly 0.8 min of processing per minute of video. Image analysis requests wait at most one frame, because they share the model lock.
- **Database:** video jobs need the additive `video_jobs` table (`manage.py init` creates it; existing tables are untouched). Without it, `/videos` answers `503 video_jobs_unavailable` and nothing is written.

**In the dashboard:** open **Upload video** (`#/videos`) and pick a file. You'll see its name and size, any validation errors, and the real upload progress.
- After the upload, the job page (`#/videos/<job id>`) checks the status every second until the job is completed or failed. It shows processed and expected frames, progress when the frame count is known, new and already-recorded incidents, and a warning for partial processing.
- A failed job has a **Retry processing** button.
- **Open in Incidents page** shows the video's incidents in the normal incident list, filtered by `source_id`, which you can remove from the filter chip.
- **Recent uploads** refreshes itself while any job is queued or processing.

## Image detection (P4)

Open **Image detection** (`#/images`) in the dashboard. It uses the existing `POST /predict/image`, so detection, association, rules and persistence are the same as for every other image.
- **Choosing images:** select or drop several JPG, JPEG or PNG images (up to 20 per session). Each shows a preview, its name and size, and any validation error. You can remove an image before it is analysed.
- **Running detection:** **Run detection** sends the images one at a time. Each shows Waiting, Analysing, Done or Failed, and a failed image has its own **Retry** without stopping the others.
- **Results for each image:**
  - an **Original image / Detection result** switch; the result view draws the boxes in a colour per class, with label and confidence (No helmet and No vest boxes are also dashed)
  - each worker with their helmet and vest status, the linked detections, and the reason when a status is Unknown
  - the violations, with the processing time
  - when saved, the incident ID and its current review status, linking to the incident page (evidence, Confirm/Dismiss) and to the Incidents page filtered by the image's source
- **Saving:** **Save incidents for review** is on by default and can be turned off before a run; when off, nothing is stored. Saved incidents start as `unverified_model_output`. Analysing the same image again reports the existing incidents as already recorded instead of creating new ones. A worker with an Unknown status never creates an incident.
- **Keeping results:** results stay in memory for the browser session, including when you open an incident and come back. They are not stored anywhere else and disappear when the page is reloaded.

## Project Status

Dataset preparation, YOLOv8n training, and validation evaluation have been completed for prototype progression. Step 3 includes automated dataset checks and a reproducible validation baseline; human annotation verification remains partial, with suspected incomplete and potentially incorrect labels. Step 4 has an initial person detection and PPE association prototype. The current model is experimental and does not establish reliable worker-level compliance.

The [Steps 1–4 decision report](STEP_1_4_DECISION.md) describes the smallest outstanding review and the limits for beginning video processing.

## Person and PPE association prototype

Step 4 has an image-only prototype using the local COCO `yolov8n.pt` person class and the canonical four-class PPE checkpoint `best.pt` (see above). Head and torso regions are geometric approximations. Missing, low-confidence, conflicting or ambiguously assigned evidence can yield `UNKNOWN`; `MISSING` requires explicit associated NoHelmet or NoVest evidence. Thresholds are experimental and worker-level accuracy has not been validated.

From the project root, run the unit tests and an image demo using a new output directory:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_association.py' -v
.\.venv\Scripts\python.exe src/detection/demo_person_ppe.py test_images/construction.jpg --output runs/PPE/step4_person_association/demo_NEW_ID
```

The demo writes image results and `results.json` to the new directory and refuses to reuse an existing directory. Local checkpoints are required; their paths can be supplied using `--person-weights` and `--ppe-weights`. This is not video monitoring or an alerting system.

## Experimental local-video processing

The file-based runner samples source frames at a configurable rate and applies the same person detector, PPE detector and association logic. It writes `annotated.mp4` and `results.json` to a **new** directory under `runs/PPE/step5_video/`; failed frames contain errors rather than PPE decisions. Person IDs are per frame and do not track workers. No alerts are implemented.

```powershell
.\.venv\Scripts\python.exe src/detection/process_video.py path\to\sample.mp4 --fps 2 --output runs/PPE/step5_video/sample_NEW_ID
.\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_video.py' -v
```

`--fps` specifies samples per source second, capped at the source frame rate; it does not promise processing speed. Timestamps are estimated from frame index and reported FPS, so variable-frame-rate input may be inaccurate. The annotated video contains sampled frames at a fixed output FPS; its timing is approximate if sampling intervals vary or frames are dropped. The JSON records per-frame timestamps, detections, association evidence and errors. Check the final status and errors before interpreting results. Local weights may be supplied with `--person-weights` and `--ppe-weights`; output requires an available OpenCV MP4 codec. One sample clip has been processed; representative video validation is pending.

## Experimental PPE safety rules

Apply the rules as a separate step to an existing video `results.json`; this preserves the original detections and does not rerun inference:

```powershell
.\.venv\Scripts\python.exe src/safety_rules/evaluate_ppe_rules.py runs/PPE/step5_video/sample_01/results.json --output runs/PPE/step5_video/rules_NEW_ID
.\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_ppe_rules.py' -v
```

`incidents.json` contains unverified model-derived candidates, not confirmed violations. A candidate requires an associated `MISSING` status and explicit matching NoHelmet/NoVest evidence of at least 0.5 confidence; UNKNOWN, explanations signalling uncertainty and conflicting confident evidence suppress it. Consecutive sampled frames are matched only when their person boxes have a unique mutual overlap of IoU at least 0.5. Each PPE type is reported once during a contiguous missing-evidence episode. Frame errors, gaps, absent people, uncertainty or ambiguous matches reset continuity; the same person may then create a new candidate. Box overlap is not identity tracking and can incorrectly split or merge people, so event-level validation is still required.
