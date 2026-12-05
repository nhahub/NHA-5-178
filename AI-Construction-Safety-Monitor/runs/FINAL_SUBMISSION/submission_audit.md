# Final Submission Audit: AI Construction Safety Monitor

Date: 2026-12-05. Audience: project owner (Omar) and the team preparing the GitHub submission.

**Scope:** read-only audit. Nothing was modified, deleted, pushed or initialised, except that this file was created. The application, the databases and the existing documents were not changed.

**Evidence labels used below:**
- **[measured]**: a number taken from a saved output file, with the file named.
- **[documented]**: stated in an existing project document, not re-measured during this audit.
- **[observed]**: an engineering observation from code or test runs, not a performance metric.

---

## 0. Summary

| Required deliverable | Status | Notes |
|---|---|---|
| 1. Complete source code | **Present, needs packaging.** | The full backend, frontend and tests exist. **There is no Git repository locally**, so the remote must be confirmed first (section 14). Several items must be excluded (section 5). |
| 2. Project presentation | **Missing** | No `.pptx`, `.key` or slide PDF exists anywhere in the project. |
| 3. Project infographic | **Missing** | No infographic or architecture diagram file exists. |
| 4. Project documentation | **Partial** | Planning, literature review and requirements documents exist (stage deliverables). A technical README exists but is **outdated** for M6–M10. There is no consolidated technical documentation, test-results document or user manual. |

**Blockers before upload** (section 14):
1. GitHub repository URL and access are unknown, because there is no `.git` locally.
2. The redistribution rights for the dataset, model weights, sample images and videos are not verified.
3. The repository licence needs deciding (Ultralytics licensing).

---

## 1. Repository structure

**Project root.** The working tree is `C:\My Files\depi-main\depi-main\`. That name and the `.gitattributes` file suggest a GitHub ZIP download of the `main` branch. Historic paths inside evaluation files (`C:\Users\Hp\Documents\GitHub\NHA-5-178\…`) and the outer README title `NHA-5-178` indicate that **the team's GitHub repository is named `NHA-5-178`** (unverified).

```text
depi-main/                                  <- presumed repository root (NHA-5-178)
├── .gitattributes                          text=auto
├── README.md                               "NHA-5-178", dataset Google Drive link only
├── 01_Project_Planning_and_Management.pdf  stage deliverable (195 KB)
├── 02_Literature_Review.docx               stage deliverable (Team Skills Dynamix, No. 178, v1, 16 Oct 2026)
├── 03_Requirements_Gathering.docx          stage deliverable (FR-01…FR-15, NFRs, team roles)
├── runs/detect/runs/PPE/balanced_30_epochs/  training run that produced best.pt (args.yaml, results.csv, curves, weights/)
└── AI-Construction-Safety-Monitor/         <- application project
    ├── README.md (262 lines, outdated), QUALITY_AUDIT_REPORT.md, STEP4_FINAL_REVIEW.md,
    │   STEP5_SAFETY_RULES_FINAL_REVIEW.md, STEP_1_4_DECISION.md
    ├── .gitignore (Python caches, .venv/, dataset/, .env*, .vscode/)
    ├── requirements.txt (unpinned, 15 packages), requirements.lock.txt (pinned; equals the installed .venv)
    ├── best.pt (6.2 MB, canonical PPE model), best_416.pt (6.2 MB, unused), yolov8n.pt (6.5 MB, COCO person model)
    ├── src/        application and research code (section 7)
    ├── tests/      15 backend test modules (unittest)
    ├── frontend/   React 19 + Vite 8 dashboard (src/, tests, package.json, package-lock.json, .env.example)
    ├── test_images/ 17 sample images (16 MB), videos/ 1 sample video (24 MB)
    ├── dataset/    2.1 GB (processed/PPE, derived/ppe_m6_v1, roboflow_ppe_v5, roboflow_ppe_v9)
    ├── runs/       evaluation, milestone reports, screenshots, uploads, evidence, test environment (section 3)
    ├── .venv/ (1.2 GB), .venv-gpu/, .tools/node/ (portable Node 26.14.0)
    └── frontend/node_modules, frontend/dist
