# M7: Worker-crop PPE detection (read-only investigation and isolated experiment)

Date: 2026-12-05. Nothing in the application was changed: no source, tests, weights, settings, datasets, labels, YAML, database or services. The experiment is a set of scripts in `runs/M7/worker_crop_20261205/`. They load the production pipeline read-only and write only into that folder.

## Recommendation: **FURTHER INVESTIGATE** (not ready for an isolated prototype in the app)

**Against the labelled PPE boxes, crop detection is measurably *worse*.**
- On the test set, every crop variant has significantly lower per-class F1 than the current full-image method. All 95% confidence intervals are below zero; for example, mean F1 is −0.087 for 10%-padded crops.
- Mean AP50 is lower for every crop-only variant (−0.044 to −0.091).
- Crops find more violations, but they raise false positives sharply: NoVest 178 → 388 and NoHelmet 91 → 228. The increase also happens on people who *are* labelled, so missing annotations don't explain it.
- Crops also miss some helmets on large, clear workers that the full image finds.

**At the level of each worker's Helmet/Vest status, against statuses derived from the labels, there is a real but conditional gain.**
- The **hybrid** method (full-image detections **plus** 10%-padded crops) gets more worker statuses right: +10.1 percentage points, 95% CI +6.6 to +13.6.
- Its wrong decisions do not increase, and violation recall rises by about 22 points.
- Crops alone (C10) give a smaller, not significant gain (+3.7 points, CI −0.6 to +8.2).
- The gain comes only from **isolated** workers. Workers at the image border or overlapping others get slightly worse.
- The derived worker labels are an approximation (section 5). The method also makes about 200 additional decisions on workers the labels say nothing about, and those cannot be verified.

**Cost:** about 2× CPU time per image, growing with the number of workers (3.3× at 8+ workers).

**What would settle it:** person-level ground truth (a human-labelled Helmet/Vest status per worker, including small and distant workers), and a decision on the false-alarm trade-off. Details are in section 10.

---

## 1. Current pipeline (inspected, unchanged)

| Step | File and function | Behaviour |
|---|---|---|
| Model loading | `src/pipeline/ppe_pipeline.py` `build_pipeline`, `load_ppe_model`, `InferenceSettings` | `best.pt` (SHA-256 `949868ad…3f23`), class map {0 Helmet, 1 NoHelmet, 2 NoVest, 3 Vest} verified at load. `yolov8n.pt` (`f59b3d83…`) is the person model. CPU. |
| Person detection | `src/person_detection/person_detector.py` `PersonDetector.detect` | Ultralytics `predict` with classes=[person], conf 0.25, imgsz 640. Boxes are in original-image xyxy pixels; `person_id` = 1..n. |
| PPE detection | `PPEPipeline.detect_ppe` | `predict(source=full image, imgsz=320, conf=0.25)`; NMS IoU 0.7 (Ultralytics default), class-wise, max_det 300. Boxes in original-image pixels. |
| Resizing / letterbox | Ultralytics `LetterBox` (inside `predict`) | The whole image is scaled so its long side is 320 px (rect mode, minimal padding, upscaling allowed). BGR → RGB, /255. Boxes are rescaled to the original image. |
| Association | `src/monitoring/association.py` `associate_ppe`, `region_for_person`, `overlap_fraction` | **Helmet region:** the top 40% of the person box. **Vest region:** 20–80% of its height, full width. A PPE box is a candidate for a person if ≥ 60% of its area lies in that person's region. If two candidates are within 0.15 of each other, the detection is ambiguous and assigned to nobody (all competitors get an explanation). A status is decided only from associated evidence with confidence ≥ 0.5 and no explanation; otherwise it is UNKNOWN. |
| Incident rules | `src/safety_rules/ppe_rules.py` `PPERules.process` (images), `evaluate_report` (video) | An incident requires MISSING with negative evidence ≥ 0.5 and no conflicting positive evidence. |
| Orchestration | `PPEPipeline.analyze`; `src/api/main.py` `analyze_image`, `analyze_video_frame` | Person → PPE → association, then the rules. |

## 2. Crop-based architecture (as tested)

