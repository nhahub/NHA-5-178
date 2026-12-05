# AI Construction Safety Monitor — Testing and Results

This document reports only results that exist in the project's saved reports. Each result has one of three labels:

- **[Measured]** — a model metric computed on a labelled dataset split;
- **[Software test]** — an automated test run;
- **[Observed demo]** — an end-to-end run of the application, observed and recorded.

The source of every figure is given in [section 7](#7-sources). Metrics describe performance on labelled dataset images. They are **not** a measure of performance on any real construction site; no such site validation has been done.

## Contents

1. [Model evaluation](#1-model-evaluation)
2. [Software tests](#2-software-tests)
3. [M9 demo: video processing and Annotated Video](#3-m9-demo-video-processing-and-annotated-video)
4. [M10: duplicate grouping](#4-m10-duplicate-grouping)
5. [Retraining experiment (not deployed)](#5-retraining-experiment-not-deployed)
6. [Interpretation and limitations](#6-interpretation-and-limitations)
7. [Sources](#7-sources)

## 1. Model evaluation

Model: `best.pt` (YOLOv8n, four classes), image size 320. Trained on a balanced training set of 1,800 images for 30 epochs (seed 42). Dataset: Mendeley PPE dataset, 2,286 images.

### 1.1 Validation split vs. test split

The dataset has separate **validation** (343 images) and **test** (343 images) splits, next to 1,600 original training images (1,800 after balancing). **The validation and test splits contain different images, so their metrics are not interchangeable.** They should not be averaged or compared as if they measured the same thing. The test split is the primary result.

### 1.2 Test split (primary result) — [Measured]

"test-clean" excludes 9 test frames that came from a video also used in another split (334 images, 858 instances remain).

| Metric | test-clean | test-full (343 images, 884 instances) |
|---|---|---|
| mAP50 | **0.620** (0.6202) | 0.6268 |
| mAP50-95 | **0.429** (0.4290) | 0.4337 |

Per-class AP50 on test-clean:

| Helmet | NoHelmet | NoVest | Vest |
|---|---|---|---|
| 0.649 | 0.590 | **0.410** | 0.832 |

Recall and precision of the violation classes at fixed detector thresholds (test-clean, IoU 0.5):

| Class | Threshold 0.25 (production setting): precision / recall | Threshold 0.50: recall |
|---|---|---|
| NoHelmet | 0.561 / **0.721** | 0.552 |
| NoVest | 0.345 / **0.714** | 0.365 |

These are **detector** figures, the upper limit of what the system can find. They are not incident recall. The rules additionally require a confidence of at least 0.5 and a confident association with a worker. Running through the production inference path gives roughly 0.01 lower mAP50 than Ultralytics' `model.val`.

### 1.3 Validation split — [Measured]

343 images, 829 instances, image size 320:

| Precision | Recall | mAP50 | mAP50-95 |
|---|---|---|---|
| 0.6243 | 0.6949 | **0.6815** | 0.4674 |

Per-class mAP50: Helmet 0.622, NoHelmet 0.738, NoVest 0.525, Vest 0.841. At threshold 0.25 and IoU 0.5: 649 true positives, 581 false positives, 180 false negatives. At image size 640 the same model scores lower (mAP50 0.6158), which is why 320 is used.

## 2. Software tests

Run on 5 December 2026 after M10, against the final code — [Software test]:

| Suite | Command | Result |
|---|---|---|
| Backend (Python `unittest`, temporary SQLite) | `python -m unittest discover -s tests` | **228 passed, 1 skipped**. The skipped test needs a Windows file-symlink privilege. |
| Frontend (Vitest) | `npm test` | **112 passed** in 11 test files |
| Production build | `npm run build` | **Passed** |

The backend suites cover: association, PPE rules, video sampling, the shared pipeline, the image detection API, the incidents API and review lifecycle, the database layer, video ingest, video upload API and worker, the AI Debug View, Annotated Video, retention, and M10 incident grouping (30 tests).

## 3. M9 demo: video processing and Annotated Video

End-to-end run through the dashboard against a separate test database — [Observed demo]:

| Step | Result |
|---|---|
| Input | Sample video, 3840×2160, 25 fps, 206 frames, 8.24 s |
| Processing | `completed` in 8.9 s; 17 of 17 sampled frames processed (2 fps); 0 frame errors |
| Incidents | 0 new, 1 already recorded (the same incident from an earlier run, as expected from deduplication) |
| Annotated Video | Ready 7.3 s after clicking **Generate annotated video** (render 6.8 s); 1280×720, 25 fps, 206 frames; analysed / held / not analysed 17 / 189 / 0; 21,811,499 bytes (20.8 MiB); no audio |
| Playback | Played in the browser; seeks to 5.0, 1.2, 0.2 and 7.5 s landed exactly; HTTP Range responses (206) |
| Download | **Download MP4** file hash identical to the server file; OpenCV read 1280×720, 25 fps, 206 frames, 8.240 s, H.264 |
| Integrity | Original video file unchanged (hash checked before and after) |

## 4. M10: duplicate grouping

**Rule:** same video job, same track ID, same violation type; fixed 5-second window from the first occurrence (inclusive); the first occurrence is kept unchanged.

### 4.1 Automated tests — [Software test]

30 new grouping tests (`tests/test_incident_grouping.py`), included in the 228 backend tests above.

### 4.2 Integration on short clips — [Observed demo]

Five short clips were cut from one site video and uploaded through the dashboard to a test database:

| Clip | Raw candidates | Stored | Result |
|---|---|---|---|
| c1 — one worker repeating | 11 | 7 | Repeats of the same track at 0, +2.00, +3.52 and exactly +5.00 s became one incident |
| c2 — several workers, same rule | 6 | 5 | Three workers without helmets gave three separate incidents |
| c3 — one worker, two rules | 4 | 4 | Missing helmet and missing vest stayed separate |
| c4 — repeat after more than 5 s | 9 | 8 | A repeat at +3.00 s was grouped; one at +6.48 s became a new incident |
| c5 — no violation | 0 | 0 | No incident |
| c1 uploaded again | 11 | 0 new, 7 already recorded | No duplicates |

All stored incidents started as "Needs review" and had evidence images.

### 4.3 Effect on earlier videos (replay only) — [Observed demo]

The grouping was replayed on the saved results of earlier videos without changing any stored record:

| Video | Candidates before | After grouping |
|---|---|---|
| 31-second site video | 33 | 24 |
| `EL_LOLO` clip | 4 | 2 |

**Existing records unchanged:** the 62 incidents already in the test database were verified unchanged by checksums after M10. Stored incidents are never regrouped.

**Known limitation:** grouping only joins incidents of one unbroken track. When a track resets (movement, occlusion, crossing workers, camera motion, leaving the frame), the same worker can still produce a new incident. Most remaining repeats in the 31-second video are of this kind.

## 5. Retraining experiment (not deployed)

M6.4 trained three alternative models — [Measured]. On a revised clean test set (`test_clean_v2`), the best option (C) reached mAP50 0.629, against 0.614 for the current `best.pt`. The 95 % confidence interval of the gain includes zero, so the improvement is not demonstrated. **It was not deployed**; `best.pt` is unchanged. (The 0.614 baseline is on `test_clean_v2` and differs from the 0.620 above, which is on the original test-clean set.)

## 6. Interpretation and limitations

- **NoVest is the weakest class** (AP50 0.410, precision 0.345 at threshold 0.25). Expect missed and false "missing vest" incidents.
- Recall of about 0.72 at the detector level means roughly a quarter of labelled NoHelmet/NoVest instances in the test set are not detected at all. More are lost because the rules require confidence ≥ 0.5.
- Label quality is only partly verified; suspected incomplete labels remain.
- Results come from one public dataset and a few sample videos. Performance on other cameras, sites, lighting and distances is unknown.
- All incidents therefore require human review.

## 7. Sources

All paths are relative to the project folder.

| Result | Source |
|---|---|
| Test split | `runs/M5/baseline_eval_20261203_174822/M5_BASELINE_REPORT.md` |
| Validation split | `runs/PPE/step3_evaluation/review_20261118_01/SUMMARY.md`, `evaluation.json` |
| Retraining | `runs/M6/m6_4_common_20261204_183958/M6_4_REPORT.md` |
| M9 demo | `runs/M9/m9_execution_report.md` |
| M10 and software tests | `runs/M10/m10_duplicate_grouping_report.md` |
| Dataset and training settings | project `README.md`; `dataset/processed/PPE/data_balanced.yaml`; the training run's `args.yaml` (`runs/detect/runs/PPE/balanced_30_epochs/`, in the outer folder) |
