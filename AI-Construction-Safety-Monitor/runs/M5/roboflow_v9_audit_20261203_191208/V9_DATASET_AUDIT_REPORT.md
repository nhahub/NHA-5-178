# Roboflow PPE v9: dataset audit

**Date:** 2026-12-03 · **Scope:** audit only. No integration, training or inference. · **Recommendation:** **ACCEPT WITH CONDITIONS** as a *supplementary training source*. **Not acceptable as a drop-in replacement** for the current dataset or benchmark (§9).

Everything is in `runs/M5/roboflow_v9_audit_20261203_191208/`. The archive was extracted to `extracted/`; the numbers come from `scripts/audit_v9.py`, which wrote `audit_results.json`, `contact_sheets/` and `suspect_*.csv`. "Visual check" below means a provisional visual inspection of the contact sheets. Those are **observations, not verified annotation errors**.

## 1. Archive and dataset integrity

| Check | Result |
|---|---|
| Archive SHA256 | `7585ceae509a48033275b53723efea4a5615cbc3a09ad2c212e1b5211e219e44` (392 MB) |
| ZIP CRC test (all 12,994 entries) | **pass** |
| Unsafe paths, links, encryption, duplicate names | **none** (maximum compression ratio 4.1) |
| Extracted | 12,985 files, 372 MB, into a new isolated folder |
| Structure | `data.yaml`, two readme files, and `train`, `valid`, `test` each with `images/` and `labels/` |
| Image ↔ label pairing | **exact**: no orphan labels, no images without a label file |
| Images decodable (OpenCV) | 6,491 / 6,491. All are **640×640** |
| Label rows | 26,898, **all 5-field YOLO detection rows** (no polygons) |
| Class IDs in range 0–4 | all valid |
| Coordinates normalised to [0, 1], positive sizes, boxes inside the image | all valid |
| Empty label files / background images | 0 |
| Minor anomalies | 1 box under 3 px; 7 near-identical duplicate boxes of the same class (IoU > 0.9); 3 helmet / no-helmet boxes overlapping at IoU > 0.6 (contradictory) |

**Structural verdict: excellent.** The export is clean and machine-valid.

**Caution:** Roboflow lists only auto-orientation as preprocessing, yet every image is exactly 640×640. Images with other aspect ratios were therefore **stretched to a square**. Duplicates of our own photos confirm this visually: they appear squashed. Box geometry and image appearance are distorted compared with native images, and the originals can't be recovered from this export.

## 2. Configuration and splits

```
nc: 5    names: ['helmet', 'no helmet', 'no-vest', 'person', 'vest']
train: ../train/images   val: ../valid/images   test: ../test/images
```

| Split | Images | Label rows | Boxes per image (mean / max) |
|---|---:|---:|---:|
| train | 4,570 (70.4%) | 19,180 | 4.20 / 43 |
| valid | 1,036 (16.0%) | 4,166 | 4.02 / 34 |
| test | 885 (13.6%) | 3,552 | 4.01 / 35 |
| **total** | **6,491** | **26,898** | 4.14 / 43 |

## 3. Class distribution

| Class (v9 ID) | train | valid | test | Total instances | Images containing it | Our current dataset* |
|---|---:|---:|---:|---:|---:|---:|
| helmet (0) | 11,653 | 2,588 | 2,252 | **16,493** | 5,343 | Helmet 2,421 |
| no helmet (1) | 1,457 | 317 | 213 | **1,987** | 600 | NoHelmet 1,174 |
| no-vest (2) | 2,572 | 504 | 434 | **3,510** | 844 | NoVest 1,058 |
| person (3) | 1,634 | 317 | 301 | **2,252** | 701 | – |
| vest (4) | 1,864 | 440 | 352 | **2,656** | 1,199 | Vest 1,385 |

\*Current train, valid and test combined (2,286 images).

- **Strong imbalance:** helmet to no-helmet is **8.3 : 1** (2.1 : 1 in our current data). No-helmet appears in only 600 images and no-vest in 844.
- **Small objects:** 56% of helmet boxes and 73% of no-helmet boxes cover less than 1% of the 640×640 image. The 5th-percentile long side is 33 px.

**Annotation scope per image** (which body regions are labelled):

| Scope | Images | Share |
|---|---:|---:|
| head only | 4,140 | **64%** |
| torso only | 1,124 | 17% |
| head + torso | 526 | 8% |
| with `person` boxes (any) | 701 | 11% |

## 4. Annotation quality

### Conventions observed (visual check of 20 random instances per class)
- **helmet / no helmet:** whole-head boxes including the face. This matches our current convention. Back views are labelled no helmet.
- **no-vest:** torso boxes on ordinary clothing, matching ours. A few boxes cover the whole body.
- **vest:** looser than our approved policy. It includes:
  - **vests that are not worn**: laid flat, or folded on factory machinery (`Photin*`, `Twalv*`)
  - **hi-vis jackets** (`TsirinOne*`)

  Under our policy (D2/D3) these would be `not_applicable` or `uncertain`.