1. Detect people with the **existing** `PersonDetector.detect`, unchanged.
2. For each person, cut a crop from the **original-resolution** image: the person box plus padding *p* × box width on each side and *p* × box height top and bottom, clipped to the image.
3. Run the **existing** PPE model on the crop with the **same** settings (imgsz 320, NMS IoU 0.7, CPU). The crop is letterboxed to 320 px on its long side, so a person fills about 290 of 320 px vertically instead of their share of the whole image. Very small crops are upscaled, because Ultralytics upscales by default.
4. Map the boxes back: `x + crop_x1`, `y + crop_y1`.
5. **Merge** the detections from all crops with class-wise NMS at IoU 0.7. Overlapping workers' crops contain the same PPE, so duplicates are expected.
6. Pass the merged detections to the **unchanged** `associate_ppe`, with production thresholds and regions. The crop owner is *not* used for assignment; association stays spatial exactly as today.
7. The rules are unchanged. They are not re-run here because the dataset has no incidents. Worker statuses are what the rules consume.

**Variants:**

| ID | Method |
|---|---|
| **A** | Current production (full image) |
| **C0 / C10 / C25** | Full-person crops with 0%, 10% or 25% padding |
| **R10** | Region crops with 10% padding: a head crop (top 45% of the person box) kept only Helmet/NoHelmet; a torso crop (15–90%) kept only Vest/NoVest |
| **H10** | Hybrid: A's full-image detections ∪ C10 crop detections, merged with the same NMS |

**Design considerations, and what the data showed:**

| Consideration | Finding |
|---|---|
| Padding | 0% cuts helmets (Helmet recall 0.683 vs 0.780 for A). 25% recovers helmets (0.806) but adds the most false positives (Vest FP 85 → 156). 10% sits between. |
| Upper-body / torso crops (R10) | The worst variant: the lowest Helmet recall (0.632) and mAP50 (0.533). Narrow crops remove the context the model was trained with. |
| Boundary workers | Padding is clipped at the edges. Border workers got *worse* (correct 0.607 → 0.548). |
| Overlapping workers | A crop contains neighbours' PPE. 139 of 1,539 associated crop detections (9%) were assigned by the spatial association to a different worker than the crop's owner. Overlapping workers got slightly worse (0.481 → 0.447). |
| Duplicates | The cross-crop NMS (IoU 0.7) removes near-identical copies. Partial duplicates with lower overlap remain possible, and appear in the cross-worker examples. They were not quantified separately. |
| Partial / truncated person boxes | The crop inherits the truncation; nothing can be detected outside the person box. 19 of the labelled boxes that A finds lie outside every detected person. |
| Very small crops | Upscaled to 320 px. Workers below 40 px gain little: correct 0.08 → 0.16, but on only 25 labelled items. |
| Workers the person detector misses | Crops cannot see them. 852 of 884 test labels (96%) lie inside a detected person box with 10% padding; that is the crop methods' recall ceiling. The hybrid H10 keeps A's detections for the rest. |

## 3. Files and functions inspected

- `src/pipeline/ppe_pipeline.py`: `InferenceSettings`, `load_ppe_model`, `PPEPipeline.detect_ppe`, `PPEPipeline.analyze`, `build_pipeline`
- `src/person_detection/person_detector.py`: `PersonDetector.__init__`, `detect`
- `src/monitoring/association.py`: `PPE_TYPES`, `valid_box`, `region_for_person`, `overlap_fraction`, `associate_ppe`
- `src/safety_rules/ppe_rules.py`: `PPERules`, `evaluate_report`
- `src/api/main.py`: `get_pipeline`, `analyze_image`, `analyze_video_frame`
- `dataset/processed/PPE/data.yaml` and the `valid` / `test` images and labels (read only)
- `runs/M6/m6_1_eval_20261204_001933/summary.csv` (the earlier evaluation, used as a cross-check)

## 4. Experimental implementation

Everything is in `runs/M7/worker_crop_20261205/`.

| File | Purpose |
|---|---|
| `crop_eval.py` | Runs methods A, C0, C10, C25, R10 and H10 on a labelled split, computes all metrics, and writes `eval_<split>.json` |
| `table.py` | Prints the headline tables |
| `bootstrap.py` | Paired bootstrap confidence intervals, writes `bootstrap_test.json` |
| `failures.py` | Failure analysis and the visual panels in `examples/`, writes `failures_test_C10.json` |
| `fp_location.py` | Where false positives fall (labelled person, unlabelled person, outside every person) |
| `perf.py` | Cost per method, one process each, writes `perf_<method>.json` |
| `debug_identity.py` | Diagnostic for the identity check below |

