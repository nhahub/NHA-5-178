# AI Construction Safety Monitor

A **prototype decision-support system** that detects workers, safety helmets and high-visibility vests in construction-site images and recorded videos. It turns likely "missing helmet" and "missing vest" findings into incidents for a safety supervisor to confirm or dismiss.

> This is a student prototype (DEPI AI & Data Science track, Team Skills Dynamix, No. 178). It is **not certified, not production-ready, and not a replacement for human safety supervision**. Every incident is an unverified model output until a person reviews it.

## Final submission documents

| Document | Contents |
|---|---|
| [Project Overview](docs/final_submission/Project_Overview.md) | Team, problem, objectives, scope, features, architecture, limitations |
| [Technical Documentation](docs/final_submission/Technical_Documentation.md) | Architecture, AI pipeline, rules, video, M10 grouping, Annotated Video, AI Debug View, database, API, configuration, installation |
| [Testing and Results](docs/final_submission/Testing_and_Results.md) | Model metrics, software tests, M9 demo, M10 results |
| [User Manual](docs/final_submission/User_Manual.md) | Step-by-step guide for safety supervisors |

## What the system does

- **Image detection:** upload photos; see each worker's helmet and vest status (Present / Missing / Unknown) and save incidents for review.
- **Video processing:** upload a recorded video (MP4/MOV/AVI/MKV, ≤ 200 MiB, ≤ 5 min). A background job samples 2 frames per second and stores the incidents with evidence images.
- **Incident review:** overview statistics, a filterable incident list, evidence images, and a one-time **Confirm violation** / **Dismiss** review.
- **Duplicate protection:** re-processing the same image or video never creates duplicate incidents.
- **M10 duplicate grouping:** within one video, repeated incidents of the same tracked worker and the same violation within 5 seconds (fixed window from the first occurrence) are stored once, as the first occurrence. Existing records are not regrouped. When a worker's track breaks, the same person can still produce a new incident.
- **AI Debug View (images):** optional view of raw and rejected detections, PPE-to-worker association and rule checks. It uses the same inference pass and does not change any result.
- **Annotated Video (optional, off by default):** renders a playable MP4 of a processed video with its existing detections drawn on it (ANALYSED / HELD / NOT ANALYSED frames). It runs no model and changes no data. Enable it with `SAFETY_ANNOTATED_VIDEO=1`.
- **Retention:** a **manual, dry-run** report lists old annotated videos (`SAFETY_ANNOTATED_RETENTION_DAYS`, default 7). It deletes nothing. There is **no automatic clean-up**.

**Not implemented:** live camera streams, alerts, restricted zones, risk levels, fall, proximity and crowding rules, and authentication.

## PPE classes

| ID | Class |
|---|---|
| 0 | Helmet |
| 1 | NoHelmet |
| 2 | NoVest |
| 3 | Vest |

**Dataset:** Personal Protective Equipment (PPE), Mendeley Data, <https://data.mendeley.com/datasets/zkzghjvpn2/6>. It has 2,286 images in YOLO format. Dataset images are kept locally and are not part of this repository.

## Technology stack

Python, Ultralytics YOLOv8n, PyTorch (CPU), OpenCV, FastAPI, SQLAlchemy, MySQL/MariaDB, React 19, Vite.

## Project structure

| Path | Contents |
|---|---|
| `src/pipeline/` | Shared inference pipeline: class map, model files and all settings; AI Debug View trace |
| `src/person_detection/`, `src/monitoring/`, `src/safety_rules/` | Person detection, PPE association, video sampling, incident rules, M10 grouping |
| `src/api/` | FastAPI application |
| `src/db/` | Database models, persistence, review lifecycle, table setup, video ingest |
| `src/processing/` | Video job worker, Annotated Video renderer, retention report |
| `src/detection/`, `src/data_preparation/` | Training, evaluation and analysis scripts; image and video command-line runners |
| `frontend/` | React + Vite dashboard |
| `tests/` | Backend tests |
| `docs/final_submission/` | Final submission documents |
| `best.pt`, `yolov8n.pt` | PPE checkpoint and COCO person checkpoint (project root) |

## Inference configuration

All settings are defined in [`src/pipeline/ppe_pipeline.py`](src/pipeline/ppe_pipeline.py) and are shared by the API, the video worker and the command-line runners.

| Setting | Value |
|---|---|
| PPE checkpoint | `best.pt`, SHA-256 `949868ad6938a30ac1b380c25e0ceb6eebb17ece9fbf0a00953b453143503f23` |
| PPE detector | image size 320, confidence 0.25, NMS IoU 0.7 |
| Person detector | `yolov8n.pt`, image size 640, confidence 0.25 |
| Association | min confidence 0.5, min region overlap 0.6, ambiguity margin 0.15 |
| Incident rules | match IoU 0.5, min confidence 0.5 |
| Device | CPU |

The 0.25 threshold is the evaluated operating point, not a validated safety threshold. `best_416.pt` is retained but unused.

## Key results

See [Testing and Results](docs/final_submission/Testing_and_Results.md) for details and sources.

