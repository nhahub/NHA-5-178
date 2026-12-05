# Final Documentation Completion Report

**Date:** 2026-12-05
**Phase:** final documentation completion and submission-readiness audit.
**Scope:** documentation and screenshots only. No source code, database records, models, presentation or infographic were changed.

Paths are relative to the project folder `AI-Construction-Safety-Monitor/` unless stated otherwise.

## 1. Deliverables

| File | Pages | Size | SHA-256 |
|---|---|---|---|
| `docs/final_submission/AI_Construction_Safety_Monitor_Final_Documentation.docx` | — | 5,074,343 B | `6d1add9d2a295d523edfa3e28f34025ccabd117c46c334d2d797b5d76780598b` |
| `docs/final_submission/AI_Construction_Safety_Monitor_Final_Documentation.pdf` | 55 | 3,853,650 B | `4a889c30c8e818494c2e6073d18e8ac2c5b9c10b18036ba8343e5c552775dde3` |

**How the files were produced:**

1. The document was generated with docx-js from scripts in the session scratchpad, outside the project.
2. It was opened in Microsoft Word, where the table of contents was updated.
3. Word saved the DOCX and exported the PDF.
4. The DOCX metadata (author and last-modified-by) was set to "Team Skills Dynamix", and empty ZIP folder entries were removed.

## 2. Template and format

**Structure:** the document follows the official DEPI project documentation guideline (`R5- Project Documentation Last Updates.pdf` and `R5- Project Documentation (1).pdf`; `Project DocumentationWith Info-Graph.pdf` for section 7.5).

- Every required section, 1.1 to 7.5, is present in the guideline's order and under its headings. A References section follows.
- The guideline's documentation schedule is reproduced as Table 1.

**Layout and typography:**
- **Page:** US Letter with 1-inch margins. A landscape page is used for the infographic.
- **Text:** Calibri 11 pt, justified. Code is in Consolas.
- **Running elements:** each page header carries the two logos from the official template. The footer reads "Page X of Y".

**Navigation and numbering:**
- **Table of contents:** generated automatically for heading levels 1 and 2.
- **Figures and tables:** numbered automatically (26 figures and 47 tables). Each has a caption and is referred to in the text.

**Chapter breaks:** each main chapter starts on a new page.

**Source file:** the adapted document (`AI_Construction_Safety_Monitor_Project_Documentation.docx`, supplied outside the project folder) was used as a source. It was not edited. The official template files were not edited either.

## 3. Sections completed

| Section | Content |
|---|---|
| Cover, Contents, About this document | Title page, team table (4 members and their roles), DEPI schedule, the "Nature of the system" disclaimer, labelling conventions |
| 1 Project Planning & Management | Proposal and objectives O-01 to O-04, scope, Gantt chart (Figure 1) and timeline (Figure 2), milestones with evidence, deliverables, resources, roles, WBS, planning and implementation risk registers, KPI tables with measured outcomes |
| 2 Literature Review | Related work, studies table, implications. 2.1 states that no written lecturer assessment had been received. 2.2 lists improvements; 2.3 maps grading areas to evidence |
| 3 Requirements Gathering | Stakeholders, UC-01 to UC-06 and US-01 to US-08, FR-01 to FR-15 and NFR-01 to NFR-10, each with implementation status |
| 4 System Analysis & Design | Use cases, constraints, architecture and pipeline, components, ERD, logical and physical schemas, data-flow, sequence, activity, state and class diagrams. Also UI routes, screenshots, UI guidelines, technology stack, deployment and component diagrams, API, testing and deployment strategy |
| 5 Implementation | Code structure and size, docstring coverage, conventions, security, version control status, README summary, installation, environment variables, execution |
| 6 Testing & QA | Test plan, validation and test metrics, M6.4, requirement test cases TC-01 to TC-15, end-to-end cases E2E-01 to E2E-14, M10 re-run, limitations, automated tests, issues |
| 7 Final Presentation & Reports | User Manual summary with screenshots, technical summary, implemented versus future work, the presentation (18 slides), challenges, the video demonstration status, the infographic |
| References | 8 entries in APA style |

## 4. Screenshots and where each is used

All screenshots come from the running prototype connected to the isolated test database `safety_monitor_test`. Pages were only viewed: no record was created, reviewed or changed. Faces in sample media were pixelated.