**How it stays isolated.**
- It imports the production modules and calls `build_pipeline()` with its defaults; the weights are only read.
- It calls the production person detector and `associate_ppe` unchanged, and runs the PPE model with the production arguments.
- It writes no incidents and no database records (no database is configured), and changes no project files. The only new files are in `runs/M7/`.

**Correctness checks** (on the first 25 images of each split):
- The low-confidence run filtered at 0.25 equals production `detect_ppe` output on 25/25 images in both splits.
- Coordinate mapping: a "crop" that covers the whole image reproduces the full-image detections after the cross-crop NMS on 49 / 50 images. On the remaining image, the raw crop output was identical to A; the merge NMS removed a single confidence-0.0011 box whose IoU (0.704) sat at the 0.7 threshold. This is immaterial (diagnosed with `debug_identity.py`).
- The current method's per-class precision and recall at 0.25 on test reproduce the saved M6.1 evaluation exactly (e.g. Helmet 0.502 / 0.780), and the recomputed mAP50 (0.626) matches M6.1's production-NMS value (0.623) closely.

## 5. Dataset and evaluation method

**Data.** `dataset/processed/PPE`:
- `valid` (343 images, 829 labelled boxes) and `test` (343 images, 884 boxes)
- YOLO labels for Helmet / NoHelmet / NoVest / Vest
- Mixed sizes (199–201 distinct sizes; the most common is 640×640)

Test is the headline set. Valid was run identically to check the result is consistent: it is, with the same direction and similar magnitude for every finding. No labels were added or changed.

**Box-level metrics** (the standard and most defensible):
- Matching is per class, greedy by confidence, at IoU ≥ 0.5.
- P / R / F1 / FP / FN are at the production operating point (conf ≥ 0.25).
- AP50 and AP50-95 come from confidence ≥ 0.001 detections, using Ultralytics-style 101-point interpolation. These are valid as ranking metrics for every variant, because each produces one scored list per image.

**Worker-level metrics** (approximate).
- The dataset has no per-worker labels. A **derived** status was built for each detected worker by running the unchanged `associate_ppe` on the *labelled* boxes (confidence 1.0).
- Only worker × PPE-type items whose derived status is PRESENT or MISSING are scored (784 on test). UNKNOWN is **never counted as correct**.
- Limitations of the derived labels:
  - They use the same detector-made person boxes and region heuristic as the methods.
  - They depend on the dataset labelling every visible item. It doesn't always do so (section 8).
  - Decisions on items with no derived label ("decided without GT") are reported but cannot be scored.