```

**Git status:**
- No `.git` directory exists in `depi-main`, its parent, or the application folder. `git rev-parse` reports "not a git repository".
- Remote configuration therefore **cannot be determined locally**. Nothing was initialised.

## 2. Source-code completeness

| Area | Files | Status |
|---|---|---|
| Backend API | `src/api/main.py` (app, `/`, `/health`, `/predict/image`), `incidents.py`, `videos.py`, `annotated_videos.py`, `errors.py`, `image_header.py` | Complete |
| AI pipeline | `src/pipeline/ppe_pipeline.py` (canonical settings), `debug_trace.py`, `src/person_detection/person_detector.py`, `src/monitoring/association.py`, `src/monitoring/video.py` | Complete |
| Safety rules and grouping | `src/safety_rules/ppe_rules.py`, `incident_grouping.py` (M10), `evaluate_ppe_rules.py` (command line) | Complete |
| Database | `src/db/models.py`, `config.py`, `persistence.py`, `repository.py`, `video_jobs.py`, `manage.py` (init/check), `ingest_video.py` | Complete |
| Video processing | `src/processing/video_worker.py` | Complete |
| Annotated Video and retention | `src/processing/annotated_video.py`, `annotated_retention.py` | Complete |
| Frontend | `frontend/src`: `App.jsx`, `api.js`, `hooks.js`, `format.js`; pages Overview, Incidents, IncidentDetail, ImageDetection, VideoUpload, VideoJob; components AnnotatedVideoPanel, DebugView, DetectionView | Complete |
| Tests | `tests/` (15 modules, `db_support.py` gives isolated SQLite) and `frontend/src/**/*.test.js(x)` | Complete |
| Training, evaluation and data preparation | `src/detection/*` (train, evaluate, predict, process_video, demos, analyses), `src/data_preparation/*` | Research scripts. **8 of them hard-code `C:\Users\Hp\Documents\GitHub\NHA-5-178`** (section 5) |
| Configuration examples | `frontend/.env.example` (API URL) | **There is no backend `.env.example`**; the backend variables are only described in the README and code |

## 3. Existing documentation, presentations, diagrams and evidence

| Item | Location | Usable for submission? |
|---|---|---|
| Planning and management | `01_Project_Planning_and_Management.pdf` | Yes (stage deliverable; not re-read in detail, because no PDF renderer is installed) |
| Literature review | `02_Literature_Review.docx` | Yes |
| Requirements and team roles | `03_Requirements_Gathering.docx` | Yes. It is the source for the team roster and FR traceability |
| Technical README | `AI-Construction-Safety-Monitor/README.md` | Partly. API, database setup, image and video workflow are accurate up to P4. **Outdated:** it says "No annotated video is written" and that final integration is "not started", and it omits Annotated Video (M6), retention (M9), grouping (M10) and the Debug View |
| Quality and step reviews | `QUALITY_AUDIT_REPORT.md`, `STEP*_*.md` | Internal reviews; good source material |
| Evaluation reports | `runs/PPE/step3_evaluation/review_20261118_01/SUMMARY.md`, `runs/M5/baseline_eval_*/M5_BASELINE_REPORT.md`, `runs/M6/m6_1_eval_*/M6_1_REPORT.md`, `runs/M6/m6_4_common_*/M6_4_REPORT.md` | Yes: the source of all model metrics (section 8) |
| Feature reports | `runs/M6/annotated_video_*`, `runs/M7/end_to_end_system_audit.md`, `runs/M8/*`, `runs/M9/*`, `runs/M10/*` | Yes: the source for system results |
| Dataset attribution | `runs/M5/roboflow_v5_audit_*/ATTRIBUTION.md`, `roboflow_v9_audit_*/ATTRIBUTION.md` | Yes (CC BY 4.0 records) |
| Dashboard screenshots | `runs/P2/screenshots/` (17), `runs/debug_view_runtime_20261204/{desktop_1440,width_900,width_390}/`, `runs/debug_view_20261204/` | Candidate presentation images. Check what they show first (section 5) |
| Training curves and confusion matrices | outer `runs/detect/runs/PPE/balanced_30_epochs/*.png`, `runs/PPE/validation_evaluation/*.png`, `runs/M5/baseline_eval_*/confusion_matrix*.png` | Candidate figures |
| **Presentation** | — | **Missing** |
| **Infographic / architecture diagram** | — | **Missing** |
| User manual, consolidated technical documentation, test-results document | — | **Missing** (content is spread across README and reports) |

## 4. Missing deliverables

1. **Presentation** (slides plus a PDF export).
2. **Infographic** (one page, PNG and PDF).
3. **Documentation:**
   - project overview;
   - technical documentation, including an architecture diagram;
   - testing and results;
   - user manual.
4. **Updated README** at the repository root, with an overview, quick start, links to the four deliverables, and licence and attribution notes.
5. **Backend `.env.example`** (variable names only, no secrets).
6. **Recommended `.gitignore`** update, to be applied only with approval (section 5).
7. **LICENSE** file and a dataset/model attribution file, once the licence decision is made.

## 5. Security and repository hygiene: must NOT be published

The scan covered `src`, `tests`, `frontend/src` and the root `*.md` files for credential patterns, `.env` files and personal paths:
- **No secrets, API keys, JWT secrets or passwords were found.** The only credential-like string is the placeholder `user:pass` in a docstring in `src/db/config.py`.
- The only env file is `frontend/.env.example`, which contains a URL only.
- There are no `.sql`, `.db` or `.sqlite` dumps in the project.
- The local MariaDB uses `root` with no password. That must not be documented as a recommended setup; the README already recommends a dedicated user.

| Exclude | Path(s) | Reason |
|---|---|---|
| Virtual environments | `.venv/` (1.2 GB), `.venv-gpu/` | machine-specific |
| Portable Node | `.tools/` | binaries; install instructions instead |
| Frontend build and modules | `frontend/node_modules/`, `frontend/dist/` | already in `frontend/.gitignore` |
| Python caches | `**/__pycache__/`, `*.pyc` | already ignored |
| Datasets | `dataset/` (2.1 GB) | already ignored. Licence unverified (section 14) |
| User uploads | `runs/uploads/` (191 MB, 12 files), `runs/test_env/uploads/` | uploaded videos |
| Evidence images | `runs/evidence/`, `runs/test_env/evidence/` | images of identifiable workers |
| Annotated outputs | `runs/test_env/annotated/` | generated videos of workers |
| Test environment | `runs/test_env/` (344 MB) | all of the above |
| Backups | `runs/M9/backup_*`, `runs/M10/backup_*` | duplicate source copies |
| Browser profiles | `runs/debug_view_*/.chrome-profile-*/` | browser state |
| Large audit output | `runs/M5/` (1.1 GB, 32,753 files; includes extracted Roboflow images), most of `runs/M6/` (196 MB), `runs/PPE/` (105 MB) | size; contains dataset images. Keep only the reports (`*.md`) and small JSON or CSV metrics |
| Unused weights | `best_416.pt` | not canonical, no training record |
| Model weights | `best.pt`, `yolov8n.pt` | only if redistribution is permitted (section 14). Otherwise publish a download or "how to obtain" note |
| Sample media | `test_images/`, `videos/` | provenance and licence unknown (the video file name follows a stock-site pattern) |
| Machine-specific paths | 8 scripts in `src/detection/` with `C:\Users\Hp\...`; evaluation JSON with `C:\Users\Hp\...`; 5 files in `runs/` with `C:\Users\seiff\...`; 283 files in `runs/` with `C:\My Files\...` | personal usernames and paths. Not secrets. Leave the code unchanged (freeze) and **do not publish the raw `runs/` logs** |
| Database contents | the live `safety_monitor` and `safety_monitor_test` databases | never export. They contain reviewer names (for example "seif") and incident records |

**Proposed `.gitignore`.** This is a recommendation only. It is not applied, and the existing `AI-Construction-Safety-Monitor/.gitignore` is unchanged.

```gitignore
# Python
__pycache__/
*.py[cod]
.venv/
.venv-*/
venv/
# Node / frontend
node_modules/
frontend/dist/
.tools/
# Secrets and local config
.env
.env.*
!.env.example
# Data, models, media (publish only if licence permits)
dataset/
*.pt
!best.pt            # remove this line if redistribution is not permitted
test_images/
videos/
# Runtime data (never publish)
runs/uploads/
runs/evidence/
runs/test_env/
runs/**/backup_*/
runs/**/.chrome-profile*/
runs/M5/
# IDE / OS
.vscode/
.DS_Store
Thumbs.db
```

Note: `!best.pt` after `*.pt` only works if the decision is to publish `best.pt`. Otherwise drop that line and document how to obtain the weights.

## 6. Dependencies and run instructions (verified from files)

| Item | Fact | Source |
|---|---|---|
| Python | Development venv **3.14.4**. Older evaluations record 3.10.0 on another machine | `.venv/pyvenv.cfg`; Step 3 SUMMARY |
| Backend packages | `requirements.lock.txt` (51 pinned packages) is **identical to the installed `.venv`** apart from `pip`. Key versions: fastapi 0.165.0, uvicorn 0.55.0, SQLAlchemy 2.1.9, PyMySQL 1.2.4, ultralytics 8.4.202, torch 2.14.1+cpu, opencv-python 5.0.0.93, numpy 2.5.4 | `pip freeze` comparison (read-only) |
| Gap | `torch==2.14.1+cpu` needs the PyTorch CPU index (`--extra-index-url https://download.pytorch.org/whl/cpu`), and the README does not say so. `requirements.txt` lists pandas, scikit-learn, ImageHash, tqdm and PyYAML, which are **not installed** in `.venv`. They are used only by `src/data_preparation/*` scripts, not by the API | freeze comparison; `grep` of imports |
| Node | 20+ required. Development used portable 26.14.0 | README; `.tools/node` |
| Frontend packages | react / react-dom ^19.3.1; vite ^8.4.1, vitest ^5.1.2, @vitejs/plugin-react ^6.3.1, jsdom, Testing Library; `package-lock.json` present | `frontend/package.json` |
| Database | MySQL 8 or MariaDB 10.4+ (developed on XAMPP MariaDB 10.4.32). Tables: `sources`, `incidents`, `evidence`, `video_jobs`, created by `python src/db/manage.py init` | README; `models.py` |
| Models | `best.pt` (SHA-256 `949868ad…`) and `yolov8n.pt` (`f59b3d83…`) in the application root. `YOLO_AUTOINSTALL=false` was used during the project | `ppe_pipeline.py`; reports |
| Backend environment | `SAFETY_DB_URL` (optional; incident endpoints need it), `SAFETY_EVIDENCE_DIR`, `SAFETY_UPLOAD_DIR`, `SAFETY_CORS_ORIGINS`, `SAFETY_ANNOTATED_VIDEO` (=1 enables Annotated Video, off by default), `SAFETY_ANNOTATED_DIR`, `SAFETY_ANNOTATED_RETENTION_DAYS` (default 7; manual dry run only) | `grep` of `src` |
| Frontend environment | `VITE_API_BASE_URL` (default `http://127.0.0.1:8000`) | `frontend/.env.example` |
| Start the backend | `.venv\Scripts\python.exe -m uvicorn src.api.main:app --host 127.0.0.1 --port 8000`; docs at `/docs` | README |
| Start the frontend | `cd frontend; npm install; npm run dev` (http://127.0.0.1:5173); `npm run build`; `npm run preview` | README; `package.json` |
| Tests | Backend: `python -m unittest discover -s tests` (temporary SQLite by default; `SAFETY_TEST_DB_URL` must end in `_test`). Frontend: `npm test` | README; `db_support.py` |
| External services | MariaDB/MySQL (for persistence); no cloud services; CPU inference | code |

**Missing installation instructions:**
- the PyTorch CPU index;
- the backend `.env.example`;
- the Annotated Video and retention variables;
- where to get the model weights if they are not committed;
- the dataset download (the outer README has a Google Drive link) and its licence;
- the Python version recommendation;
- the startup-guard test setup (`runs/M9/startup_guard.py`) as an optional safety check.

## 7. Verified project architecture

```text
Browser (React dashboard, :5173)
   │  REST/JSON + multipart uploads
   ▼
FastAPI backend (src/api, :8000) ──────────────────────────────┐
   │ POST /predict/image ── ImagePipeline ─┐                    │
   │ POST /videos ── VideoWorker thread ───┤                    │
   │                                       ▼                    │
   │        PPEPipeline (src/pipeline/ppe_pipeline.py)          │
   │          1. person detection   yolov8n.pt, 640, conf 0.25  │
   │          2. PPE detection      best.pt (Helmet/NoHelmet/   │
   │                                NoVest/Vest), 320, conf 0.25│
   │          3. association        head/torso regions; min conf│
   │                                0.5, overlap 0.6, margin 0.15│
   │          → per worker: helmet/vest PRESENT|MISSING|UNKNOWN │
   │        PPERules (safety_rules/ppe_rules.py)                │
   │          MISSING + negative evidence ≥ 0.5 → candidate;    │
   │          video: per-track episodes (IoU ≥ 0.5)             │
   │        group_incidents (M10): one incident per track+type  │
   │          per fixed 5 s window from the first occurrence    │
   │        persist_incidents: dedup key, evidence JPEG,        │
   │          status unverified_model_output                    │
   ▼                                                            │
MariaDB/MySQL: sources, incidents, evidence, video_jobs   ◄─────┘
Files: runs/evidence/ (JPEG), runs/uploads/<job>/ (video + results.json),
       <annotated dir>/<job>/annotated.mp4 + status.json (Annotated Video, optional)
Human review: POST /incidents/{id}/confirm|dismiss (once; 409 afterwards)
```

| Flow | Verified path |
|---|---|
| **Image** | `POST /predict/image` (JPEG/PNG/BMP/WebP ≤ 10 MiB, ≤ 40 MP) → `analyze_image` → pipeline + `PPERules.process` on one frame → optional `?persist=true` → incidents. An optional AI Debug View trace (`debug_trace.py`) does not change the results |
| **Video** | `POST /videos` (mp4/mov/avi/mkv ≤ 200 MiB, ≤ 5 min, ≤ 4096 px; ≤ 5 active jobs) → stored under the upload directory → background worker: decode, 2 fps sampling (`sample_indices`), pipeline per sampled frame, `results.json` → `evaluate_report` (episodes, resets on errors and gaps) → `group_incidents` → `persist_incidents` → job `completed` / `failed` |
| **Incidents** | `GET /incidents` (filters: status, type, date range, source; pagination), detail, evidence image, confirm/dismiss with reviewer and note |
| **Annotated Video** | `GET/POST /videos/{id}/annotated`, `GET …/annotated/video` (Range support). Draws existing `results.json` detections onto a 1280-px H.264 copy (analysed / held / not analysed frames). Off unless `SAFETY_ANNOTATED_VIDEO=1`. Never changes jobs or incidents |
| **Retention** | `AnnotationService.cleanup(dry_run=True)` + `python -m processing.annotated_retention` (dry-run command line). 7 days by default. **Manual only. Nothing calls it automatically.** Deletion mode exists, but nothing calls it |
| **Database integration** | SQLAlchemy 2; `SAFETY_DB_URL`; unique `dedup_key` (source fingerprint + frame + type + box) prevents duplicates, including under concurrency. Sources are unique by SHA-256 |

**Requirements traceability** (from `03_Requirements_Gathering.docx`; status from code):

| Requirement | Status |
|---|---|
| FR-01 video file input | Implemented (file upload). **Camera stream: not implemented** |
| FR-02 frame pipeline | Implemented |
| FR-03 boxes, classes, confidences | Implemented |
| FR-04 missing helmet / vest | Implemented (conditional on association) |
| FR-05 restricted zone | **Not implemented** |
| FR-06 risk level | **Not implemented** |
| FR-07 incident record | Implemented **without** a risk level |
| FR-08 APIs | Implemented |
| FR-09 / FR-10 dashboard, history, filters | Implemented |
| FR-11 error handling | Implemented (coded errors) |
| FR-12 logging | **Partial**: the server shows no app INFO logs (M10) |
| FR-13 to FR-15 (fall, proximity, crowding) | **Not implemented** (optional) |

## 8. Verified test results and metrics

### 8.1 Model metrics: [measured], against existing labels

The labels are known to be partly incomplete, so these figures are not real-world performance.

**Validation split, `best.pt` @ 320** (`runs/PPE/step3_evaluation/review_20261118_01/SUMMARY.md`, `evaluation.json`):
- 343 images, 829 instances: P 0.6243, R 0.6949, **mAP50 0.6815, mAP50-95 0.4674**. At 640: mAP50 0.6158.
- Per class mAP50: Helmet 0.622, NoHelmet 0.738, NoVest 0.525, Vest 0.841.
- Fixed threshold 0.25, IoU 0.5: TP 649, FP 581, FN 180. Small-object recall 0.6486.

**Test split, M5 independent evaluation** (`runs/M5/baseline_eval_20261203_174822/M5_BASELINE_REPORT.md`):
- **test-clean** (334 images, 858 instances; 9 shared-video frames excluded): **mAP50 0.6202, mAP50-95 0.4290**.
- test-full (343 / 884): 0.6268 / 0.4337.
- Per class AP50 (test-clean): Helmet 0.649, NoHelmet 0.590, **NoVest 0.410**, Vest 0.832.
- At production confidence 0.25: NoHelmet P 0.561 / R 0.721; NoVest P 0.345 / R 0.714.
- At 0.50, the effective threshold for incidents: NoHelmet R 0.552, NoVest R 0.365. This is a detector-level ceiling, not incident recall.

**Retraining experiment, M6.4** (`runs/M6/m6_4_common_*/M6_4_REPORT.md`):
- Option C reached mAP50 0.629 against a 0.614 baseline on `test_clean_v2`. The 95% CI includes zero.
- **Not deployed.** Production still uses `best.pt`.

**Not measured:** worker-level association accuracy, incident-level precision or recall, real-site performance.

### 8.2 Software tests: [measured], latest run 2026-12-05 (M10 report)

| Suite | Result |
|---|---|
| Backend | 228 tests, OK, 1 skipped (a Windows file-symlink privilege; covered by a junction test) |
| Frontend | 11 files, 112 tests passed |
| Production build | OK |

### 8.3 Integration results: [measured], on the isolated `safety_monitor_test` database

**M9 end-to-end demo** (`runs/M9/m9_execution_report.md`), 4K sample video (8.24 s):
- Processing: 17/17 frames, 0 errors, 8.9 s.
- Annotated Video ready in 7.3 s (1280×720, 25 fps, 206/206 frames).
- Playback and seeking verified. Download SHA-256 equals the server file. The original video is unchanged.

**M10 grouping** (`runs/M10/m10_duplicate_grouping_report.md`). All five scenario clips passed:

| Clip | Candidates → incidents | What it showed |
|---|---|---|
| 1. Repeated violation | 11 → 7 | a group at exactly +5.00 s was grouped |
| 2. Two workers, same rule | — | 3 workers in the same frame gave 3 incidents |
| 3. One worker, two rules | — | helmet and vest gave 2 incidents |
| 4. More than 5 s apart | — | +6.48 s gave a new incident |
| 5. No violation | 0 | — |
| Clip 1 re-uploaded | 0 new, 7 already recorded | no duplicates |

Replay of the 31-second video: 33 → 24 candidates.

**Throughput** [documented, README]: about 0.4 s per sampled 4K frame on CPU (M2). Not re-measured in this audit.

### 8.4 Limitations (for the documentation)

- Label quality is partial (missing labels depress precision; human verification is incomplete).
- NoVest is the weakest class.
- Tracker-ID resets still produce duplicate incidents.
- There is no authentication.
- No camera streams, risk levels or zones.
- App INFO logs are not shown by the server.
- Dataset licences are not fully verified.
- CPU-only.
- All incidents are unverified model output that needs human review.

## 9. Presentation outline (about 15–17 slides)

1. **Title:** AI Construction Safety Monitor. Team Skills Dynamix, Team No. 178, Group ALX5_AIS2_S1, DEPI AI & Data Science. Roster and roles from `03_Requirements_Gathering.docx`:
   - Omar Mohamed Elsayed Khalil: team leader
   - Naira Wahed Ahmed Ali: CV/AI
   - Noureen Hamdy Mahmoued: frontend
   - Seifelden Mohamed Awad Farfour: backend
   - Begad Ahmed Gad Ahmed: testing and integration
2. **Problem:** missing PPE on sites; manual supervision does not scale (literature review sources).
3. **Proposed solution:** decision-support prototype; AI flags, humans decide.
4. **Objectives and scope:** FR-01–FR-12 and what is out of scope (section 7 traceability).
5. **System architecture:** the section 7 diagram.
6. **Technologies:** Python, YOLOv8n/Ultralytics, OpenCV, PyTorch, FastAPI, SQLAlchemy, MariaDB, React, Vite.
7. **Dataset:** Mendeley PPE (2,286 images, 4 classes), splits 1,600/343/343, balanced training set; label-quality caveats.
8. **AI pipeline:** person detection, PPE detection, association, rules (with a Debug View screenshot).
9. **Incident logic:** MISSING requires explicit negative evidence; episodes; 5-second grouping; deduplication.
10. **Features:** image detection, video upload and jobs, incident review, Annotated Video, Debug View.
11. **Demo workflow:** upload, then processing, then incidents, then review, then Annotated Video (screenshots or a live demo).
12. **Results: model** (section 8.1, test-clean as the headline, with honest per-class figures).
13. **Results: system** (tests 228/112, M9 demo, M10 grouping).
14. **Limitations.**
15. **Future work:**
    - better labels and the option-C retraining;
    - a multi-object tracker;
    - camera streams, zones and risk levels;
    - authentication;
    - logging.
16. **Conclusion.**
17. Q&A, plus appendix slides: API table and database schema.

## 10. Infographic outline (one page; must work without a presenter)

1. **Header:** title, one-line value ("AI flags missing helmets and vests; a human confirms"), team and number.
2. **The problem:** one sentence and an icon; what is detected (Helmet, NoHelmet, Vest, NoVest).
3. **Input:** image or video upload (limits in small print).
4. **How it works,** as a 4-step flow: detect workers → detect PPE → link PPE to each worker → apply safety rules.
5. **From detection to incident:** explicit negative evidence ≥ 0.5; repeats on the same tracked worker within 5 s become one incident; stored as "Needs review".
6. **Human review:** Confirm or Dismiss; evidence image.
7. **Annotated Video:** a playable copy with boxes; analysed or held frames labelled.
8. **Key results** (labelled "measured on the project's test split"): mAP50 0.62 (test-clean); NoHelmet recall 0.72 and NoVest 0.71 at 0.25; 228 + 112 automated tests passing; grouping 33 → 24 candidates on the sample video.
9. **Limitations** box: prototype, labels partly incomplete, NoVest weakest, track resets, no authentication, CPU-only.
10. **Tech stack** strip and a QR code or link to the GitHub repository.

## 11. Documentation outline (sources in brackets)

**A. Project Overview** [`03_Requirements_Gathering.docx`, `02_Literature_Review.docx`, README]:
- problem statement;
- proposed solution (decision support);
- objectives (FR mapping);
- scope (in, out, conditional);
- target users (site safety supervisor);
- main features.

**B. Technical Documentation** [code, README, M6/M9/M10 reports]:
- architecture diagram;
- components;
- frontend (pages, components, API client, hash routing, polling);
- backend (FastAPI routers, error model, threads, CORS);
- AI pipeline and canonical settings table:
  - person detection;
  - PPE detection (classes);
  - association (regions, thresholds, UNKNOWN reasons);
  - safety rules (episodes, resets);
  - incident creation and 5 s grouping (policy, inclusive boundary, limitations);
- database design (4 tables, ER diagram, dedup key, review lifecycle);
- API reference (all endpoints);
- video processing (limits, sampling, job states, retry);
- Annotated Video (rendering, held frames, H.264, Range playback);
- retention policy (manual, dry run, safeguards);
- configuration variables.

**C. Testing and Results** [section 8]:
- methodology (unit, isolated DB, integration on `_test`, browser verification);
- dataset information and licence caveats;
- model metrics (validation and test-clean, per class, thresholds);
- the M6.4 experiment (not deployed);
- integration (M9, M10 tables);
- limitations and known issues.

**D. User Manual** [README sections + M9 demo]:
- installation (Python, the PyTorch CPU index, Node, MariaDB, weights);
- configuration;
- start the backend;
- start the frontend;
- image workflow;
- video workflow;
- viewing incidents;
- reviewing (confirm or dismiss, once);
- generating Annotated Video (`SAFETY_ANNOTATED_VIDEO=1`);
- troubleshooting (503 `database_not_configured`, `queue_full`, CORS, `video_jobs_unavailable`, Annotated Video disabled).

## 12. Proposed final GitHub directory structure

```text
NHA-5-178/  (repository root)
├── README.md                     overview, quick start, links to the four deliverables, licence and attribution
├── LICENSE                       after decision (section 14)
├── docs/
│   ├── 01_Project_Overview.md
│   ├── 02_Technical_Documentation.md   (+ docs/images/architecture.png, er_diagram.png)
│   ├── 03_Testing_and_Results.md
│   ├── 04_User_Manual.md
│   ├── stage_deliverables/       01_Project_Planning_and_Management.pdf, 02_Literature_Review.docx, 03_Requirements_Gathering.docx (moved copies)
│   └── images/                   selected screenshots and evaluation figures (licence-checked)
├── presentation/
│   ├── AI_Construction_Safety_Monitor.pptx
│   └── AI_Construction_Safety_Monitor.pdf
├── infographic/
│   ├── infographic.png
│   └── infographic.pdf
└── AI-Construction-Safety-Monitor/     source code (as today, minus the exclusions in section 5)
    ├── src/  tests/  frontend/ (without node_modules, dist)
    ├── requirements.txt  requirements.lock.txt  .env.example (new)  .gitignore (updated after approval)
    ├── best.pt, yolov8n.pt          only if licensing permits; else MODELS.md with how to obtain them
    └── reports/                     the milestone reports (*.md) and small metric files copied from runs/
```

## 13. Exact files that need to be created

| # | File | Content |
|---|---|---|
| 1 | `README.md` (repository root; **replaces** the 15-line outer README, needs approval) | Overview, quick start, deliverable links, attribution |
| 2 | `docs/01_Project_Overview.md` | Section 11A |
| 3 | `docs/02_Technical_Documentation.md` | Section 11B |
| 4 | `docs/03_Testing_and_Results.md` | Section 11C |
| 5 | `docs/04_User_Manual.md` | Section 11D |
| 6 | `docs/images/architecture.png` (+ source `.svg`/`.drawio`) | Architecture diagram |
| 7 | `docs/images/er_diagram.png` | Database ER diagram |
| 8 | `presentation/AI_Construction_Safety_Monitor.pptx` + `.pdf` | Section 9 |
| 9 | `infographic/infographic.png` + `.pdf` | Section 10 |
| 10 | `AI-Construction-Safety-Monitor/.env.example` | Backend variable names only |
| 11 | `.gitignore` update (recommendation in section 5) | Only after approval; the existing file is kept until then |
| 12 | `LICENSE` + `ATTRIBUTION.md` (datasets, Ultralytics, sample media) | After the licence decision |
| 13 | Optionally `AI-Construction-Safety-Monitor/README.md` update | Only a short "see docs/" notice and M6–M10 features; needs approval because it overwrites existing documentation |

## 14. Unresolved blockers (need the owner's decision)

1. **GitHub repository.** There is no local `.git`, so the remote and branch are unknown.
   - Presumed repository: `NHA-5-178`, branch `main`.
   - Needed: the repository URL and confirmation of access, plus how to upload. Recommended: clone the remote into a separate folder and copy the cleaned tree into it, rather than `git init` here. That avoids accidentally committing the 2 GB+ of excluded data.
   - Nothing will be initialised or pushed without approval.
2. **Model weights.** `best.pt` was trained on the Mendeley PPE dataset, whose **licence is recorded as unverified** (`QUALITY_AUDIT_REPORT.md`). `yolov8n.pt` and the `ultralytics` package are distributed by Ultralytics, generally under AGPL-3.0; **to be verified**. Decide whether to commit the weights or document how to obtain them.
3. **Repository licence.** The code depends on `ultralytics` (AGPL-3.0 to be verified), which affects which licence the repository can use. Decide: AGPL-3.0-compatible, or "all rights reserved, academic submission".
4. **Datasets.**
   - Mendeley (`zkzghjvpn2/6`): licence unverified.
   - Roboflow v5/v9: CC BY 4.0, but upstream image rights are unverified.
   - Recommendation: do not publish dataset files; cite the sources with attribution.
5. **Sample media and screenshots.** `test_images/`, `videos/` and the evidence images in screenshots show workers. Their provenance and licence are unknown, and the video file name suggests a stock-video site. Verify before including them in the repository, slides or infographic. Screenshots of the review UI show reviewer names; choose ones without personal names, or blur them.
6. **Outdated README.** It conflicts with the M6–M10 state. Replacing or updating it overwrites existing documentation and needs approval.
7. **Hard-coded personal paths** in 8 research scripts (`src/detection/*`). Under the freeze they stay unchanged. Either accept them (documenting them as "research scripts, paths must be adapted") or approve a separate clean-up.
8. **Planning PDF** content was not re-read (no PDF renderer installed). Its consistency with the final scope is unverified.
