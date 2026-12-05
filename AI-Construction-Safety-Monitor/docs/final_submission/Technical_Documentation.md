# AI Construction Safety Monitor — Technical Documentation

Status: prototype decision-support system. Every statement below was checked against the source code in this folder (December 2026). Features that are **not implemented** are marked as such. Where something could not be verified, it is marked **Not verified**.

## Contents

1. [Architecture and component responsibilities](#1-architecture-and-component-responsibilities)
2. [Backend architecture](#2-backend-architecture)
3. [Frontend architecture](#3-frontend-architecture)
4. [AI pipeline](#4-ai-pipeline)
5. [Safety rules and incident generation](#5-safety-rules-and-incident-generation)
6. [Video processing and frame sampling](#6-video-processing-and-frame-sampling)
7. [M10 duplicate grouping](#7-m10-duplicate-grouping)
8. [Annotated Video](#8-annotated-video)
9. [AI Debug View](#9-ai-debug-view)
10. [Database entities](#10-database-entities)
11. [API workflow](#11-api-workflow)
12. [Retention (manual, dry run)](#12-retention-manual-dry-run)
13. [Configuration and environment variables](#13-configuration-and-environment-variables)
14. [Installation and local execution](#14-installation-and-local-execution)
15. [Troubleshooting](#15-troubleshooting)
16. [Security considerations](#16-security-considerations)
17. [Implemented versus future functionality](#17-implemented-versus-future-functionality)

## 1. Architecture and component responsibilities

| Component | Location | Responsibility |
|---|---|---|
| Shared inference pipeline | `src/pipeline/ppe_pipeline.py` | Loads both models, defines all inference settings, and runs detection, association and rules for one frame. It is the only place where settings are defined. |
| Person detection | `src/person_detection/` | COCO person class from `yolov8n.pt`. |
| PPE association | `src/monitoring/association.py` | Links PPE detections to people and decides PRESENT / MISSING / UNKNOWN. |
| Video sampling | `src/monitoring/` | Frame sampling and per-frame results for video. |
| Safety rules | `src/safety_rules/ppe_rules.py` | Turns MISSING statuses with confident evidence into incident candidates; per-track episodes in video. |
| Duplicate grouping (M10) | `src/safety_rules/incident_grouping.py` | Groups repeated video candidates of the same track and violation within 5 s. |
| AI Debug View support | `src/pipeline/debug_trace.py` | Observation-only trace of raw candidates, associations and rule checks. |
| REST API | `src/api/` | FastAPI app: images, incidents, reviews, videos, annotated videos. |
| Database layer | `src/db/` | SQLAlchemy models, persistence, queries, review lifecycle, table setup (`manage.py`), video ingest. |
| Video job worker | `src/processing/video_worker.py` | Background processing of uploaded videos. |
| Annotated Video | `src/processing/annotated_video.py`, `src/api/annotated_videos.py` | Optional rendering of existing results onto a playable MP4. |
| Retention report | `src/processing/annotated_retention.py` | Manual dry-run report of old annotated videos. |
| Dashboard | `frontend/` | React + Vite single-page application. |
| Tests | `tests/`, `frontend/src/**/*.test.*` | Backend `unittest` suites and frontend Vitest suites. |

## 2. Backend architecture

- **Framework:** FastAPI application `src.api.main:app` (title "AI Construction Safety Monitor", version `0.3.0-prototype`), served by Uvicorn.
- **Models** are loaded once, on first use, and then reused. Inference runs on the **CPU** in a worker thread and is **serialised by a lock**, so one frame is analysed at a time. Database and file I/O also run in worker threads, never on the event loop.
- **Video jobs** run in a background worker, one job at a time, oldest first. At most 5 jobs can be queued or processing.
- **Annotated videos** are rendered in a separate background thread, one render at a time.
- **Errors** always have the shape `{"detail": "<message>", "code": "<machine code>"}`. Internal details are logged on the server only.
- **No authentication.** CORS is restricted to the origins in `SAFETY_CORS_ORIGINS`.

## 3. Frontend architecture

- React 19 single-page application built with Vite. It reads everything from the API and has no built-in data.
- Hash-based routes: `#/` (Overview), `#/incidents`, `#/incidents/<id>`, `#/images` (Image detection), `#/videos` (Upload video), `#/videos/<job id>` (Video processing job).
- Incident filters are kept in the URL, for example `#/incidents?status=confirmed`.
- Image detection results are kept in memory for the browser session only; they disappear on page reload.
- The API address is set at build time through `VITE_API_BASE_URL` (default `http://127.0.0.1:8000`).
- The dev server is fixed to `127.0.0.1:5173` and the preview server to `127.0.0.1:4173` (`frontend/vite.config.js`).

## 4. AI pipeline

### 4.1 Models and settings

All settings are defined in `InferenceSettings` in `src/pipeline/ppe_pipeline.py`:

| Setting | Value |
|---|---|
| Person detector | `yolov8n.pt` (COCO), image size 640, confidence 0.25 |
| PPE detector | `best.pt`, image size 320, confidence 0.25, NMS IoU 0.7 (Ultralytics default) |
| PPE checkpoint SHA-256 | `949868ad6938a30ac1b380c25e0ceb6eebb17ece9fbf0a00953b453143503f23` |
| Association | minimum confidence 0.5, minimum region overlap 0.6, ambiguity margin 0.15 |
| Rules | match IoU 0.5, minimum confidence 0.5 |
| Device | CPU |

The 0.25 detector threshold is the evaluated operating point of `best.pt` at 320 px. It is a documented setting, **not** a tuned or validated safety threshold. `best_416.pt` is kept in the folder but is not used.

### 4.2 PPE classes

The PPE checkpoint must have exactly this class map; loading fails otherwise:

| ID | Class | Meaning | Dashboard label |
|---|---|---|---|
| 0 | Helmet | helmet worn | Helmet |
| 1 | NoHelmet | head without helmet | No helmet |
| 2 | NoVest | torso without vest | No vest |
| 3 | Vest | vest worn | Vest |

### 4.3 Person and PPE detection

For each frame, the person detector returns person boxes and the PPE detector returns PPE boxes, both in image pixel coordinates. Detections below the 0.25 confidence threshold are discarded by the detector.

### 4.4 Association and its limitations

`associate_ppe` (`src/monitoring/association.py`) links PPE detections to people:

- **Regions:** the helmet region is the top 40 % of the person box; the vest region runs from 20 % to 80 % of its height. These are **geometric approximations, not pose estimation**.
- A PPE detection counts for a person only if its confidence is at least 0.5 and at least 60 % of its box lies in that person's region.
- If two people compete for one detection and their overlaps are within 0.15 of each other, the detection is assigned to nobody and the item becomes UNKNOWN for all of them.
- Per person and item the result is **PRESENT**, **MISSING** (only with explicit NoHelmet/NoVest evidence) or **UNKNOWN** (no confident evidence, conflicting evidence or ambiguity).
- Person IDs are only stable within one call (one image or one frame).

**Limitations:** overlapping workers, unusual postures, partly visible people and small distant workers can lead to wrong or Unknown assignments. Worker-level accuracy of the association has not been independently validated.

## 5. Safety rules and incident generation

`PPERules` (`src/safety_rules/ppe_rules.py`):

- A candidate is produced for a worker and PPE type when the status is **MISSING**, a matching NoHelmet/NoVest detection has confidence ≥ 0.5 (match IoU 0.5), and there is no conflicting confident positive (Helmet/Vest) detection.
- **UNKNOWN never produces an incident.**
- Two incident types exist: `missing_helmet` and `missing_vest`.
- **Single images:** each image is analysed on its own; there is no tracking across images.
- **Video:** people are linked between *adjacent sampled frames* when their boxes have a unique mutual IoU ≥ 0.5. Each PPE type is reported once per contiguous "missing" episode of such a track. Frame errors, gaps, absence, uncertainty, ambiguous matches or non-increasing time reset the track; the same worker may then produce a new candidate. Box overlap is not identity tracking.
- Every stored incident starts as `unverified_model_output` ("Needs review"). Only a human review changes it.
- **Deduplication:** every incident has a unique `dedup_key` (SHA-256 of the source fingerprint, frame, type and rounded person box). Sources are unique by the SHA-256 of their content. Processing the same image or video again reports existing incidents as "already recorded" and creates nothing new.

## 6. Video processing and frame sampling

1. `POST /videos` accepts `.mp4 .mov .avi .mkv` up to 200 MiB (enforced while receiving), 5 minutes and 4096 px on the longest side; the first frame must decode. If 5 jobs are already active the answer is `429 queue_full`.
2. The file is stored under the upload directory (`<upload dir>/<job id>/<sanitised name>`). The client file name is only displayed.
3. The worker samples the video at **2 frames per second** and runs the shared pipeline on each sampled frame. Per-frame results are written to `results.json` next to the upload.
4. The rules (`evaluate_report`) produce candidates, **M10 grouping** reduces them (section 7), and the remaining incidents are stored with evidence images.
5. Job states: `queued` → `processing` → `completed` or `failed`. A job with some failed frames is `completed` with `frame_errors > 0` and `rules_status: "partial"`. If no frame succeeds, the job is `failed`. A job interrupted by a server restart becomes `failed`. `POST /videos/{id}/retry` re-queues a failed job.
6. Evidence frames are decoded one at a time.

**Timing (documented earlier demo):** about 0.4 s per sampled 4K frame on CPU. Image requests wait for at most one frame, because they share the model lock.

## 7. M10 duplicate grouping

Implemented in `src/safety_rules/incident_grouping.py` and called by the video worker (`src/processing/video_worker.py`) and the command-line video ingest (`src/db/ingest_video.py`). It does **not** apply to single images.

- **Grouping key:** the same evaluation (one video job and source), the same valid integer track ID (`dedup_person_id`) and the same PPE type. `person_id` (detector order) is never used.
- **Window:** fixed 5.0 s from the group's **first** occurrence, inclusive (`0 ≤ t − t_first ≤ 5.0`, with a 1e-6 tolerance). Later occurrences never extend the window. The first candidate outside it starts a new group.
- Candidates without a valid integer track ID, or earlier than their group's first occurrence, are never grouped.
- The **first occurrence is stored unchanged** (timestamp, frame, boxes, evidence). Grouped candidates are not stored.
- Job counts: `incidents_detected` is the count after grouping; it equals new plus already-recorded incidents.
- Existing stored incidents are **not regrouped**.
- **Limitation:** grouping only works within one track. When the track breaks (fast movement, occlusion, crossing workers, camera movement, leaving the frame, frame errors), a new track starts and a new incident can be created for the same person.
- Grouped candidates are written to the application log (`safety_monitor.video`), but the default server output does not show these INFO messages.

## 8. Annotated Video

Optional, and **off by default**.

- **Enable:** set `SAFETY_ANNOTATED_VIDEO` to `1`, `true`, `yes` or `on` before starting the backend. Output goes to `SAFETY_ANNOTATED_DIR` (default: an `annotated` folder next to the upload folder). The server refuses a directory that is, contains or lies inside the upload or evidence directory.
- **What it uses:** the job's original upload and its existing `results.json`. It **never runs a model, never writes to the database, and never changes jobs or incidents**.
- **Rendering:**
  - every decoded frame, at the original frame rate;
  - scaled down to fit 1280×720 (720×1280 for portrait video);
  - H.264 MP4 through the Windows Media Foundation encoder; no audio.
- **Frame labels:**
  - **ANALYSED** frames show that frame's detections;
  - frames between samples show the last analysed result as **HELD from t=…**, for at most two sampling intervals (1.0 s at 2 fps), with thinner boxes;
  - other frames are marked **NOT ANALYSED** and have no boxes.
- **Box colours:**

  | Class | Colour |
  |---|---|
  | Person | #2563eb |
  | Helmet | #15803d |
  | Vest | #0f766e |
  | NoHelmet | #dc2626, dashed |
  | NoVest | #c2410c, dashed |

- **Endpoints:**
  - `GET /videos/{id}/annotated` — status;
  - `POST /videos/{id}/annotated` — start a render; 202, or 200 if already ready;
  - `GET /videos/{id}/annotated/video` — the MP4, with HTTP Range support; `?download=1` returns it as an attachment.
- **Platform note:** the H.264 encoder path was verified on Windows only. Other platforms: **Not verified**.

## 9. AI Debug View

Available for **image detection only** (`POST /predict/image?debug=true`, or the **Collect AI debug data** toggle in the dashboard). Video jobs have no debug view.

- **No second inference.** During a debug request, the raw detector output of the *same* forward pass is kept before the normal post-processing. It is then passed through Ultralytics' own NMS with the same settings except a lower display floor (0.05). Candidates at or below the production threshold are shown as "rejected".
- **No threshold change.** The production threshold and all results are identical with and without debug data.
- The association and rule steps record a trace of the values they already compute: overlaps, candidates, outcomes and rule checks.
- The dashboard shows:
  - raw and rejected detections;
  - association lines;
  - the per-worker decision trace: Raw detection → Threshold → Association → Rules → Final;
  - rule results ("Incident reported", "No incident", "Rule not applied").
- **Estimated statuses are display-only.** For an UNKNOWN status, the view may show an estimate labelled "Estimated by the debug view — not a pipeline decision" or "Inconclusive — no defensible estimate". These never change backend decisions or create incidents.

## 10. Database entities

Four tables (SQLAlchemy models in `src/db/models.py`); `python src/db/manage.py init` creates missing tables and never drops anything.

| Table | Purpose | Main fields |
|---|---|---|
| `sources` | One analysed image upload or video file, unique by content hash | `kind`, `name`, `uri`, `fingerprint`, `camera_label`, `created_at` |
| `incidents` | One incident candidate | `source_id`, `dedup_key` (unique), `incident_type`, `decision`, `confidence`, `frame_index`, `timestamp_seconds`, `person_id`, `dedup_person_id`, `person_box`, `person_confidence`, `evidence_image_path`, `detected_at`, `review_status`, `reviewed_by`, `reviewed_at`, `review_note`, `created_at` |
| `evidence` | NoHelmet/NoVest detections supporting an incident | `incident_id`, `detection_id`, `class_name`, `confidence`, `box`, `region_overlap` |
| `video_jobs` | One uploaded video and its processing state | `status`, `original_filename`, `stored_path`, `fingerprint`, `size_bytes`, `camera_label`, `sample_fps`, `video_fps`, `width`, `height`, `reported_frames`, `duration_seconds`, `expected_frames`, `processed_frames`, `decoded_frames`, `frame_errors`, `rules_status`, `incidents_detected`, `incidents_created`, `incidents_already_recorded`, `source_id`, `error_message`, `attempts`, timestamps |

Evidence images are JPEG files under the evidence directory; only their relative paths are stored. No image or video bytes are stored in the database.

**Review status values:** `unverified_model_output` (dashboard: "Needs review"), `confirmed` ("Confirmed violation") and `dismissed` ("Dismissed").

## 11. API workflow

Interactive documentation: `http://127.0.0.1:8000/docs` when the backend runs.

| Endpoint | Purpose |
|---|---|
| `GET /health` | 200 `healthy` when models are loaded and the database, if configured, answers; otherwise 503 `unhealthy`. Reports `models_loaded` and `database` (`ok`, `not_configured`, `unavailable`). |
| `POST /predict/image` | JPEG/PNG/BMP/WebP, ≤ 10 MiB, ≤ 40 megapixels. Query parameters: `persist`, `camera_label` (1–100 characters), `debug`. Returns people, PPE detections, statuses, incidents, `image`, `processing_ms`; plus `persistence` when `persist=true` and `debug` when `debug=true`. Codes: `unsupported_image_type`, `empty_image`, `invalid_image` (400), `image_too_large` (413). |
| `GET /incidents` | Newest first. Filters: `status`, `type`, `date_from`, `date_to` (UTC dates), `source_id`; `page`, `page_size` (1–100, default 20). |
| `GET /incidents/{id}` | Details, supporting detections, source and review record. |
| `GET /incidents/{id}/evidence-image` | Evidence JPEG: person box (yellow) and NoHelmet/NoVest box (red). |
| `POST /incidents/{id}/confirm`, `POST /incidents/{id}/dismiss` | Body `{"reviewer": "...", "note": "..."}`. An incident can be reviewed exactly once; a second review returns 409. |
| `POST /videos` | Multipart `file` plus optional `camera_label`; 202 with a queued job. |
| `GET /videos`, `GET /videos/{id}` | Recent jobs; one job's state, frame counts, incident counts and `source_id`. |
| `POST /videos/{id}/retry` | Re-queue a failed job (409 `job_not_retryable` otherwise). |
| Annotated video endpoints | See [section 8](#8-annotated-video). |

**Typical flows:**

- *Image:* `POST /predict/image?persist=true` → incidents stored as `unverified_model_output` → `GET /incidents/{id}` → `POST /incidents/{id}/confirm` or `/dismiss`.
- *Video:* `POST /videos` → poll `GET /videos/{id}` until `completed` → `GET /incidents?source_id=<source_id>` → review each incident. Optionally `POST /videos/{id}/annotated` → `GET /videos/{id}/annotated/video`.

Other error codes in the code include `validation_error`, `invalid_date_range`, `incident_not_found`, `already_reviewed`, `database_not_configured`, `database_unavailable`, `payload_too_large`, `upload_too_large`, `queue_full`, `job_not_found`, `job_not_retryable` and `video_jobs_unavailable`.

## 12. Retention (manual, dry run)

- Annotated videos can accumulate on disk. A **retention report** lists those older than the retention period (`SAFETY_ANNOTATED_RETENTION_DAYS`, default 7, integer ≥ 1).
- It is **manual only** and **dry run by default**. Nothing in the application calls it automatically: there is no clean-up at start-up and no scheduled clean-up.
- The command-line tool only produces a report and **deletes nothing**. Run it from `src`:

  ```powershell
  ..\.venv\Scripts\python.exe -B -m processing.annotated_retention --root <annotated dir> [--days N] [--now 2026-12-12T00:00:00Z] [--forbid <protected dir>] [--json report.json]
  ```

- Deletion code exists in `AnnotationService.cleanup(dry_run=False)`, but no part of the application calls it.
- Original uploads, evidence images, the database and `results.json` are never in scope.

## 13. Configuration and environment variables

| Variable | Default | Purpose |
|---|---|---|
| `SAFETY_DB_URL` | unset | SQLAlchemy URL, e.g. `mysql+pymysql://<user>:<password>@127.0.0.1:3306/safety_monitor?charset=utf8mb4`. If unset, image analysis works, but persistence, incidents and videos return 503 `database_not_configured`. |
| `SAFETY_EVIDENCE_DIR` | `<project>/runs/evidence` | Evidence JPEG folder. |
| `SAFETY_UPLOAD_DIR` | `<project>/runs/uploads` | Uploaded videos and their `results.json`. |
| `SAFETY_CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173,http://127.0.0.1:4173` | Allowed browser origins (comma-separated). |
| `SAFETY_ANNOTATED_VIDEO` | off | `1`/`true`/`yes`/`on` enables Annotated Video. |
| `SAFETY_ANNOTATED_DIR` | `annotated` next to the upload folder | Annotated MP4 output folder. |
| `SAFETY_ANNOTATED_RETENTION_DAYS` | 7 | Retention period for the dry-run report. |
| `SAFETY_TEST_DB_URL` | unset | Tests only. The database name must end in `_test`; its tables are dropped and recreated. |
| `VITE_API_BASE_URL` (frontend) | `http://127.0.0.1:8000` | Backend URL, fixed at build time. See `frontend/.env.example`. |
| `YOLO_AUTOINSTALL` | Ultralytics default | An Ultralytics setting, not read by the project's own code. It was set to `false` when running the backend during development, so that Ultralytics would not install packages by itself. |

There is no backend `.env` loader; set variables in the shell before starting the backend. Never commit real credentials.

## 14. Installation and local execution

Development environment: Windows 11, Python 3.14.4, Node.js 26.14.0 (Node.js 20+ is required), MariaDB 10.4.32 (XAMPP). Other platforms and versions: **Not verified**.

**Required files not included in source control:** `best.pt` and `yolov8n.pt` in the project root. The dataset is only needed for training and evaluation.

### 14.1 Python environment

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock.txt --extra-index-url https://download.pytorch.org/whl/cpu
```

`requirements.lock.txt` pins the exact versions of the development environment, including CPU builds of PyTorch (`torch==2.14.1+cpu`), which come from the PyTorch CPU package index. **Not verified:** installing from scratch on a clean machine was not tested. `requirements.txt` is an unpinned list that also contains packages used only by the data-preparation scripts.

### 14.2 Database

1. Start MySQL 8 or MariaDB 10.4+. With XAMPP: the control panel, or `C:\xampp\mysql\bin\mysqld.exe --defaults-file=C:\xampp\mysql\bin\my.ini --standalone`.
2. Create the database (and a dedicated user):
   ```sql
   CREATE DATABASE safety_monitor CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
   ```
3. Create the tables:
   ```powershell
   $env:SAFETY_DB_URL = "mysql+pymysql://<user>:<password>@127.0.0.1:3306/safety_monitor?charset=utf8mb4"
   .\.venv\Scripts\python.exe src/db/manage.py init
   .\.venv\Scripts\python.exe src/db/manage.py check
   ```

### 14.3 Backend

From the project root, with `SAFETY_DB_URL` set in the same terminal:

```powershell
.\.venv\Scripts\python.exe -m uvicorn src.api.main:app --host 127.0.0.1 --port 8000
```

Optional, before starting: `$env:SAFETY_ANNOTATED_VIDEO = "1"`.

### 14.4 Frontend

```powershell
cd frontend
npm install        # first time only
npm run dev        # http://127.0.0.1:5173
# production build: npm run build; npm run preview   -> http://127.0.0.1:4173
```

### 14.5 Tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests      # backend; temporary SQLite by default
cd frontend; npm test                                          # frontend; mocked API
```

## 15. Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| Dashboard shows "API unreachable" | Backend not running, wrong `VITE_API_BASE_URL`, or the dashboard origin is not in `SAFETY_CORS_ORIGINS`. |
| Top bar shows "Degraded" / database `unavailable` | Database server not running or `SAFETY_DB_URL` wrong. Start MariaDB/MySQL and restart the backend. |
| 503 `database_not_configured` | `SAFETY_DB_URL` was not set in the backend's terminal. |
| 503 `video_jobs_unavailable` | The `video_jobs` table is missing; run `src/db/manage.py init`. |
| 429 `queue_full` | Five videos are already queued or processing; wait. |
| Upload rejected (413 / `upload_too_large`) | Video above 200 MiB or image above 10 MiB. |
| `/health` reports `models_loaded: false`, or image analysis answers 503 "Detection models are unavailable on the server." | `best.pt` or `yolov8n.pt` is missing from the project root, or the PPE class map differs. The models are loaded on first use, so the backend itself still starts. |
| "Annotated video is not enabled on this server" | Set `SAFETY_ANNOTATED_VIDEO=1` and restart the backend. |
| `npm run dev` fails because the port is in use | The dev server uses a fixed port (`strictPort`); stop the other process on 5173. |
| Job "failed" after a restart | Interrupted jobs are marked failed; use **Retry processing**. |

## 16. Security considerations

- **No authentication or authorisation.** Anyone who can reach the API can review incidents. Run it only on `127.0.0.1` or a trusted network.
- **Reviewer names are free text** and are not verified identities.
- **Credentials** belong in environment variables only; do not commit them. A dedicated database user is recommended over `root`.
- **Uploads are validated:** type, size, pixel count, duration and resolution limits. Stored file names are sanitised.
- **Annotated output is isolated** from the upload and evidence folders, and retention never touches originals.
- **Privacy:** images and videos of workers are personal data. Evidence images are kept on disk indefinitely; there is no automatic deletion.
- Internal error details are logged on the server only, not returned to clients.

## 17. Implemented versus future functionality

| Implemented | Future (not implemented) |
|---|---|
| Image and recorded-video analysis | Live camera streams |
| Missing helmet and missing vest incidents | Restricted zones, risk levels, falls, proximity, crowding |
| Human confirm/dismiss review | Authentication, roles, audit of reviewer identity |
| Per-track episodes and M10 5-second grouping | Robust multi-object tracking across occlusions |
| AI Debug View (images) | Debug view for video frames |
| Optional Annotated Video, manual dry-run retention report | Automatic retention or clean-up |
| CPU inference | GPU deployment, alerts and notifications |
