# Final Submission — Presentation Phase Report

**Date:** 2026-12-05.

**Scope:** the final DEPI presentation only. The infographic phase was not started.

Paths are relative to the project folder `AI-Construction-Safety-Monitor/` unless stated.

## 1. Final PPTX

| Item | Value |
|---|---|
| Path | `presentation/Final_Presentation.pptx` (new folder; nothing existed there before) |
| Size | 335,068 bytes |
| SHA-256 | `29a9bd08eb94…` |
| Format | 16:9 widescreen (13.33 × 7.5 in), fonts Calibri only |
| Structure | Built on a custom theme and three layouts (cover, light content, dark content), in sections: Introduction, Solution, AI and system, Results, Conclusion |
| Editability | All diagrams and charts are editable PowerPoint shapes and native charts. The only picture is one dashboard capture (section 5) |

## 2. Number of slides

**18 slides:**
- the 17 requested slides, in the requested order;
- one added References slide (18).

## 3. Slide-by-slide summary

| # | Title | Main message | Visual | Main source |
|---|---|---|---|---|
| 1 | AI Construction Safety Monitor | Prototype: the model flags, a supervisor decides | Team cards (4 members, roles) | Project_Overview.md |
| 2 | Why PPE monitoring needs help | Manual checking doesn't scale; the literature points to YOLO and warns that detection ≠ compliance | Icon cards with citations | 02_Literature_Review.docx §3, 7, 8 |
| 3 | Problem statement | Reviewable incidents without pretending the model is always right | Statement banner + 4 challenge tiles | Project_Overview §1; lit. review §7 |
| 4 | Project objectives | Six objectives, from detection to honest reporting | 3×2 numbered cards | Project_Overview §2 |
| 5 | Scope and requirements | Implemented vs. not implemented (FR-01…FR-15) | Two-column comparison | Project_Overview §8; 03_Requirements §5 |
| 6 | Proposed solution and workflow | The AI proposes, a person decides | 5-step flow; model / rules / supervisor bar | Project_Overview §7; User_Manual |
| 7 | System architecture | One shared pipeline; Annotated Video only reads saved results | Editable architecture diagram | Technical_Documentation §1, 2, 8, 10; `src/` |
| 8 | Technology stack and data | Open-source stack, CPU inference, public dataset | Layer cards + dataset/training panel | Technical_Documentation; data_balanced.yaml; args.yaml |
| 9 | AI detection pipeline | Detection, association, rules and review are separate stages | 4-stage flow + class colour chips | Technical_Documentation §4; ppe_pipeline.py; association.py |
| 10 | Safety rules and incident generation | No incident without explicit evidence | Status table, lifecycle diagram, dedup box | Technical_Documentation §5 |
| 11 | Video processing and Annotated Video | 2 fps analysis; the annotated copy re-draws saved results | Job-state flow; illustrative A/H frame strip | Technical_Documentation §6, 8, 12 |
| 12 | Dashboard and AI Debug View | Evidence-based review; debug view explains without changing results | Real P2 capture + illustrative trace diagram | User_Manual §3, 9, 10; Technical_Documentation §9 |
| 13 | M10: duplicate incident grouping | Same track + same violation within 5 s = one incident; track resets remain | c4 timeline, native chart (clips c1–c4), 33 → 24 callout, limitation box | m10_duplicate_grouping_report.md |
| 14 | Model evaluation | Test mAP50 0.620; NoVest weakest; dataset metrics ≠ site accuracy | Stat tiles, 2 native charts, validation tile kept separate | M5_BASELINE_REPORT.md; step3 SUMMARY.md |
| 15 | Software testing and end-to-end results | All tests pass; full video path demonstrated | Stat tiles + 5-step M9 flow | Testing_and_Results §2–3; m9_execution_report.md |
| 16 | Limitations and future work | A working prototype with clear boundaries | Two contrasting panels | Project_Overview §9–10; M6_4_REPORT.md |
| 17 | Conclusion and demonstration | End to end, explainable, honest | Takeaway cards + 5-step demo script | Docs, User_Manual |
| 18 | References | The 7 literature-review references, verbatim | Reference card | 02_Literature_Review.docx §9 |

**Differences from the requested outline:**
- **Slide 18 added.** References were required to come only from project materials, and a dedicated slide keeps the other slides uncluttered.
- **Dataset and training** are on slide 8 rather than a slide of their own, to stay within about 17 content slides.
- **Official DEPI outline:** none was found. No `.pptx`/`.potx` template or presentation guideline exists in the outer or project folder. `01_Project_Planning_and_Management.pdf` could not be read (no PDF renderer), so any presentation requirement it may contain is **Not verified**.

## 4. Source documents used