**Height bins:** worker height in pixels **as the current model sees it** (person box height × 320 / the image's long side), in the bins <40, 40–60, 60–100 and >100 px.

**Significance:** a paired bootstrap over test images (2,000 resamples, seed 20261205), differences vs A, with 95% CIs.

## 6. Side-by-side metrics (test, 343 images, 884 labelled boxes, 1,575 detected workers)

### 6.1 Box level, per class (conf ≥ 0.25 for P / R / F1 / FP / FN)

| Method | Class | Precision | Recall | F1 | AP50 | AP50-95 | FP | FN |
|---|---|---|---|---|---|---|---|---|
| **A (current)** | Helmet | 0.502 | 0.780 | 0.611 | 0.649 | 0.455 | 303 | 86 |
| | NoHelmet | 0.567 | 0.735 | 0.640 | 0.596 | 0.426 | 91 | 43 |
| | NoVest | 0.357 | 0.728 | 0.479 | 0.427 | 0.286 | 178 | 37 |
| | Vest | 0.661 | 0.851 | 0.744 | 0.834 | 0.583 | 85 | 29 |
| **C10 (crops, 10%)** | Helmet | 0.461 | 0.729 | 0.565 | 0.569 | 0.400 | 333 | 106 |
| | NoHelmet | 0.372 | 0.833 | 0.514 | 0.610 | 0.440 | 228 | 27 |
| | NoVest | 0.236 | 0.882 | 0.373 | 0.415 | 0.284 | 388 | 16 |
| | Vest | 0.590 | 0.790 | 0.675 | 0.734 | 0.484 | 107 | 41 |
| **H10 (hybrid)** | Helmet | 0.433 | 0.847 | 0.573 | 0.625 | 0.439 | 433 | 60 |
| | NoHelmet | 0.368 | 0.883 | 0.519 | 0.624 | 0.452 | 246 | 19 |
| | NoVest | 0.229 | 0.919 | 0.366 | 0.427 | 0.294 | 422 | 11 |
| | Vest | 0.531 | 0.913 | 0.672 | 0.821 | 0.556 | 157 | 17 |

**Means over the 4 classes, all variants:**

| Method | Precision | Recall | F1 | mAP50 | mAP50-95 | Valid split: mAP50 / F1 |
|---|---|---|---|---|---|---|
| **A** | **0.522** | 0.773 | **0.619** | **0.626** | **0.438** | **0.672 / 0.633** |
| C0 | 0.423 | 0.765 | 0.526 | 0.571 | 0.387 | 0.571 / 0.539 |
| C10 | 0.415 | 0.809 | 0.532 | 0.582 | 0.402 | 0.585 / 0.529 |
| C25 | 0.385 | 0.843 | 0.518 | 0.566 | 0.392 | 0.603 / 0.522 |
| R10 | 0.408 | 0.748 | 0.509 | 0.533 | 0.352 | 0.546 / 0.516 |
| H10 | 0.390 | **0.890** | 0.532 | 0.624 | 0.435 | 0.629 / 0.528 |

**Paired bootstrap, difference vs A (test, 95% CI):**

| Method | mean F1 | mAP50 | NoHelmet F1 | NoVest F1 |
|---|---|---|---|---|
| C10 | −0.087 [−0.113, −0.061] | −0.044 [−0.078, −0.016] | −0.126 [−0.199, −0.055] | −0.107 [−0.149, −0.062] |
| C25 | −0.101 [−0.126, −0.075] | −0.060 [−0.090, −0.033] | −0.127 | −0.130 |
| R10 | −0.109 [−0.137, −0.082] | −0.091 [−0.132, −0.054] | −0.168 | −0.105 |
| H10 | −0.086 [−0.108, −0.063] | −0.004 [−0.032, +0.017] | −0.121 [−0.183, −0.057] | −0.113 [−0.152, −0.070] |

**Box-level conclusion:** recall of violations goes up (NoVest 0.73 → 0.88–0.92), but precision falls further. F1 drops significantly for every class and every variant, and the ranking quality (mAP50) is worse or, for H10, unchanged.

### 6.2 Worker level, against the derived statuses (test)

Each worker counts twice (helmet and vest). "Scored" means items with a derived label, and "correct" means the status equals it; UNKNOWN is never correct.

| Method | Decided / all items | Unknown | Correct (of 784 scored) | Wrong | Accuracy when decided | Violations found (derived MISSING = 269) | False "MISSING" | Decided on unscored items |
|---|---|---|---|---|---|---|---|---|
| **A** | 639 / 3,150 | 2,511 | 421 (**53.7%**) | 3 (0.4%) | 99.3% | 129 (48.0%) | 2 | 215 |
| C0 | 793 | 2,357 | 425 (54.2%) | 3 | 99.3% | 174 (64.7%) | 1 | 365 |
| C10 | 847 | 2,303 | 450 (57.4%) | 4 | 99.1% | 190 (70.6%) | 2 | 393 |
| C25 | 835 | 2,315 | 453 (57.8%) | 5 | 98.9% | 167 (62.1%) | 2 | 377 |
| R10 | 768 | 2,382 | 424 (54.1%) | 8 | 98.2% | 172 (63.9%) | 6 | 336 |
| **H10** | 932 | 2,218 | 500 (**63.8%**) | 3 (0.4%) | 99.4% | 188 (69.9%) | 2 | 429 |

Bootstrap, difference vs A (test):

| Method | Correct rate | Wrong rate | Violation recall |
|---|---|---|---|
| C10 | +3.7 pp [−0.6, +8.2] (not significant) | +0.1 pp [−0.4, +0.7] | +22.7 pp [+15.8, +29.0] |
| H10 | **+10.1 pp [+6.6, +13.6]** | 0.0 pp [−0.5, +0.5] | +21.9 pp [+15.4, +28.2] |

Valid agrees: A 56.5% correct → C10 59.8%, H10 65.5%; wrong rate 0.8% → 1.2%.

### 6.3 Worker level by worker height at the current model input (test)

Correct rate of scored items, with the item count in brackets:

| Height | Workers | A | C10 | C25 | H10 |
|---|---|---|---|---|---|
| < 40 px | 194 | 8% (2 / 25) | 16% (4) | 20% (5) | 16% (4) |
| 40–60 px | 151 | 11% (5 / 47) | 34% (16) | 51% (24) | 28% (13) |
| 60–100 px | 370 | 42% (62 / 148) | 57% (84) | 58% (86) | **66% (97)** |
| > 100 px | 860 | 62% (352 / 564) | 61% (346) | 60% (338) | **68% (386)** |

**Decided / Unknown by height** (A → C10, all 3,150 items):

| Height | Decided | Unknown |
|---|---|---|
| < 40 px | 3 → 12 | 385 → 376 |
| 40–60 px | 6 → 39 | 296 → 263 |
| 60–100 px | 95 → 169 | 645 → 571 |
| > 100 px | 535 → 627 | 1,185 → 1,093 |

**What the bins show:**
- Crops help most at 40–100 px, which is the target group, but the small bins are only 25–47 scored items.
- Above 100 px, crops alone gain nothing. The hybrid gains there by adding to A rather than replacing it.
- Below 40 px, nearly everything stays Unknown with every method.

## 7. Performance (CPU, production venv: torch 2.14.1+cpu, 7 threads)

Measured on 343 test images, each method in its own process after a 5-image warm-up. Times are end to end per image: person detection + PPE + merge + association.

| | A (current) | C10 | R10 |
|---|---|---|---|
| Mean / median / p95 ms per image | 49.7 / 47.0 / 69.1 | 92.7 / 78.4 / 182.1 | 162.6 / 132.3 / 376.2 |
| ms per worker | 10.8 | 20.2 | 35.4 |
| 1 worker | 53 ms | 54 ms | 65 ms |
| 2–3 workers | 49 ms | 68 ms | 105 ms |
| 4–7 workers | 48 ms | 100 ms | 180 ms |
| 8+ workers | 50 ms | **165 ms** | **338 ms** |
| CPU use (cores busy) | 5.8 | 5.6 | 5.8 |
| Peak working set after warm-up / at end | 452 / 637 MiB | 472 / 650 MiB | 488 / 657 MiB |

- **H10** was not timed separately. In the evaluation run it cost person detection + A + C10: about 123 ms per image, vs 59 ms for A in the same run (2.1×).
- **Cost scaling:** A's cost is flat in the number of workers. Crop cost is linear, at about 12 ms per extra worker for C10. On the 4K site video with 22 workers (M6), that would add roughly 0.25 s per analysed frame; this is an estimate, not measured.
- **Memory:** essentially unchanged.
- **GPU:** the machine has an RTX 5060 Laptop GPU, but the production venv has a CPU-only torch build, so no GPU figures were measured.

## 8. Failure analysis (test, C10 vs A at conf ≥ 0.25)

**Outcome per labelled box.**

| Outcome | Boxes |
|---|---|
| Found by both | 606 |
| Missed by both | 107 |
| **Found only by crops** | **88** (Helmet 26, NoHelmet 24, NoVest 26, Vest 12) |
| **Found only by A** | **83** (Helmet 46, Vest 24, NoHelmet 8, NoVest 5) |

Of the 83 found only by A, 19 lie outside every detected person, so a crop can't reach them. The other 64 are inside a person, but the crop missed them.

**False positives.** C10 has 1,056 vs A's 657:
- 492 coincide with an A false positive; **564 are crop-only**.
- Of the crop-only false positives:
  - 209 touch the crop edge (objects cut off by the crop)
  - 130 fall outside the owner's helmet or vest region (neighbours' items or background)