| File (`docs/final_submission/assets/screenshots/`) | Figure | Section | SHA-256 prefix |
|---|---|---|---|
| `dashboard_overview.png` | 15 | 4.4 | `757cceeab0115603` |
| `incidents_list_filters.png` | 16 | 4.4 | `bcccdb901aa6af87` |
| `incident_detail_review_redacted.png` | 17 | 4.4 | `8f645347af613dcb` |
| `image_detection_upload_page.png` | 20 | 7.1 | `543bd581c1f85a2d` |
| `image_detection_result_redacted.png` | 21 | 7.1 | `98ccca52b0122b49` |
| `ai_debug_view_worker_trace_redacted.png` | 22 | 7.1 | `6194f727c131aadd` |
| `ai_debug_view_detection_table.png` | 23 | 7.1 | `0aef5af8958b72cc` |
| `upload_video_page.png` | 24 | 7.1 | `cb08ceaec8912870` |
| `video_job_status.png` | 25 | 7.1 | `eeb60ae7891552b6` |

**Diagrams created for this document** (`docs/final_submission/assets/diagrams/`):

| File | Figure | SHA-256 prefix | Based on |
|---|---|---|---|
| `planned_gantt_chart.png` | 1 | `c221246e7def4f97` | the Stage 1 work breakdown |
| `deadlines_and_milestones_timeline.png` | 2 | `ac7e1fce597833ed` | DEPI deadlines and dated milestone reports |
| `class_diagram.png` | 14 | `1ee9f1ab3fda47cb` | the source code |

**Other figures:**
- Figures 3 to 13, 18 and 19 are the team's diagrams taken from the adapted documentation. They were checked against the code.
- Figure 26 is a rendering of the current infographic PDF.

## 5. Sources used (in priority order)

1. **Official DEPI guideline and template files:** the R5 documentation PDFs and the documentation and infographic guides.
2. **Source code:**
   - `src/`, `frontend/src/` and `tests/`;
   - `src/db/models.py` for the schema;
   - `src/pipeline/ppe_pipeline.py` for the inference settings;
   - the API routers for the endpoints and error codes.
3. **Milestone and test reports:**
   - `runs/PPE/step3_evaluation/review_20261118_01/`
   - `runs/M5/baseline_eval_20261203_174822/`
   - `runs/M6/`, `runs/M7/`, `runs/M8/`
   - `runs/M9/m9_execution_report.md`
   - `runs/M10/m10_duplicate_grouping_report.md`
4. **Existing project documents:**
   - `docs/final_submission/*.md` and the two READMEs;
   - the team's Stage 1 to 3 documents, as reproduced in the adapted documentation.
5. **Presentation and infographic:** used only for slide titles and the infographic description.

## 6. Metrics verified

The figures in the document were checked against the reports listed in Section 5. Each value was then confirmed by a text scan of the final PDF.

| Metric | Value in document | Source |
|---|---|---|
| Test-clean mAP50 / mAP50-95 | 0.620 / 0.429 | M5 baseline evaluation |
| Per-class AP50 (Helmet, NoHelmet, NoVest, Vest) | 0.649, 0.590, 0.410, 0.832 | M5 |
| Precision / recall at threshold 0.25 | NoHelmet 0.561 / 0.721; NoVest 0.345 / 0.714 | M5 |
| Validation-split mAP50 (separate split) | 0.6815 | validation review 18 Nov |
| Automated tests | Backend 228 passed, 1 skipped; frontend 112 passed; build passed | M10 report |
| M10 re-run | 33 → 24 on the saved results of a 31-second video; same valid track and type; fixed 5 s window; historical records unchanged | M10 report |
| Runtime | 8.24 s 4K clip, 17 sampled frames in 8.9 s | M9 report |
| Literature target | mAP@0.5 ≥ 0.75, reported as not met | Stage 2 literature review |

**How the metrics are framed in the document:**
- Dataset metrics are stated as not being real-world accuracy, in four places.
- Validation-split and test-split results are never averaged together.

## 7. References audit

- There are 8 references, in APA 7 style.
- Each reference is cited in the text, and each in-text citation has a reference entry.
- **DOIs present:** Ferdous & Ahsan (2022), Liu et al. (2021) and Wang et al. (2021).
- **Missing details, left unfilled:** the Wang et al. (2023) DOI, the full author list of Wang et al. (2021), and the author and year of the Mendeley dataset. They are listed in `unresolved_documentation_items.md`.
- No URL, DOI or date was added without a source.

## 8. Placeholder and wording scans (final PDF and DOCX)

**Template and placeholder text:** the following terms returned 0 matches:
- "Information Required", "Template requirement", TODO, TBD, "Insert ";
- "placeholder", lorem, XXX, "[name]", "screenshot here".

**AI and authoring meta-statements:** the following returned 0 matches:
- "as an AI", "language model", Claude, ChatGPT, Anthropic;
- "generated by", "I have", "we have added", "this document was written".

**Private information:**
- `C:\Users`, `C:/Users`, AppData, "My Files" and the local user name: 0 matches in the PDF text and in `word/document.xml`.
- The DOCX metadata author and last-modified-by both read "Team Skills Dynamix".