1. `runs/FINAL_SUBMISSION/submission_audit.md`:
   - section 3 (asset inventory);
   - section 9 (presentation outline);
   - section 14 (licence and media blockers).
2. `runs/FINAL_SUBMISSION/documentation_phase_report.md`.
3. `docs/final_submission/` (all four documents). `Project_Overview.md` was read in its current state (SHA-256 `1eb7804f…`, edited after the documentation phase; the Testing & Integration row was removed).
4. Run reports:
   - `runs/M10/m10_duplicate_grouping_report.md` (integration table, replay, limitation);
   - `runs/M9/m9_execution_report.md`;
   - `runs/M5/baseline_eval_20261203_174822/M5_BASELINE_REPORT.md`;
   - `runs/PPE/step3_evaluation/review_20261118_01/SUMMARY.md`;
   - `runs/M6/m6_4_common_20261204_183958/M6_4_REPORT.md`.
5. Stage deliverables (outer folder):
   - `02_Literature_Review.docx` (findings, synthesis, 0.75 target, references);
   - `03_Requirements_Gathering.docx` (FR wording, stakeholders).
   - Text was extracted read-only into the scratchpad.
6. Code, read-only and only where needed: `src/pipeline/ppe_pipeline.py`, `src/monitoring/association.py`, `src/safety_rules/incident_grouping.py`, plus the verification already recorded in the documentation phase.

**Inaccessible:** `01_Project_Planning_and_Management.pdf` (no PDF renderer installed).

## 5. Visual asset inventory and provenance

| Asset | Shows | Source | Safe to use? | Used |
|---|---|---|---|---|
| `runs/P2/screenshots/01_overview_desktop.png` | Overview page: counts, violations by type, 3 latest incidents (file names `construction.jpg` and a stock-style video name, "Demo camera" labels) | Team's own P2 milestone capture | **Yes.** No worker imagery, no reviewer names, no personal data | **Slide 12.** Captioned as an actual capture from the earlier P2 milestone; the caption states that the final navigation also has Image detection and Upload video |
| `runs/P2/screenshots/02–17` | Incident lists, incident details with evidence images, review steps | P2 captures | **No.** Evidence images of workers (unknown provenance); review screens show reviewer names; older UI | No |
| `runs/debug_view_runtime_20261204/**`, `runs/debug_view_20261204/**` | AI Debug View on sample photos | Team captures | **No.** Contain `test_images/` worker photos of unknown provenance | No (replaced by an illustrative trace diagram, labelled as such) |
| `runs/M7/worker_crop_20261205/examples/*` | Dataset worker crops | Dataset images | **No.** Dataset licence unverified | No |
| `runs/M5/.../confusion_matrix_clean.png` and outer `runs/detect/.../*.png` | Confusion matrices, training curves | Ultralytics outputs from the team's runs | Yes (no people) | No. The metrics are shown as native editable charts instead. Counts were cross-checked: NoHelmet 111/154 = 0.721 |
| `test_images/`, `videos/`, evidence, annotated MP4s, scratchpad M9/M10 captures | Workers, sites | Unknown provenance / temporary | **No** | No |
| Icons | Font Awesome 6 Free glyphs via `react-icons`, rendered to PNG | Font Awesome Free (icons under CC BY 4.0) | Yes | Throughout |

**Illustrative (not captures), labelled on the slides:**
- the A/H frame strip (slide 11);
- the debug-view trace diagram (slide 12).

All diagrams were drawn from the documented behaviour.

## 6. Metrics verification

Every figure was checked against its source report and against the extracted slide text.

| Figure in the deck | Source value |
|---|---|
| Test mAP50 0.620 / mAP50-95 0.429 (test-clean, 334 images, 9 shared frames excluded) | M5: 0.6202 / 0.4290 |
| AP50 Helmet 0.649, NoHelmet 0.590, NoVest 0.410, Vest 0.832 | M5 per-class table |
| Recall at 0.25: NoHelmet 0.721, NoVest 0.714. At 0.50: 0.552 / 0.365. Precision at 0.25: 0.561 / 0.345 (notes) | M5 threshold tables |
| Validation mAP50 0.6815 (separate tile, never combined) | Step 3 SUMMARY |
| 228 passed / 1 skipped; 112 passed in 11 files; build passed; 30 M10 tests | M10 report §11 |
| M9: 3840×2160, 25 fps, 206 frames, 8.24 s; 8.9 s; 17/17; 0 errors; 0 new / 1 already recorded; ready 7.3 s (render 6.8 s); 1280×720; 17/189/0; 21,811,499 B; exact seeks; identical hash | M9 report |
| M10 clips 11→7, 6→5, 4→4, 9→8, c5 0, repeat 0 new / 7 already recorded; c4 timeline 0.52 / 3.52 / 7.00 s (+3.00, +6.48) | M10 report table |
| 33 → 24 (replay on the saved results of the 31-second site video; no records changed); EL_LOLO 4 → 2 (notes only) | M10 report "Effect on the original videos" |
| M6.4 option C 0.629 vs 0.614 on `test_clean_v2`, CI includes zero, not deployed | M6.4 report |
| Literature-review proposed target mAP@0.5 ≥ 0.75 | 02_Literature_Review.docx §7 |

