# M6.3 build: derived dataset `ppe_m6_v1` and the `best.pt` baseline

**Date:** 2026-12-04 · **Approval:** P1–P7 (M6_3_REPORT.md §8) · **Status:** **built and verified.** No training was run and M6.4 was not started.

## Summary
- **Built:** `dataset/derived/ppe_m6_v1/`, with 8,415 image/label pairs (625 MB):
  - `train/`: 7,762, the union of all three options
  - `valid/` (valid_v2): 326
  - `test_clean_v2/`: 327, **frozen**
- **Three training options share the same holdouts:** list files in `lists/` and `data_A/B/C.yaml`, all with absolute paths.
- **Copying was byte-for-byte:** every image and every label of our own data is identical to its source by SHA256. Only V9 labels were rewritten, to remap the classes and drop `person`.
- **Post-build leakage: zero.** Between train and both holdouts, and between the holdouts, there is no link at any level: exact SHA256, standard, loose, mirrored (both flip directions) or video sequence.
- **Baseline:** `best.pt` at 320 on `test_clean_v2` scores **mAP50 0.614** (95% CI 0.583–0.659) and **mAP50-95 0.424**. This replaces 0.620 / 0.429 on the old test-clean as the reference for M6.4.
- **The originals are unchanged:**
  - the original dataset (`072ca68f…`) and the 21,616-file protected manifest (V9 extraction, ZIPs, checkpoints) are identical
  - production `.venv` and the checkpoints are identical
  - `.gitignore` is untouched, and the services were not restarted

## 1. What was built
```
dataset/derived/ppe_m6_v1/
  train/images, train/labels        7,762 pairs (our train 1,600 + 17 moved from valid + V9 6,145)
  valid/images, valid/labels        326   (valid_v2)
  test_clean_v2/images, labels      327   (FROZEN: final comparison only)
  lists/train_A.txt, train_B.txt, train_C.txt
  data_A.yaml, data_B.yaml, data_C.yaml   (absolute paths, generated; val = valid_v2, test = test_clean_v2)
  manifests/files_sha256.csv        8,415 rows: source + destination SHA256 for every image and label
  manifests/exclusions.csv          379 rows: every excluded image with its reason and evidence
  README.md
```
- **File naming:**
  - Our files keep their original names.
  - V9 files are prefixed `v9-<v9split>__` so their origin is visible and names can't collide. Collisions were checked: none.
- **No `labels.cache` was copied.** Ultralytics will create caches inside the derived folder on first use. All three options share one `train/labels.cache`, which is rebuilt automatically when switching options. That costs a short re-scan, not correctness.

### How each approved item was applied
| # | Approved | Applied |
|---|---|---|
| 1 | Separate copy at `dataset/derived/ppe_m6_v1/` (P1) | yes; `shutil.copy2` from `train`, `valid` and `test`, never from `train_balanced` |
| 2 | Remove the 7 mirrored-leakage test images | yes → **test_clean_v2 = 327** (334 − 7) |
| 2 | Remove the 17 valid leakage-evidence images from the holdout | yes → **valid_v2 = 326**. Following the plan (§8 step 2), they were moved into `train` as training-only material; they are included in all options |
| 3 | V9: exclude 30 (holdout overlap) + 86 (train duplicates) + 230 (collages) | yes; the counts were asserted against the M6.3 audit lists → **V9 keep = 6,145** |
| 3 | Remap V9 classes and drop `person`, in the copy only | yes; 0→0, 1→1, 2→2, 4→3, with coordinates kept verbatim. **2,205 `person` rows dropped**; no image became empty |
| 4 | Options A, B and C with shared holdouts | yes (§2) |
| 5 | No `train_balanced`, no offline flips | yes; augmentation is left to the M6.4 training configuration |
| 6 | Keep V9 vest annotations and document them as label noise | yes (§5 and the derived `README.md`) |
| 7 | Source and destination SHA256 manifests, and exclusion lists | yes; `manifests/files_sha256.csv` and `manifests/exclusions.csv` |
| 8 | Verify pairing, labels, class counts and leakage | yes (§3) |
| 9 | Re-score `best.pt` at 320 on `test_clean_v2` with the M6.1 harness | yes (§4) |

**Images not used anywhere (16):**
- 9 rooftop test frames, already outside test-clean
- 7 mirrored-twin test images

They aren't in train because each has a twin or neighbour that is already in train or was removed. The rows are in `exclusions.csv`.

## 2. Training options: actual class counts (from the built files)
| Set | Images | Helmet | NoHelmet | NoVest | Vest | Instances | Helmet : NoHelmet | Labelled head + torso |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **A**: our train (+17) | 1,617 | 1,749 | 858 | 781 | 983 | 4,371 | 2.0 | 672 (42%) |
| **B**: A + all V9 keep | 7,762 | 17,898 | 2,797 | 4,227 | 2,804 | 27,726 | **6.4** | 1,552 (20%) |
| **C**: A + V9 head + torso images (880) | 2,497 | 4,751 | 2,229 | 4,227 | 1,107 | 12,314 | 2.1 | 1,552 (62%) |
| valid_v2 | 326 | 281 | 154 | 141 | 207 | 783 | 1.8 | 113 |
| test_clean_v2 | 327 | 383 | 151 | 124 | 188 | 846 | 2.5 | 113 |