- **person:** full-body boxes, but present in only 11% of images.
- **Non-site and non-worker scenes:** children in vests at a community event, flyers, studio stock photos.
- **Upstream augmentation baked into the source images:** the `r###` family (228 images) contains **four-image collages with black cut-out squares**, and some images have rotated white borders. The export applied "no augmentation", but some sources were already augmented.

### Automated completeness heuristics (suspicion only, not verified errors)
Using the `person` boxes where they exist:

| Heuristic | Count |
|---|---|
| person with **no torso label** (vest / no-vest) in the 15–80% band of the box | **1,122 / 2,252 (50%)**; 1,005 of these people cover ≥ 1% of the image |
| person with **no head label** in the top 40% | 201 / 2,252 (9%) |
| head label outside every person box, in images that have person boxes | 98 |
| torso label outside every person box | 22 |
| images with PPE labels but **no person box** | 5,790 / 6,491 (89%) |

**Visual check of 20 random "person without torso label" cases** (`contact_sheets/suspect_person_without_torso_label.jpg`): most torsos look clearly visible, either ordinary workwear (which would be no-vest) or worn vests (e.g. `valid/000456`: two people in hi-vis vests with no vest label).

**Visual check of 16 random train images:** many visible torsos and some visible people are unlabelled.

This is **the same partial-scope pattern found in our current dataset** (M5 Phase 2), and it is more pronounced here: 64% of images are head-only. **These are unverified suspicions.** Confirming them needs the Phase 2 human-review protocol.

**Implications:**
- `person` is **not exhaustively labelled**, so it can't serve as a person detector's ground truth or as a complete association benchmark.
- Its 701 images could help **start** an association benchmark, after review.

## 5. Duplicates and leakage

### Inside v9
| Finding | Count |
|---|---|
| Exact duplicate groups (SHA256) | 5 (2 across splits) |
| Roboflow source stems appearing in more than one split | **200** |
| Near-duplicate pairs (pHash ≤ 8 and dHash ≤ 12) / strict (≤ 4 and ≤ 6) | 4,598 / 2,189 |
| Near-duplicate groups / groups spanning splits | 338 / **182** |
| **test** images with a near-duplicate in train | **132 / 885 (14.9%)** |
| **valid** images with a near-duplicate in train | **136 / 1,036 (13.1%)** |
| test images with a near-duplicate in valid | 66 |
| Video-frame images (`*-mp4-frame-*`), at least 3 clips | 181: 135 train, 23 valid, 23 test, so **consecutive frames are spread across splits** |

**Visual check of 8 random cross-split groups** (`contact_sheets/near_duplicates_cross_split.jpg`): all 8 are the same photo, or consecutive video frames such as `construction-work-mp4-frame-3` (test) and `frame-4` (train).

**The shipped valid and test splits are not independent of train.**

### Against our current dataset (`dataset/processed/PPE`)
| Finding | Count |
|---|---|
| Exact SHA256 matches | 0 (the v9 copies are re-encoded and resized) |
| v9 images with a near-duplicate in our dataset | **107** (111 pairs) |
| Pairs by split | v9 train → our train 58, **our test 11**, our valid 5. v9 valid → our train 12, **our test 4**, our valid 3. v9 test → our train 14, **our test 3**, our valid 1 |

**Visual check of 8 random pairs** (`contact_sheets/overlap_with_old_dataset.jpg`): all 8 are the same photo, including one from our old test split (00794). The v9 versions are squashed.

Consequences:
- **Training on v9 as shipped would contaminate our current test-clean benchmark:** at least 18 v9 images near-duplicate our test split, 11 of them in v9 train.
- The pHash thresholds miss heavily cropped or recoloured copies, so the real overlap may be larger. Matches on file stems (104) are weak evidence on their own, because numeric names repeat by chance across sources.

## 6. License and attribution
- **CC BY 4.0,** stated in `README.dataset.txt` and `data.yaml`. The creator is listed as a Roboflow user (workspace `yolo-lcvp8`, project `ppe-i5d8n`, version 9).
- `ATTRIBUTION.md` records everything needed for credit. The original readme files are kept unmodified in `extracted/`.
- **Open risk:** many images carry stock-photo or news watermarks. The uploader's right to relicense them has not been verified. Get this checked before any redistribution or commercial use.

## 7. Compatibility with the current four-class pipeline (no pipeline change made)

| v9 | ID | → Pipeline (`PPE_CLASS_NAMES`) | ID |
|---|---:|---|---:|
| helmet | 0 | Helmet | 0 |
| no helmet | 1 | NoHelmet | 1 |
| no-vest | 2 | NoVest | 2 |
| **person** | **3** | *(no PPE class; the pipeline uses a separate COCO person detector)* | drop, or keep separately |
| vest | **4** | Vest | **3** |