**Where the false positives fall:**

| | On a person with ≥ 1 labelled box | On a person with no labelled box at all | Outside every person |
|---|---|---|---|
| A | 342 | 298 | 17 |
| C10 | 545 (NoVest 233, NoHelmet 113) | 505 | 6 |
| H10 | 655 | 580 | 23 |

Some false positives on unlabelled people are probably correct but unannotated. The dataset does not label every person in crowd images (see example 04). Even so, false positives **on labelled people** rise by 59% (342 → 545), mostly NoVest and NoHelmet. So the precision loss is real, not a labelling artefact.

**Detections assigned to another worker.** 139 of 1,539 associated crop detections (9%) were assigned by the unchanged spatial association to a different worker than the crop they came from. This happens in overlapping groups.

**Coordinates are correct.**
- When both methods find the same labelled box, the boxes agree closely (IoU 0.899 between the A and C10 boxes).
- Their localisation is equal: mean IoU with the label is 0.855 for A and 0.851 for C10.
- The identity test reproduces A exactly (section 4).

**Partial and overlapping workers** (worker-level correct rate, A → C10):

| Group | Correct rate | Wrong rate |
|---|---|---|
| Touching the image border | 60.7% → 54.8% | — |
| Overlapping another worker (IoU > 0.1) | 48.1% → 44.7% | 0.5% → 1.0% |
| Isolated and inside the image | **53.7% → 64.9%** | 0.5% → 0.5% |