No image in any set is background-only.

**What the counts show**
- **B:** NoVest data grows 5.4 times and NoHelmet 3.3 times. But Helmet dominates (6.4 : 1), and 64% of the images are labelled for the head only.
- **C has a new imbalance, now measured:**
  - **Every** V9 NoVest instance is in an image that also has head labels, so C receives all 3,446 V9 NoVest boxes but only 124 V9 Vest boxes.
  - The result is **NoVest : Vest = 3.8 : 1**; A is 0.8 : 1.
  - The helmet ratio stays at A's level (2.1).
- **The 17 images moved from valid** change A by +11 Helmet, +12 NoHelmet, +7 NoVest and +16 Vest.

## 3. Post-build verification (re-read from disk, `verification/verification.json`)
| Check | Result |
|---|---|
| Manifest: every destination file re-hashed; every source re-hashed | **0 mismatches** over 8,415 rows. Images and our labels are byte-identical to their sources |
| Files on disk compared with the manifest | exact match: no unexpected and no missing files; no `*.cache` |
| Image/label pairing and decoding | 7,762 / 326 / 327 decoded; **0 missing labels, 0 orphan labels, 0 undecodable** |
| Label validity (5 fields, class IDs 0–3, coordinates in 0–1, positive size, inside the image) | **0 errors** |
| V9 remap re-derived independently from the source labels | 6,145 labels, **0 mismatches** |
| Option lists | every path exists in `train/images` with no duplicates; A ⊂ C ⊂ B = all of `train/` |
| Ultralytics loader (`get_img_files` and `img2label_paths`, read-only) | A 1,617 / B 7,762 / C 2,497 / val 326 / test 327, **every image resolves to its label**; the YAMLs parse with `names` 0–3 |
| Original `dataset/processed/PPE` tree hash | 8,179 files, `072ca68f…057b`, **identical to M6.3** |

**Leakage after the build** (thresholds as in the M6.3 audit; train = all of B, which contains A and C):

| Pair | Exact SHA256 | Standard (pHash ≤ 8, dHash ≤ 12) | Loose (≤ 12 / ≤ 18) | Mirrored, both directions | Video sequence |
|---|---:|---:|---:|---:|---:|
| train ↔ valid_v2 | 0 | 0 | 0 | 0 | 0 |
| train ↔ test_clean_v2 | 0 | 0 | 0 | 0 | 0 |
| valid_v2 ↔ test_clean_v2 | 0 | 0 | 0 | 0 | 0 |

The same check was run on the *plan* before anything was written (`plan/plan.json`), and also found zero.

**Soft warnings (kept as-is):** 11 in **7** V9 training images (corrected on 2026-12-04 during M6.4; an earlier version of this report said 4), all present in the V9 source:
- 7 duplicate same-class boxes
- 3 overlapping Helmet/NoHelmet boxes
- 1 box under 3 px

Editing labels was outside the approved scope; their effect on training is negligible.

## 4. Baseline: `best.pt` at imgsz 320 (`baseline/`)
- **Harness:** `scripts/m5_eval_copy.py`, byte-identical (SHA256 `c1bb0c2e…`).
- **Run settings:** CPU, production `.venv`, NMS settings as in M6.1.
- **Threshold protocol, as in M6.1:**
  - thresholds are selected on valid_v2 and applied unchanged to test_clean_v2
  - test_clean_v2 isn't used for any selection

| Set | Images | Instances | mAP50 | mAP50-95 | AP50 Helmet | NoHelmet | NoVest | Vest |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **test_clean_v2 (new reference)** | 327 | 846 | **0.6141** | **0.4240** | 0.653 | 0.575 | 0.396 | 0.833 |
| valid_v2 | 326 | 783 | 0.6664 | 0.4538 | 0.619 | 0.714 | 0.502 | 0.831 |
| old test-clean, re-scored (sanity check) | 334 | 858 | 0.6202 | 0.4290 | 0.649 | 0.590 | 0.410 | 0.832 |
| the 7 removed mirrored-twin images only | 7 | 12 | 0.945 | 0.705 | n/a | 0.995 | 0.995 | 0.846 |

- **Harness reproducibility:** the re-scored old test-clean is **identical to M6.1** (0.6202 / 0.4290).
- **Uncertainty:** bootstrap 95% CI on test_clean_v2 (2,000 image resamples, seed 20261204): mAP50 **0.583–0.659**, mAP50-95 **0.402–0.459**. An M6.4 model needs a paired bootstrap against this baseline before any claim of improvement.
- **Effect of the mirrored leakage, now measured:** the 7 removed images scored **0.945**, against 0.614 for the rest. Removing them lowers test-clean mAP50 by **0.006** (0.620 → 0.614), with NoHelmet −0.015 and NoVest −0.015. So the old score was only slightly optimistic, as M6.3 expected.