- **Format:** YOLO detection with normalised `cls cx cy w h`. Compatible.
- **Mapping:** IDs 0–2 match by meaning, but **vest is 4, not 3**, and `person` (3) has no counterpart. The labels **must be remapped** (4→3, drop or separate 3) before any use. Training on the YAML as-is would produce a 5-class model whose class 3 means "person", **silently breaking** `PPE_CLASS_NAMES`, association and the safety rules.
- **Class names differ in spelling and case** (`no helmet`, `no-vest`), so any name-based lookup must map them explicitly.
- **Box conventions:** head and torso boxes broadly match ours. The vest semantics differ (unworn vests, hi-vis jackets).
- **Image domain:** v9 is squashed 640×640, while the pipeline letterboxes native-aspect images at imgsz 320. The geometric mismatch and the high share of small objects at 320 are risks to measure, not assume away.

## 8. Risks and limitations
1. **Split leakage:** the shipped valid and test sets are 13–15% contaminated by train, plus video frames across splits. Metrics on them would be optimistic.
2. **Cross-dataset leakage:** at least 107 images overlap our current data, at least 18 of them our test split.
3. **Incomplete, partial-scope annotation:** 64% of images are head-only, and 50% of person boxes lack a torso label. This is suspected and not verified. Training on it can teach the model to stay silent on visible torsos, which is the failure mode M5 Phase 1–2 is investigating.
4. **Label-policy differences:** unworn vests, hi-vis jackets as vest, collages and cut-outs, non-site scenes.
5. **Square resampling** distorts aspect ratio; the originals aren't available.
6. **Class imbalance:** no-helmet is rare compared with helmet (8.3 : 1).
7. **Licence provenance** of the upstream images is unverified.
8. **Limits of this audit:**
   - Near-duplicate detection uses global perceptual hashes. It misses crops and partial overlaps and can't prove independence.
   - The completeness heuristics only work where `person` boxes exist (11% of images).
   - All visual observations are provisional, made from samples. Nothing has been human-verified.

## 9. Recommendation: **ACCEPT WITH CONDITIONS** (as supplementary training data only)

v9 is structurally sound, licensed CC BY 4.0, about 2.8 times larger than the current dataset, and has 3.3 times more NoVest instances. But it **does not fix** the current dataset's main weakness: incomplete, partial-scope annotation. Its own splits also leak.

**Conditions before any integration** (each requires approval):
1. **Don't use v9's shipped splits.** Re-split by group, keeping near-duplicate clusters, Roboflow source stems and each video together.
2. **Exclude every v9 image that near-duplicates our current valid or test-clean,** or else rebuild the benchmark. Our test-clean remains the only evaluation set until a new independent holdout is agreed.
3. **Remap the classes in a separate derived copy:** 0→0, 1→1, 2→2, 4→3, with person (3) removed from detector labels and kept separately for a possible association benchmark. Never edit `extracted/` or the archive.
4. **Run the M5 Phase 2 review protocol on a seeded v9 sample** (head and torso completeness, policy cases) before training on it. Decide D1 (scope standard) first, because it decides whether head-only images need extra annotation or special handling.
5. **Decide the policy for out-of-policy content:** unworn vests, hi-vis jackets, collage and cut-out images (`r###`), non-site scenes. Include, relabel or exclude.
6. **Licence:** keep the attribution and confirm the provenance of the watermarked images before redistributing.
7. **Measure the benefit, don't assume it:** any model trained with v9 must be compared with the current `best.pt` on the same frozen, leakage-free benchmark, at the production imgsz.

**Not acceptable as a drop-in replacement:** neither its test split nor its labels are independent or complete enough to serve as the project's benchmark.

## 10. Integrity of protected project assets
- **Before/after manifest (8,608 files) is identical.** It covers:
  - the current dataset (images, labels, YAMLs, splits)
  - the `best.pt`, `best_416.pt` and `yolov8n.pt` checkpoints
  - the source ZIP
  - the M5 Phase 1 folder and the Stage A/B review package
  - `runs/evidence`, `runs/uploads` and `runs/test_env`
- **Databases:** `safety_monitor` and `safety_monitor_test` CHECKSUM TABLE values are identical before and after. Only read-only queries were run.
- **Environment:** no packages installed (still 52). PyYAML is absent, so `data.yaml` was parsed with a small built-in reader. No Python cache files written. Services untouched (backend and Vite still running).
- **No model inference, no training, no integration.**

## Files created
`runs/M5/roboflow_v9_audit_20261203_191208/`:
- `extracted/` (12,985 files, unmodified archive contents)
- `scripts/audit_v9.py`
- `audit_results.json`
- `contact_sheets/` with 12 sheets:
  - random images: `random_train`, `random_valid`, `random_test`
  - five class sheets
  - two suspicion sheets
  - `near_duplicates_cross_split`
  - `overlap_with_old_dataset`
- `suspect_person_without_head_label.csv` and `suspect_person_without_torso_label.csv`
- `ATTRIBUTION.md`
- `V9_DATASET_AUDIT_REPORT.md`