**Statements on the slides:**
- the deck states that dataset metrics are not real-site accuracy;
- validation and test are never combined.

## 7. Speaker notes status

**All 18 slides have speaker notes.** Each set covers:
- the main message;
- what to say, written for non-technical and technical evaluators;
- why the design was chosen, where relevant;
- what the system cannot do;
- the source;
- a transition to the next slide.

Slide 17's notes contain a 5-step demo script with a fallback, and recommend a test database for the live review step. Slide 18's notes contain short answers to likely questions.

No individual contributions beyond the documented roles were invented.

## 8. Missing team information and placeholders

**Roster discrepancy.**
- The deck follows the **current `Project_Overview.md`**, which lists four members:
  - Omar Mohamed Elsayed Khalil, team leader;
  - Naira Wahed Ahmed Ali, computer vision / AI;
  - Noureen Hamdy Mahmoued, frontend;
  - Seifelden Mohamed Awad Farfour, backend.
- `03_Requirements_Gathering.docx` and `submission_audit.md` also list **Begad Ahmed Gad Ahmed, Testing & Integration**.
- **Please confirm the roster before presenting.** If he should appear, add a fifth card on slide 1.

**Other information:**
- **Not included (unknown):** supervisor/instructor name, university or training provider, logo, presentation date. The deck says "December 2026", taken from the Project Overview's document status.
- **Placeholders:** none in the deck.

## 9. Compatibility and rendering limitations

- **Validation:**
  - opened and exported in **Microsoft PowerPoint 16** (COM automation, read-only) — all 18 slides present and in order;
  - the skill's OOXML validator passed (schema, relationships, content types, charts).
- **Visual review:** every slide was rendered to PNG and inspected. Issues found and fixed:
  - centred titles;
  - misaligned role bars;
  - an overlapping arrow label;
  - unaligned status chips;
  - 7 pt labels;
  - a timeline label outside its card;
  - numbers split from their units.
- **Previews:** the 18 slide PNGs are in the session scratchpad (`…/scratchpad/pres/final_preview/`), outside the project. No PDF was produced (LibreOffice is not installed).
- **Fonts:** Calibri only, so the layout is reliable in PowerPoint on Windows and macOS.
  - Other viewers (Google Slides, LibreOffice) may substitute fonts and reflow text slightly: **Not verified**.
  - Native charts use theme fonts.
- **Screenshot:** the embedded capture is a PNG; at projector resolution its small UI text is decorative context, not meant to be read.

## 10. Remaining presentation improvements (optional)

1. Confirm the team roster (section 8) and add the institution or supervisor if required.
2. If licence-cleared sample media become available, add a real capture of:
   - the AI Debug View;
   - the video job page;
   - an Annotated Video frame.
3. If DEPI provides an official template or slide order, re-flow the content onto it.
4. Rehearse timing: 18 slides at about 1 minute each, plus a 5-minute demo, fit a 20–25-minute slot. The deck content was not timed.

## 11. No changes to the application or completed documentation

- **Created in this phase:**
  - `presentation/Final_Presentation.pptx`;
  - this report.
- **Unchanged and verified:**
  - documentation and READMEs:
    - `Technical_Documentation.md` `910962ba…`;
    - `Testing_and_Results.md` `f6a8c1c9…`;
    - `User_Manual.md` `d7aabcd7…`;
    - project README `a94b54f3…`;
    - outer README `db36f154…`.
  - `Project_Overview.md` `1eb7804f…` was edited by you before this phase and was not touched.
- **Not modified:** application code, frontend, APIs, configuration, either database, models, datasets, uploads, evidence, annotated videos and backups.
  - A modified-file search found only the PPTX.
  - The screenshot used (`f112a748…`) was read only.
- **Not done:** no retraining, no M11 work.
- **Build tooling:**
  - generator script, `pptxgenjs`, `python-pptx` and validation libraries were installed only in the session scratchpad;
  - the project's `.venv` and `frontend` were not changed;
  - npm and PyPI packages were downloaded for that tooling; no project data was sent anywhere.

## 12. GitHub and uploads

GitHub was not accessed, no Git repository was created or cloned, and nothing was uploaded or published.
