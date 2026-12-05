# Final Submission — Infographic Phase Report

**Date:** 2026-12-05.

**Scope:** one infographic, plus this report. GitHub preparation was not started.

Paths are relative to `AI-Construction-Safety-Monitor/` unless stated otherwise.

## 1. Files created

| File | Purpose | Size | SHA-256 |
|---|---|---|---|
| `infographic/AI_Construction_Safety_Monitor_Infographic.pdf` | primary deliverable (1 page, 16:9) | 338,160 B | `9ca6cf35306176a6…` |
| `infographic/AI_Construction_Safety_Monitor_Infographic.pptx` | editable source (1 slide) | 239,664 B | `3d511bff16685567…` |
| `infographic/AI_Construction_Safety_Monitor_Infographic.png` | 2560 × 1440 image, the size the DEPI template prefers | 277,267 B | `413a6bb103b85139…` |
| `runs/FINAL_SUBMISSION/infographic_phase_report.md` | this report | — | — |

The folder `infographic/` did not exist before and was created in this phase.

**How the files were made:**
1. A pptxgenjs script built the PPTX.
2. Microsoft PowerPoint (via COM) exported the PDF and the PNG from it.
3. The PPTX's empty ZIP folder entries were then removed, because `validate.py` reports that they can stop a file opening in cloud services. The content parts were compared by hash before and after, and all 41 are identical. The PDF and PNG therefore show exactly the same content.

The generator script and the draft renders are in the session scratchpad, outside the project.

## 2. Design summary

- **Format:** one landscape 16:9 slide (13.333 × 7.5 in; PDF page 960 × 540 pt).
  - The brief recommended portrait. The attached official "Info Graphic Template Guide" says the infographic must be one landscape 16:9 slide and must never be a vertical layout or a poster.
  - The official template was followed, because the brief asks for the template to be used.
- **Header:** "DEPI" wordmark, "Digital Egypt Pioneers Initiative", "Track: AI & Data Science", the project title, a one-line tagline, and the team block.
  - **Track:** the template says not to assume the track name. It was taken from `Project_Overview.md` ("DEPI, AI & Data Science track"), which cites `03_Requirements_Gathering.docx`.
  - **Logo:** the official DEPI logo was not used. The template allows "a clean professional DEPI wordmark", and permission to reuse the logo graphic was not confirmed, so a typed wordmark is used instead.
- **Layout:** four rows, read left to right as the template asks.
  1. Problem → Solution → AI & detection → Implemented.
  2. The 7-step implemented pipeline, with the optional Annotated Video drawn as a dashed side branch. It starts from the stored results and points to dashboard review, so it is not shown as a second detection pipeline.
  3. Model evaluation, Engineering & testing, and Development path.
  4. Tech stack and Outcomes badges.
- **Palette:** the template roles are used with restraint.
  - Deep navy is the primary colour, purple the secondary and teal-cyan the accent.
  - Safety orange is the highlight; green marks success; the background is light grey.
  - The four class pills use the dashboard's class colours.
  - There are no gradients.
- **Style:** rounded cards with soft shadows, thin connectors, and icons in coloured circles (react-icons Font Awesome 6, rendered to PNG). The font is Calibri; the smallest text is 7.5 pt (minor labels in the validation box).
- **No photographs or screenshots:** this avoids images of unknown source or permission and any identifiable workers.

## 3. Sources used

| Content | Source |
|---|---|
| Problem, solution, features, limitations, team, track, technologies | `docs/final_submission/Project_Overview.md` |
| Pipeline, association, rules, Annotated Video behaviour, upload validation | `docs/final_submission/Technical_Documentation.md` |
| Metrics and test counts | `docs/final_submission/Testing_and_Results.md`; `runs/M5/baseline_eval_20261203_174822/M5_BASELINE_REPORT.md` (test split); `runs/PPE/step3_evaluation/review_20261118_01/SUMMARY.md` (validation split) |
| File types | `docs/final_submission/User_Manual.md` |
| M10 grouping and the 33 → 24 re-run | `runs/M10/m10_duplicate_grouping_report.md`; `Testing_and_Results.md` |
| 0.75 target | outer `02_Literature_Review.docx`: "A proposed baseline target is mAP@0.5 ≥ 0.75 for agreed classes" |
| Development path | the implementation plan in the old project README (backup in `runs/FINAL_SUBMISSION/readme_backup_20261205_144659/`) and the stage deliverables |
| Consistency checks | `presentation/Final_Presentation.pptx`; `runs/FINAL_SUBMISSION/documentation_phase_report.md`, `presentation_phase_report.md`, `submission_audit.md` |
| Layout rules | the attached "Info Graphic Template Guide.pdf" |

## 4. Verified metrics and claims

Every figure below was checked against its source and appears exactly once in the text of both the PPTX and the PDF.