**Visual examples.** Each panel in `runs/M7/worker_crop_20261205/examples/` shows A on the left and C10 on the right. White boxes are labels, thin blue boxes are detected people, coloured boxes are detections, and red "FP" marks a false positive.

| File | What it shows |
|---|---|
| `01_B_only_tp_IMG_7278…png` | A night crowd: crops find small NoHelmet heads that A misses, and add false positives around them. |
| `02_B_only_tp_…`, `03_B_only_tp_…` | Further crop-only correct detections. |
| `04_B_only_fp_00611…png` | A crowd of students: crops put NoHelmet and NoVest on almost every head and torso. Most of those people have no labels at all, so these count as false positives even where they may be right. This is the case that makes precision uncertain for both methods. |
| `05_…`, `06_B_only_fp_…` | More crop-only false positives. |
| `07_A_only_tp_helmet_jacket_00136…png` | Four large, clearly visible workers. A finds all four helmets (weakly, 0.28–0.32); **C10 finds none**. The model, trained on whole scenes, loses context in a tight crop. |
| `08_A_only_tp_…` | Another A-only find. |
| `09_cross_worker_00981…png`, `10_cross_worker_00288…png` | Overlapping groups: crop detections land on neighbours and duplicate faces and helmets. |

## 9. Limitations and risks

- **The worker-level gain rests on derived labels.** Those labels reuse the detector's person boxes and the association heuristic, and they inherit the dataset's incomplete labelling. There are no person-level labels, so the 10-point H10 gain is an approximation, and about 200 extra decisions per split can't be verified at all.
- **Box-level labels are incomplete in crowd images,** which understates precision for both methods. The rise in false positives on *labelled* people shows the loss is real nonetheless.
- **Distribution shift:** the PPE model was trained on whole scenes. Crops change scale and context, which helps small isolated workers but hurts large ones (example 07), border workers and overlapping workers.
- **More false alarms:** NoVest false positives roughly double. In production, the association needs ≥ 0.5 confidence, which filters many of them (the worker-level wrong rate stays at 0.4–0.5%), but the risk shifts onto unverifiable decisions.
- **Cost grows with crowd size.** That affects video jobs with many workers (2 FPS × N workers × ~12 ms).
- **Domain:** the dataset is mostly web photos. Site cameras (the M6 videos) were not evaluated, because they have no labels.
- **Not tested:** imgsz other than 320 for crops; crop-specific confidence thresholds; using the crop owner in association; temporal behaviour in video; GPU.

## 10. Recommendation: **FURTHER INVESTIGATE**

- **Not APPROVE FOR ISOLATED PROTOTYPE.** At the box level, which is the only fully labelled measure, every crop variant is significantly worse in F1, and crops alone are also worse in mAP.
- **Not REJECT.** The hybrid H10 shows a significant worker-level gain (+10.1 pp correct, CI +6.6 to +13.6) with an unchanged wrong-decision rate, and a large gain in violation recall, concentrated where the current method fails: isolated workers at 40–100 px.

Suggested next steps, each needing approval:

1. **Create person-level ground truth.** Have a person label a Helmet/Vest status for every worker in 100–200 images, including small, distant, border and overlapping workers, plus frames from the site videos. This is the only way to verify whether the extra decisions are correct, and to measure false alarms per worker.
2. **Then re-test H10, and a variant of it** that uses crop detections only for workers below about 100 px at the model input. Large workers would keep A's results, which avoids the example-07 regressions and saves time. Also test whether a crop-specific confidence threshold restores precision.
3. **Decide the trade-off explicitly.** For a review tool, higher violation recall with more false alarms may be acceptable, but that is a product and safety decision.
4. **In parallel, consider the data route** (M6.4 retraining): add small-worker and crop-style examples to training. This addresses the same weakness without doubling inference cost.

**Integrity:**
- No production change. `best.pt` and `yolov8n.pt` hashes are unchanged.
- No database was used (none is configured for the scripts), and no incidents were written.
- All outputs are under `runs/M7/`.
