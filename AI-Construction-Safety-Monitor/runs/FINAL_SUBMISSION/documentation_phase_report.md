# Final Submission — Documentation Phase Report

**Date:** 2026-12-05.

**Scope:** documentation only. No presentation or infographic was started.

Paths are given relative to the outer folder `depi-main/` unless they begin with the project folder name.

## 1. Files created or updated

| File | Action | Lines | SHA-256 (new) |
|---|---|---|---|
| `AI-Construction-Safety-Monitor/docs/final_submission/Project_Overview.md` | created | 171 | `82f96a03…` |
| `AI-Construction-Safety-Monitor/docs/final_submission/Technical_Documentation.md` | created | 345 | `910962ba…` |
| `AI-Construction-Safety-Monitor/docs/final_submission/Testing_and_Results.md` | created | 148 | `f6a8c1c9…` |
| `AI-Construction-Safety-Monitor/docs/final_submission/User_Manual.md` | created | 223 | `d7aabcd7…` |
| `README.md` (outer) | rewritten | 59 (was 18) | `db36f154…` |
| `AI-Construction-Safety-Monitor/README.md` (project) | rewritten | 173 (was 262) | `a94b54f3…` |
| `AI-Construction-Safety-Monitor/runs/FINAL_SUBMISSION/readme_backup_20261205_144659/` | created (backups + `SHA256SUMS.txt`) | — | — |
| this report | created | — | — |

Directory created: `AI-Construction-Safety-Monitor/docs/final_submission/` (`docs/` did not exist before).

A temporary link-checker script was written to the session scratchpad, outside the project.

## 2. README backups and original hashes

Exactly two READMEs exist outside dependency folders, so there was no ambiguity about which ones were meant.

Backup folder: `AI-Construction-Safety-Monitor/runs/FINAL_SUBMISSION/readme_backup_20261205_144659/`. Copies were made with `cp -n`, so nothing was overwritten.

| README | Backup copy | Original SHA-256 |
|---|---|---|
| `README.md` (outer) | `outer_README.md` | `e44270603c1cae267392678c2cde67a9c82743664156ccbd4c1ccdba82132633` |
| `AI-Construction-Safety-Monitor/README.md` (project) | `project_README.md` | `f4df60e4257bdd95aac640e1b1efd0f21bf1e25a14e445dc039b1df07c56ac76` |

The backup copies hash identically to the originals (recorded in `SHA256SUMS.txt`).

**Content preserved from the old READMEs:**
- the dataset Google Drive link and the Mendeley source;
- the class table;
- the canonical inference table;
- the endpoint facts;
- the database and test instructions;
- the command-line tools.

**Outdated statements removed:**
- "No annotated video is written";
- "Final System Integration — not started";
- the step-status list;
- the old outer dataset-placement note (see section 4).

## 3. Sources used to verify claims

**Code (read-only):**

*Backend:*
- `src/pipeline/ppe_pipeline.py` (settings, class map);
- `src/monitoring/association.py` (regions, thresholds);
- `src/pipeline/debug_trace.py`;
- `src/safety_rules/incident_grouping.py`;
- `src/processing/video_worker.py`;
- `src/processing/annotated_video.py`, `src/processing/annotated_retention.py` (CLI arguments);
- `src/api/main.py` (lazy model loading, `/health`, `/predict/image` codes, CORS defaults);
- `src/api/videos.py` (error codes);
- `src/api/annotated_videos.py`;
- `src/db/models.py` (tables and fields);
- `src/db/manage.py` (`init` and `check`);
- the argparse definitions of `demo_person_ppe.py`, `process_video.py`, `evaluate_ppe_rules.py` and `ingest_video.py`.

*Frontend:*
- `App.jsx`, `Overview.jsx`, `Incidents.jsx`, `IncidentDetail.jsx`, `ImageDetection.jsx`, `VideoUpload.jsx`, `VideoJob.jsx`;
- `AnnotatedVideoPanel.jsx`, `DetectionView`, `DebugView`, `binaryStatus.js`, `format.js`;
- `vite.config.js`, `package.json` scripts, `frontend/.env.example`.

**UI labels:** every quoted dashboard label in the User Manual was checked against the frontend source by an automated string search. All were found; two are split by markup ("Reviewer name *(optional)*", "Review note *(optional)*").

**Reports:**

| Area | Source |
|---|---|
| Test split | `runs/M5/baseline_eval_20261203_174822/M5_BASELINE_REPORT.md` |
| Validation split | `runs/PPE/step3_evaluation/review_20261118_01/SUMMARY.md` |
| Retraining | `runs/M6/m6_4_common_20261204_183958/M6_4_REPORT.md` |
| M9 demo | `runs/M9/m9_execution_report.md` |
| M10 and software tests | `runs/M10/m10_duplicate_grouping_report.md` |