**Operating-point results on test_clean_v2** (production-style NMS, IoU 0.50, all classes micro-averaged):

| Thresholds | Precision | Recall | F1 |
|---|---:|---:|---:|
| Uniform 0.25 (production) | 0.509 | 0.778 | 0.615 |
| Per class, max-F1 on valid_v2 (Helmet 0.37, NoHelmet 0.44, NoVest 0.31, Vest 0.31) | 0.569 | 0.690 | 0.624 |
| Per class, max-F2 on valid_v2 (Helmet 0.17, NoHelmet 0.19, NoVest 0.08, Vest 0.26) | 0.441 | 0.840 | 0.578 |

The valid_v2 thresholds are close to the M6.1 ones; only Helmet's F1 threshold moved, from 0.32 to 0.37. These are reference numbers. **No production threshold was changed.**

## 5. Known limitations
1. **V9 vest semantics (P7):** V9 `vest` boxes include unworn vests and hi-vis jackets. This is known label noise, and it mostly affects B (Vest 2,804, of which 1,821 come from V9).
2. **Near-duplicate detection is hash-based.** It catches re-encodes, rescales, squashes and mirror images. It can miss heavy crops, rotations or different shots of the same scene. The loose level was used to reduce this risk, but it can't be ruled out entirely.
3. **The 7-image subset metric is noisy** (12 instances). It confirms the direction and size of the leakage effect, not a precise value.
4. **test_clean_v2 is cleaner, not pristine:**
   - Phase 1 showed the old test split had been scored by an unidentified checkpoint.
   - Holdout labels have not been re-reviewed by a human; the Phase 2 annotation review is still open.
5. **V9 squashed images:** V9 images are 640×640 squashed versions of their source photos, so their aspect ratio differs from our data. This is not corrected, by design.
6. **A verifier bug, fixed:**
   - The first verification run stopped on an assertion. My verifier split the list files on whitespace, and the paths contain a space ("My Files"). Ultralytics splits by line.
   - The fix was to the verifier only. The build output was not changed or rebuilt.
   - Log of the failed run: `verify_log_attempt1_verifier_bug.txt`.

## 6. Integrity (before and after the build)
| Check | Before | After |
|---|---|---|
| Original dataset tree (`dataset/processed/PPE`, 8,179 files) | `072ca68f…057b` | **identical** |
| Protected manifest (21,616 files: original dataset, V9 extraction and audit, both ZIPs, checkpoints, M5 outputs, evidence and uploads) | `417204f8…b470` | **identical** |
| `best.pt` / `best_416.pt` | `949868ad…3f23` / `40ec20e9…4e63` | **identical** |
| Production `.venv` (`pip freeze`) | `fac43e35…` | **identical** |
| Read-only manifest around the baseline run (derived folder, original test and valid, `best.pt`; 18,214 files) | `53bb1d18…` | **identical** (inference wrote nothing) |
| Caches in the derived folder | none | none |
| Files changed outside `runs/M6/m6_3_build_…` and `dataset/derived/` | none | **none** (project-wide scan, `integrity_after.txt`); 0 entries in `dataset/processed` newer than the build start; `%APPDATA%\Ultralytics` unchanged (files dated 2026-12-02 and 2026-12-03) |
| `.gitignore` | not modified | not modified (`dataset/` already ignored, so `dataset/derived/` is ignored too) |
| Backend :8000 / Vite :5173 | running | **HTTP 200 / 200**, not restarted |

## Files (`runs/M6/m6_3_build_20261204_181218/`)
- **Scripts (`scripts/`):**
  - `build_ppe_m6_v1.py`, with three modes: plan, build and verify
  - `m6_3_baseline.py`
  - `m5_eval_copy.py`, the harness, byte-identical
  - `protect_manifest.py`
- **Plan (`plan/`):** `plan.json`, `planned_files.csv`, `planned_exclusions.csv` and `planned_residual_leakage.csv` (empty).
- **Verification (`verification/`):** `verification.json` and `residual_leakage.csv` (empty).
- **Baseline (`baseline/`):** `baseline_metrics.json` and `baseline_summary.csv`.
- **Logs and integrity records:**
  - logs: `plan_log.txt`, `build_log.txt`, `build_record.json`, `verify_log.txt`, `verify_log_attempt1_verifier_bug.txt`, `baseline_log.txt`
  - integrity: `integrity_after.txt` and the `*_before.txt` / `*_after.txt` pairs

**Commands** (from the project root, production `.venv`, `YOLO_AUTOINSTALL=false`, `python -B -I`):
```
build_ppe_m6_v1.py plan   . runs/M6/m6_3_build_20261204_181218
build_ppe_m6_v1.py build  . runs/M6/m6_3_build_20261204_181218
build_ppe_m6_v1.py verify . runs/M6/m6_3_build_20261204_181218
m6_3_baseline.py          . runs/M6/m6_3_build_20261204_181218
```

**Next step (needs your approval):** M6.4, training options A, B and C on this dataset. The AMP-check download decision from M6.2 is still open.