**Team names:** each of the 4 members appears twice, in the cover and roles tables. "Begad" appears 0 times.

**"To be confirmed":** 4 occurrences, all genuine open statuses:
- the proposed detector target;
- the dataset licence;
- licence and media provenance;
- footage provenance.

**Claims:** "certified", "production-ready" and "replace" appear only in the disclaimer that denies them. "guarantee" does not appear.

## 9. Visual QA

- **Pages inspected:** all 55 pages of the final PDF, as contact sheets at 80 dpi. Earlier builds were also inspected at higher zoom for:
  - the redaction of faces in Figures 17, 21 and 22;
  - the legibility of the class diagram.
- **Layout faults fixed during this phase:**
  - a table of contents running onto an extra page;
  - uneven word spacing next to inline code;
  - half-empty screenshot pages;
  - an infographic that was too small;
  - an orphaned table row;
  - headings separated from their figures;
  - a two-line page at the end of Section 4.
- **Result:** no blank page, no clipped figure, and no heading left at the bottom of a page apart from its content. The only pages that end early are the last pages of chapters, because each chapter starts on a new page (pages 13, 40 and 45), plus page 27, which ends after a full-width figure.
- **Long tables:** where a table continues across pages, its header row repeats.
- **DOCX checks:** opened, updated and saved by Microsoft Word. The docx skill's `validate.py` reports "All validations PASSED".

## 10. Unresolved items

These items need team input. They are listed in `runs/FINAL_SUBMISSION/unresolved_documentation_items.md`. The document states each gap honestly and does not fill it with invented content.

## 11. Checks not performed

- The files were not opened in LibreOffice, Google Docs, Pages or a second PDF reader. Only Microsoft Word and PyMuPDF were used.
- The document was not printed.
- No spelling check was run beyond Word's own handling on export.
- **Not performed by the system or the team; reported as such in the document:**
  - user acceptance testing;
  - a formal accessibility (WCAG) audit;
  - validation on real construction sites.
- No external link or DOI in the references was opened online during this phase.
- Word reported `RPC_E_DISCONNECTED` when closing after the PDF export. The export had already completed, and both files were then checked as described above.

## 12. Files created or modified in this phase

**Created:**
- `docs/final_submission/AI_Construction_Safety_Monitor_Final_Documentation.docx`
- `docs/final_submission/AI_Construction_Safety_Monitor_Final_Documentation.pdf`
- `docs/final_submission/assets/screenshots/`: 9 PNG files (the folder is new)
- `docs/final_submission/assets/diagrams/`: 3 PNG files (the folder is new)
- `runs/FINAL_SUBMISSION/final_documentation_completion_report.md` (this report)
- `runs/FINAL_SUBMISSION/unresolved_documentation_items.md`

**Modified:** none. No existing document was edited, so no timestamped backup was needed. The adapted documentation and the official template files were only read.

**Outside the project:** generator scripts, intermediate renders and QA images were kept in the session scratchpad only.

## 13. No-modification confirmation

The protected files have the same SHA-256 hashes as those recorded in `infographic_phase_report.md`:

| File | SHA-256 prefix | Status |
|---|---|---|
| `docs/final_submission/Project_Overview.md` | `1eb7804f28d1` | unchanged |
| `docs/final_submission/Technical_Documentation.md` | `910962ba1d98` | unchanged |
| `docs/final_submission/Testing_and_Results.md` | `f6a8c1c9344b` | unchanged |
| `docs/final_submission/User_Manual.md` | `d7aabcd7de7e` | unchanged |
| outer `README.md` | `db36f1540e8b` | unchanged |
| project `README.md` | `a94b54f31845` | unchanged |
| `presentation/Final_Presentation.pptx` | `29a9bd08eb94` | unchanged |

**Changed-file search:** no file under `src/`, `tests/` or `frontend/src/` is newer than the infographic phase report. In `docs/` the only newer files are the deliverables and assets listed in Section 12.

**Infographic (not changed by this phase):** `infographic/` now contains:
- a PDF, SHA-256 `b68f5d0cbfb735c6…`, 361,234 B, modified 16:52;
- a PPTX, SHA-256 `40dd74d34e8e24a0…`, 130,019 B, modified 16:52.

These hashes differ from those in `infographic_phase_report.md`, and the PNG listed there is no longer present. The changes, which add the official logos, were not made by this phase. This phase did not touch the infographic. Section 7.5 and Figure 26 describe and show the current PDF.

**Database:**
- Only the isolated `safety_monitor_test` database was used, through the already running guarded test backend, and only for viewing.
- The before and after snapshots of the test database are identical.
- The `safety_monitor` database was not accessed.
- No inference, video processing, Annotated Video generation or upload was triggered.

**Git:** no Git repository was initialised and GitHub was not accessed.