**Other:**
- team details: `03_Requirements_Gathering.docx`;
- training settings: outer `runs/detect/runs/PPE/balanced_30_epochs/args.yaml` (epochs 30, imgsz 320, seed 42); its `weights/best.pt` SHA-256 equals the deployed `best.pt` (`949868ad…`);
- split sizes counted in `dataset/processed/PPE/` (train 1600, train_balanced 1800, valid 343, test 343).

**Metric consistency:** every figure in the docs and READMEs matches its source:
- test: 0.6202 → 0.620, 0.4290 → 0.429, NoVest AP50 0.410, recall 0.721 / 0.714;
- validation: 0.6815;
- tests: 228 + 1 skipped, 112, build OK;
- M9: 17/17, 8.9 s, 7.3 s, 17/189/0, 21,811,499 B;
- M10: 30 tests; clips 11→7, 6→5, 4→4, 9→8, 0, repeat 0 new / 7 already recorded; replay 33→24 and 4→2.

The documents never say "real-world accuracy", and they state that the metrics are dataset metrics.

**Automated validation:**
- link and anchor check over the six Markdown files: 0 problems;
- personal-path, e-mail and secret scan: none found;
- every documented environment variable is present in the code, except `YOLO_AUTOINSTALL`, which is an Ultralytics setting and is documented as such.

## 4. Missing information and placeholders

- **Placeholders, all deliberate (credentials must not be written):** `<user>`, `<password>` in database URLs; `<annotated dir>`, `<run>`, `path\to\...`, `NEW_ID` in command examples.
- **No supervisor, university or acknowledgments** are named; none were found in verified sources.
- **Literature review:** referenced by file name only; its citations are not reproduced.
- **Outer README dataset section:** the old text said to place a `dataset/` folder (with `raw/`, `processed/`) in the root. The code actually expects `AI-Construction-Safety-Monitor/dataset/processed/PPE/`, and no `raw/` folder exists locally. The new text states the location the code expects and notes that the Google Drive contents were not re-checked.

## 5. Setup instructions that could not be verified

- **Fresh install:** `pip install -r requirements.lock.txt --extra-index-url https://download.pytorch.org/whl/cpu` was not run on a clean machine. It is marked "not verified on a clean machine" in both places.
- **Python and Node versions:** only Python 3.14.4 and Node 26.14.0 on Windows 11 were used. Other versions and platforms are marked Not verified.
- **Annotated Video:** verified on Windows only (Media Foundation H.264).
- **Database creation:** the `CREATE DATABASE` / user SQL is carried over from the old README. It was not re-run in this phase.
- **Command-line runners:** the commands (`demo_person_ppe.py`, `process_video.py`, `evaluate_ppe_rules.py`, `ingest_video.py`, retention CLI) were verified by their argument definitions only. They were not executed in this phase, to avoid writing outputs.
- **Commands that were run earlier in the project** and are documented as such: backend start, `npm run dev/build/test`, and the unittest command.

## 6. Remaining documentation gaps

- **Missing items** (all listed in `submission_audit.md`):
  - no screenshots in the documents, since none were created for this phase;
  - no backend `.env.example`;
  - the dataset/model licence and the sample media provenance are still unverified;
  - hard-coded machine paths remain in some `src/detection` scripts (they were not reproduced in the docs).
- **Logging:** FR-12 is partial. The M10 grouping log lines are not shown by the default server output; this is documented.
- **Older documents:** `STEP_*.md`, `QUALITY_AUDIT_REPORT.md` and the stage deliverables were not updated, as instructed.
- **Repository:** there is no Git repository, and `.gitignore` was not changed. The proposal remains in the audit.

## 7. No application or data changes

- **Code:** no application code, API, frontend behaviour, model, threshold, rule, schema, migration or configuration was changed.
  - The M10 code hashes are unchanged: `incident_grouping.py` `2ccc241f…`, `video_worker.py` `9eb92d3c…`, `ingest_video.py` `a2e46b5a…`.
  - A modified-file search of `src`, `frontend/src`, `tests`, the runtime folders and the checkpoints found only the documentation files listed in section 1.
- **Data:** neither database was queried or modified. No uploads, evidence images, annotated videos, datasets, model weights or backups were touched. No existing incident was changed, so the baseline of 86 test incidents is untouched. Nothing was deleted, moved or renamed.
- **Test backend:** the guarded test backend started in M10 was left running, as it was. No requests were made to it in this phase.

## 8. GitHub and uploads

GitHub was not accessed, no Git repository was initialised, and nothing was uploaded or published anywhere. The only network-facing content is existing links written into the docs; no request was made to them.