| On the infographic | Source value |
|---|---|
| Test mAP50 0.620 | 0.6202 (M5 baseline; Testing and Results) |
| Test mAP50-95 0.429 | 0.4290 |
| NoVest AP50 0.410 (weakest) | 0.410 |
| Recall at 0.25: NoHelmet 0.721, NoVest 0.714 | 0.721 / 0.714 |
| Validation mAP50 0.6815, shown in a separate box marked "separate split" | 0.6815 (step-3 summary) |
| "Test mAP50 is below the 0.75 target proposed in our literature review." | literature review (proposed baseline target) |
| "Dataset results, not proven real-site accuracy." | Project Overview §9; Testing and Results |
| Backend 228 passed, 1 skipped; frontend 112 passed (Vitest); production build passed | Testing and Results; M10 report |
| M10: same track + same violation within a fixed 5 s window = one incident | Technical Documentation; Testing and Results |
| 33 → 24, re-run on the saved results of a 31 s video; historical records unchanged | M10 report table ("31-second video, 33, 24") |
| "Tracker resets can still duplicate" | Project Overview §9 |
| 2 fps sampling; JPG/PNG and MP4/MOV/AVI/MKV; two YOLOv8n models on CPU | Overview; User Manual; Technical Documentation |
| "Unknown never raises an incident"; every incident starts as "Needs review" | Overview §7, §9 |
| Annotated Video: optional, off by default; redraws saved `results.json`; no new detection, no database writes | Overview §4; Technical Documentation |
| Not implemented: live camera streams, restricted zones, risk levels, alerts, authentication | Overview §3 |
| Tech badges: Python, PyTorch, Ultralytics YOLOv8n, OpenCV, FastAPI, SQLAlchemy, MySQL / MariaDB, React, Vite | Overview §6 |
| Outcomes: web prototype, REST API, PPE model, docs & deck | Overview; documentation and presentation phase reports |

**Wording checks:**
- No claim of certification, production readiness or replacing supervisors.
- No "real-world accuracy" claim.
- No invented layers, metrics or features.
- Validation and test figures are never combined.

## 5. Team shown

The header shows "Team Skills Dynamix · No. 178 · ALX5_AIS2_S1" and the four members from the current `Project_Overview.md`:

| Name | Role |
|---|---|
| Omar Mohamed Elsayed Khalil | Team leader |
| Naira Wahed Ahmed Ali | CV / AI |
| Noureen Hamdy Mahmoued | Frontend |
| Seifelden Mohamed Awad Farfour | Backend |

"Begad" does not appear anywhere in the extracted text. No supervisor, reviewer or other person is named.

## 6. QA performed

| Check | Result |
|---|---|
| PPTX structure: `validate.py`, run after the ZIP folder entries were removed | **All validations PASSED** |
| PPTX slide count (`slide_text.py`) | 1 |
| PDF opens (PyMuPDF) | 1 page, 960 × 540 pt, ratio 1.7778 (16:9) |
| PDF fonts | Calibri, Calibri Bold and Calibri Italic, all embedded as subsets |
| PDF page rendered to an image (PyMuPDF, 192 dpi) and inspected | matches the PowerPoint render: no clipping, overlap or overflow |
| Visual iterations | 5 render-and-fix rounds (see the list below) |
| Margins | at least 0.45 in at the sides; content ends above the bottom edge |
| Contrast | dark text on white or light cards; white text only on navy, green, teal, red or orange fills |
| Numbers | each metric found once in both the PPTX text and the PDF text (section 4) |
| Team | 4 names present, matching the Project Overview; Begad absent |
| Forbidden-claim search for certified, production-ready, guarantee, real-world accuracy, replaces supervisor | none found; the only "accuracy" text is the disclaimer |

**Defects fixed during the iterations:**
- the tagline wrapping onto a second line;
- the class pills overlapping the "Detection ≠ decision" note;
- card bullets overflowing their cards;
- the Annotated Video box text wrapping;
- test-count labels colliding with the M10 text;
- the evaluation footnote overflowing, then wrapping onto an orphan word;
- timeline labels colliding with the connector lines;
- the outcomes line running into the bottom margin.

## 7. Limitations and unverified items

- **Other viewers:** rendering was checked in Microsoft PowerPoint 16 and in PyMuPDF (for the PDF) only. Google Slides, Keynote and LibreOffice were not tested; the PDF is the reference file.
- **Printing:** the infographic was not test-printed. It was designed for screen and projection at 16:9; on A4 it prints only at reduced size.
- **Logo:** the official DEPI logo is not used, because reuse permission was not confirmed (see section 2).
- **Timeline:** it shows the order of the documented phases but not their dates. Dates were not reliably documented for every phase.
- **Sources:** the metrics come from the existing reports; no evaluation was re-run in this phase, as instructed.

## 8. Nothing else modified

**Protected files:** the hashes are unchanged after this phase.

| File | SHA-256 prefix |
|---|---|
| `Project_Overview.md` | `1eb7804f28d1` |
| `Technical_Documentation.md` | `910962ba1d98` |
| `Testing_and_Results.md` | `f6a8c1c9344b` |
| `User_Manual.md` | `d7aabcd7de7e` |
| outer `README.md` | `db36f1540e8b` |
| project `README.md` | `a94b54f31845` |
| `presentation/Final_Presentation.pptx` | `29a9bd08eb94` |

**Modified-file search:** this looked for files newer than `presentation_phase_report.md` in:
- the top level of the outer folder and of the project folder;
- `src`, `frontend/src`, `tests`, `docs`, `presentation`, `test_images`, `videos`;
- the project `runs/` and the outer `runs/`.

It found only the three new files in `infographic/`. This report was written afterwards.

**Not done in this phase:**
- no application code, configuration, model weights, datasets, uploads, evidence images or Annotated Videos were changed;
- no inference or processing job was run;
- neither database was queried or modified;
- nothing was deleted, moved or cleaned up.

**Background process:** the guarded test backend from M10 was left running, as it was. No requests were made to it.

**Git and publishing:** no Git repository was initialised, GitHub was not accessed, and nothing was uploaded or published. GitHub preparation has not been started.