| Result | Value |
|---|---|
| Test split, excluding 9 frames shared with another split: mAP50 / mAP50-95 | 0.620 / 0.429 |
| Test split NoVest AP50 (weakest class) | 0.410 |
| Detector recall at threshold 0.25: NoHelmet / NoVest | 0.721 / 0.714 |
| Validation split mAP50 (a different image set; not interchangeable with the test split) | 0.6815 |
| Backend tests | 228 passed, 1 skipped |
| Frontend tests | 112 passed; production build passed |

These are dataset metrics, not measurements of performance on a real site.

## Setup and running (Windows PowerShell, from this folder)

Requirements:

- Python with the packages in `requirements.lock.txt` (developed with Python 3.14.4);
- Node.js 20+;
- MySQL 8 or MariaDB 10.4+ (developed with XAMPP MariaDB 10.4.32);
- `best.pt` and `yolov8n.pt` in this folder.

See the [Technical Documentation](docs/final_submission/Technical_Documentation.md#14-installation-and-local-execution) for full steps and what was not verified.

```powershell
# 0. Python environment (first time; not verified on a clean machine)
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock.txt --extra-index-url https://download.pytorch.org/whl/cpu

# 1. Database: start MariaDB (XAMPP control panel, or:)
C:\xampp\mysql\bin\mysqld.exe --defaults-file=C:\xampp\mysql\bin\my.ini --standalone
#    create the database once (SQL): CREATE DATABASE safety_monitor CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

# 2. Backend (new terminal)
$env:SAFETY_DB_URL = "mysql+pymysql://<user>:<password>@127.0.0.1:3306/safety_monitor?charset=utf8mb4"
.\.venv\Scripts\python.exe src/db/manage.py init      # creates missing tables; never drops anything
# optional: $env:SAFETY_ANNOTATED_VIDEO = "1"
.\.venv\Scripts\python.exe -m uvicorn src.api.main:app --host 127.0.0.1 --port 8000
#    API docs: http://127.0.0.1:8000/docs

# 3. Dashboard (new terminal)
cd frontend
npm install          # first time only
npm run dev          # http://127.0.0.1:5173
# or: npm run build; npm run preview   -> http://127.0.0.1:4173
```

### Tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests   # backend; temporary SQLite, never touches safety_monitor
cd frontend; npm test                                        # frontend; mocked API
```

To run the database tests against a server, set `SAFETY_TEST_DB_URL` to a database whose name ends in `_test`. Its tables are dropped and recreated.

### Environment variables

| Variable | Purpose (default) |
|---|---|
| `SAFETY_DB_URL` | Database URL (unset: image analysis works; persistence, incidents and videos return 503) |
| `SAFETY_EVIDENCE_DIR` | Evidence images (`runs/evidence`) |
| `SAFETY_UPLOAD_DIR` | Uploaded videos (`runs/uploads`) |
| `SAFETY_CORS_ORIGINS` | Allowed dashboard origins (ports 5173 and 4173 on `localhost` and `127.0.0.1`) |
| `SAFETY_ANNOTATED_VIDEO` | Enable Annotated Video (off) |
| `SAFETY_ANNOTATED_DIR` | Annotated output (`annotated` next to the upload folder) |
| `SAFETY_ANNOTATED_RETENTION_DAYS` | Retention period for the dry-run report (7) |
| `SAFETY_TEST_DB_URL` | Test database (tests only) |
| `VITE_API_BASE_URL` | Backend URL for the dashboard (`http://127.0.0.1:8000`; see `frontend/.env.example`) |

Never commit real credentials.

## Command-line tools

```powershell
# Image demo (writes to a new output folder)
.\.venv\Scripts\python.exe src/detection/demo_person_ppe.py test_images/construction.jpg --output runs/PPE/step4_person_association/demo_NEW_ID
# Local video runner (writes annotated.mp4 and results.json to a new folder)
.\.venv\Scripts\python.exe src/detection/process_video.py path\to\sample.mp4 --fps 2 --output runs/PPE/step5_video/sample_NEW_ID
# Apply the PPE rules to an existing results.json
.\.venv\Scripts\python.exe src/safety_rules/evaluate_ppe_rules.py runs/PPE/step5_video/<run>/results.json --output runs/PPE/step5_video/rules_NEW_ID
# Store a processed video's incidents (applies M10 grouping)
.\.venv\Scripts\python.exe src/db/ingest_video.py runs/PPE/step5_video/<run>/results.json --video path\to\source.mp4 --camera-label "Gate 1"
# Annotated Video retention report (dry run only; deletes nothing). Run from src/
cd src; ..\.venv\Scripts\python.exe -B -m processing.annotated_retention --root <annotated dir>
```

## Limitations

- **Accuracy is limited.** Test mAP50 is 0.620; NoVest is weak (AP50 0.410). Expect missed and false incidents.
- **Association is approximate.** Head and torso regions are geometric estimates, not pose estimation.
- **Video tracking is simple.** A track lasts only while a worker is matched between neighbouring samples. Track breaks can produce duplicate incidents despite M10 grouping.
- **Unknown never creates an incident**, so uncertain cases can hide real violations.
- **CPU only.** About 0.4 s per sampled 4K frame in an earlier demo.
- **No authentication.** Reviewer names are free text; run locally only.
- **No live streams, alerts or zone/risk rules.**
- **Annotated Video was verified on Windows only** (Media Foundation H.264 encoder).
- **Label quality** of the dataset is only partly verified.
