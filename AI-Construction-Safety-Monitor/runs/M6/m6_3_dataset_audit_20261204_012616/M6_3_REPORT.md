# M6.3: dataset audit and preparation plan (no dataset changes made)

**Date:** 2026-12-04 · **Scope:** a read-only audit of `dataset/processed/PPE`, plus a plan for a separate training-ready copy. No file was created, modified or moved in `dataset/`. No training was run.

**Summary**
- **The current dataset is structurally clean.** Every image decodes, every image has a label file, all labels are valid YOLO rows, and the classes match the pipeline exactly.
- **Its problems are in how it's used, not in the files:**
  - **Leakage into the holdouts is larger than Phase 1 found.** There are **7 more test-clean images** with a mirrored twin in another split, and **17 valid images** with duplicate or sequence evidence.
  - **`train_balanced` isn't a real balancing.** It is the 1,600 train images re-encoded plus 200 flipped copies, which Ultralytics' own flip augmentation already provides.
  - **Head objects are tiny at the production imgsz 320:** 20% of Helmet and NoHelmet boxes are under 16 px. That falls to about 4% at 640.
  - **The class balance is moderate (Helmet : NoHelmet = 2 : 1). Adding V9 as it stands would worsen it to about 6.4 : 1.**
- **The plan:** build one new copy (`dataset/derived/ppe_m6_v1/`) from manifests, with:
  - our train plus cleaned V9
  - leakage-free valid and test-clean holdouts
  - YOLO-native flip augmentation instead of `train_balanced`

  The detailed choices are listed as decisions in §8.

All artefacts are in `runs/M6/m6_3_dataset_audit_20261204_012616/`. "Visual check" means a provisional visual inspection of the contact sheets: these are observations, not verified annotation errors.

## 1. Inventory and integrity

| Split | Images | Label files | Instances | Decodable | Notes |
|---|---:|---:|---:|---|---|
| train | 1,600 | 1,600 | 4,325 | all | 675 distinct image sizes; 369 square |
| train_balanced | 1,800 | 1,800 | 4,995 | all | derived from train (§3) |
| valid | 343 | 343 | 829 | all | |
| test | 343 | 343 | 884 | all | test-clean = 334 images / 858 instances |

- **Label validation** (every row in every split): **0 problems.**
  - No orphan labels and no images without a label file.
  - No wrong field counts, invalid class IDs, out-of-range or non-finite coordinates, or zero sizes.
  - No boxes outside the image, and no boxes under 3 px.
  - No same-class duplicate boxes (IoU > 0.9), and no contradictory Helmet/NoHelmet or Vest/NoVest overlaps (IoU > 0.6).
- **Background images (no labels): 0** in every split.
- **Exact duplicate images (SHA256) within or across train, valid and test: 0.**
- **`split_groups.csv`:** consistent with the folders. 2,286 rows and 2,261 groups (21 with several images), with no split mismatches and no missing or unlisted images.
- **The `dataset/raw` export isn't on this machine,** so `split_dataset.py` can't be re-run. The current split is the only copy.
- **File hashes:** `file_manifest.csv` lists the SHA256, size and mtime of **all 8,179 files** under `dataset/processed/PPE`. Tree hash: `072ca68f…057b`.

| Configuration file | SHA256 |
|---|---|
| `data.yaml` | `1f3e9bb8…f36c` |
| `data_balanced.yaml` | `dd5ef9dc…e819` |
| `split_groups.csv` | `857437a1…fa13` |

## 2. Class distribution and imbalance

| Split | Helmet | NoHelmet | NoVest | Vest | Helmet : NoHelmet | Vest : NoVest | Images with NoHelmet / NoVest |
|---|---:|---:|---:|---:|---:|---:|---|
| train | 1,738 | 846 | 774 | 967 | 2.05 | 1.25 | 450 / 487 |
| valid | 292 | 166 | 148 | 223 | 1.76 | 1.51 | 92 / 90 |
| test-clean | 383 | 154 | 126 | 195 | 2.49 | 1.55 | 73 / 78 |

- **The imbalance is moderate:** the largest class is at most 3 times the smallest. It is *not* the main cause of the weak NoVest results; the label-scope problem below is (see M5 Phase 2).
- **Annotation scope per image in train:**
  - head and torso both labelled: 658 (41%)
  - head only: 620 (39%)
  - torso only: 322 (20%)

  On the head-only and torso-only images, the other body region is unlabelled even where it is visible. This is the partial-scope pattern found in M5 Phase 2: a strong hypothesis, not yet verified by human review.

## 3. `train_balanced` (what `data_balanced.yaml`, and therefore `best.pt`, trained on)
Verified against `src/data_preparation/balance_dataset.py`:
- **1,600 images are copies of `train` with identical labels,** but **none is byte-identical.** The script re-saved every image through `cv2.imwrite`, which recompresses the JPEG. In a 50-image sample the mean absolute pixel difference is 0.09–1.19, with a median of 0.41.
- **200 images are horizontal flips** of train images containing NoHelmet or NoVest. All 200 flipped label sets match their source exactly.
  - Each source image is **also** in the set, so these 200 images (12.5% of train) are effectively counted twice.
  - The flips added NoHelmet 239, NoVest 214, Helmet 171 and Vest 46. Helmet : NoHelmet moves only from 2.05 to 1.76.
- **Ultralytics already flips images randomly at training time** (`fliplr=0.5`). The offline flips therefore add **no new visual information,** only extra weight on 200 images.

**Recommendation:** don't use `train_balanced` in the new copy. Use the original `train` files, which haven't been recompressed. If class re-weighting is wanted, do it explicitly and measure it in M6.4.

## 4. Small objects and image size

Share of boxes whose long side is **under 16 px after resizing to the training/inference size** (train / test-clean):

| Class | median native long side | imgsz 320 | imgsz 416 | imgsz 640 |
|---|---:|---:|---:|---:|
| Helmet | 63 px | **20.4% / 17.0%** | 11.4% / 10.2% | **4.5% / 4.4%** |
| NoHelmet | 72 px | **19.3% / 21.4%** | 11.3% / 10.4% | **3.5% / 5.8%** |
| NoVest | 129 px | 2.6% / 1.6% | 0.5% / 0.0% | 0.3% / 0.0% |
| Vest | 142 px | 3.0% / 3.1% | 0.8% / 2.1% | 0.0% / 0.0% |

- **Head classes are small:** 54% of Helmet boxes and 54% of NoHelmet boxes cover less than 1% of the image. At the production imgsz 320, about **1 in 5 head boxes is under 16 px,** too small for yolov8n to detect reliably. At 640 that drops to about 1 in 25.
- **Torso classes are rarely small.** Their weakness isn't resolution.
- **Implication for M6.4:** **train at imgsz 640** (or at least 512). M6.1 showed that models trained at 320 don't benefit from 640 at inference, so the benefit has to come from training at that size.

## 5. Duplicates and leakage

| Evidence (thresholds as in the V5/V9 audits) | Cross-split pairs | valid images involved | test images (test-clean) |
|---|---:|---:|---:|
| Exact SHA256 | 0 | 0 | 0 |
| Near-duplicate, standard (pHash ≤ 8, dHash ≤ 12) | 10 (all test–train) | 0 | 3 (**0**; all are the known rooftop frames) |
| Near-duplicate, loose (pHash ≤ 12, dHash ≤ 18) | 53 | 4 | 6 (**0**) |
| **Mirrored near-duplicate** (flipped image, pHash ≤ 8, dHash ≤ 12) | **26** (train–valid 13, test–valid 8, test–train 5) | **13** | **7 (7)** |
| Video sequence (consecutive frames, same size) | rooftop `00712–00739` (by this rule; Phase 1 traced it to `00678–00739`) | 2 | 5 (frames already excluded from test-clean) |
| **Holdout images with any leakage evidence** | | **17** | **13 (7 in test-clean)** |

**New finding: mirrored duplicates across splits.**
- **What they are:** the same photo appears in one split and its left–right mirror in another. Visual check of 8 random pairs (`contact_sheets/cross_split_mirrored.jpg`): most are exact mirrors, for example train `helmet_jacket_00537` and valid `helmet_jacket_01275`, or valid `helmet_jacket_07435` and test `helmet_jacket_01978`. One pair is the same man in a different pose from the same photo series.
- **Where they come from:** all 7 affected **test-clean** images are in the `helmet_jacket_*` filename family (306 images: 214 train, 50 valid, 42 test). The original source export probably contained flip-augmented copies, and the pHash-based split (`split_dataset.py`, threshold 5) didn't compare mirrored images.
- **An earlier misreading, corrected:** the sheet was first thought to show synthetic "mirror-composite" images. A symmetry check of every image found **none** (`mirror_family.json`). The apparent symmetry came from two mirrored tiles sitting side by side on the sheet.
- **Consequences:**
  - **Phase 1 and M6.1 test-clean scores are slightly optimistic.** 7 of 334 test-clean images (2%) have a mirrored twin in another split:
    - **3 twins are in train:** direct training leakage (`01370`, `01893`, `08579`).
    - **4 twins are in valid:** this affects only epoch and threshold selection (`00857`, `01491`, `01978`, `09016`).
  - The size of the effect hasn't been measured; it can be computed for free when the new holdout exists.
- **The loose-only pairs** (`contact_sheets/cross_split_loose_only.jpg`): a visual check of the 3 shown found all real: the same stock scene, a photo series of one model, and a rooftop frame. **The loose level is worth using for exclusions.**

Full list: `holdout_leakage_candidates.csv` (107 rows; one row per piece of evidence).

## 6. Configuration review

| Item | Finding | Risk |
|---|---|---|
| Class names (`data.yaml`, `data_balanced.yaml`) | `{0: Helmet, 1: NoHelmet, 2: NoVest, 3: Vest}`, identical to `PPE_CLASS_NAMES` in `src/pipeline/ppe_pipeline.py` | none |
| `path: dataset/processed/PPE` (relative) | resolves only when training runs from the project root (Ultralytics otherwise looks under its `datasets_dir` setting). `split_dataset.py` writes `path: .`, so **the YAML was hand-edited later** | fragile; the new copy should use an absolute path generated at build time |
| `data_balanced.yaml` → `train_balanced` | trains on recompressed copies plus 200 duplicated flips (§3) | inflated weight on 12.5% of images |
| `labels.cache` in every split (2026-12-02) | Ultralytics **writes or overwrites these files inside the dataset folder** whenever it trains or validates | **training directly on `dataset/processed/PPE` would modify it.** This is another reason to train only on a separate copy |
| `test` split | was already scored by an unidentified checkpoint (Phase 1). `best_416.pt` is undocumented (M6.1) | test-clean can't be called fully independent; leakage evidence makes this worse (§5) |
| `valid` split | used to select the best epoch of `best.pt` and for the M6.1 threshold selection | fine for model selection, but not an independent estimate |

## 7. V9 overlap analysis (for the proposed training copy; V9 extraction read-only)

| Item | Count |
|---|---:|
| V9 images | 6,491 |
| Overlap pairs with our dataset: standard / loose / mirrored | 111 / 120 / 0 |
| **V9 images overlapping our valid or test** (any level), excluded together with their V9 near-duplicate group | **30** |
| V9 images duplicating only our train (redundant) | 86 |
| V9 `person`-only images | 0 |
| V9 `r###` collage and cut-out family | 230 |
| **Proposed V9 keep** (all of the above excluded, `person` boxes dropped, classes remapped 0→0, 1→1, 2→2, 4→3) | **6,375 images** |
| … without the collage family | 6,145 images |

Visual check of 8 exclusion pairs (`contact_sheets/v9_overlap_with_our_holdouts.jpg`): 7 are the same photo (squashed in V9) and 1 looks like a false match. A conservative exclusion is acceptable, since it costs at most a few images. Lists: `v9_proposed_exclusions.csv` and `v9_collage_candidates.csv`.

**Resulting training-set composition (instances)**

| Option | Images | Helmet | NoHelmet | NoVest | Vest | Helmet : NoHelmet | Images labelled head + torso |
|---|---:|---:|---:|---:|---:|---:|---:|
| A: our train only (re-trained) | 1,600 | 1,738 | 846 | 774 | 967 | 2.1 | 658 (41%) |
| B: our train + V9 keep* | 7,975 | 17,888 | 2,785 | 4,220 | 3,593 | **6.4** | 1,539 (19%) |
| C: our train + V9 "head + torso" images only | 2,481 | (to be counted in the build) | | | | | 1,539 (62%) |

\*Option B is shown **with** the 230 collage images. If they are excluded (P4), V9 contributes 6,145 images and Vest falls by 805; the other classes are essentially unchanged.

**How to read it:**
- **Option B gives 5 times the NoVest data and 3.3 times the NoHelmet data.** But it also makes Helmet dominant, and 69% of the V9 images (4,369) are **head-only**. They would teach the model to ignore visible torsos, the same failure mode Phase 2 is investigating.
- **Option C keeps only the V9 images labelled for both regions.** It is smaller but more fully labelled.
- **Option C's class counts weren't computed in this audit.** The build script would report them before training.
- **Which option is better can only be measured, not assumed.** That makes A, B and C natural M6.4 experiments on the same holdout.

## 8. Proposed dataset preparation plan (requires approval; nothing has been built)

**Location:** `dataset/derived/ppe_m6_v1/`. It is a new folder under the already-gitignored `dataset/`; `.gitignore` is unchanged.

**Folders:**
- `train/`: Options A/B/C are separate `train_*` lists in one copy, so the holdouts are shared.
- `valid/`
- `test_clean_v2/`
- `manifests/`
- `data_A.yaml`, `data_B.yaml` and `data_C.yaml`, with absolute paths

**Steps (one script, all of them recorded):**
1. **Copy byte-for-byte** (`shutil.copy2`) from the *original* `train`, `valid` and `test` folders, and from the V9 extraction for V9 files. Never from `train_balanced`, and never re-encode.
2. **Holdouts:**
   - **`valid_v2`:** our valid (343) minus the 17 leakage-evidence images, which become train-only material → 326 images.
   - **`test_clean_v2`:** test-clean (334) minus the 7 mirrored-twin images → **327 images**, frozen. It is used only for the final comparison, never for selecting epochs or thresholds.
3. **V9:** keep the images from §7 in train only. Its own splits aren't used, so the V9-internal leakage doesn't matter. Labels are remapped **in the copy only**, `person` boxes are dropped, and every source path and SHA256 is recorded.
4. **No `labels.cache`** is copied. Ultralytics creates fresh ones inside the derived folder.
5. **Manifests:** for every file, its source path, source SHA256, destination SHA256, its split and the inclusion or exclusion reason. Exclusion lists are kept with their evidence.
6. **Verification after the build:**
   - image and label pairing, label validity and class IDs 0–3
   - no SHA256 or near-duplicate (standard, loose or mirrored) link between train and the holdouts
   - class counts reported for Options A/B/C
   - the original dataset manifest (`072ca68f…`) and the V9 extraction checked unchanged
7. **Baseline re-scoring:** evaluate `best.pt` at 320 on `test_clean_v2` with the same M6.1 harness. Every M6.4 model is then compared on exactly the same images.

**Decisions needed before building:**

| # | Decision | Recommendation |
|---|---|---|
| P1 | Build the derived copy at `dataset/derived/ppe_m6_v1/` | yes |
| P2 | Drop the 7 mirrored test-clean images and the 17 valid leakage images from the holdouts | yes; this is cheap and makes the benchmark cleaner |
| P3 | Exclude the V9 images overlapping our valid or test (30, with their groups) and those duplicating our train (86) | yes |
| P4 | V9 `r###` collage and cut-out images (230) | exclude in the first experiments, because they are out of policy |
| P5 | Prepare training-set options A, B and C for M6.4 comparison | yes, all three; they share the same holdouts |
| P6 | Stop using `train_balanced` and the offline flips | yes; use Ultralytics' built-in augmentation |
| P7 | V9 vest semantics (unworn vests, hi-vis jackets) are kept as labelled for now | accept for the first experiments, and record it as a known label-noise source. A policy review is part of M5 Phase 2 |

## 9. Limitations
- **The leakage evidence comes from global perceptual hashes.** Crops, heavy recolouring and partial overlaps can still be missed, and the loose level contains some false alarms (about 1 in 8 in the V9 sample). Hashes can't prove independence.
- **The sequence detection only links consecutively numbered files of the same size.** Videos with non-numeric names wouldn't be found by this rule; they would only be caught by the hash checks.
- **Label completeness (partial scope) is reported from counts, not verified.** Human review under the Phase 2 protocol is still needed to confirm it.
- **The Option C class counts and the post-build leakage check** are planned, not done, because nothing was built.
- **The mirrored-leakage effect on earlier scores is unmeasured.** It can be quantified for free once `test_clean_v2` exists.

## 10. Integrity (before and after this audit)

| Check | Result |
|---|---|
| `dataset/processed/PPE` tree hash (all 8,179 files: path, size, mtime, SHA256) | `072ca68f…057b` at the start of the audit = `072ca68f…057b` after: **identical** |
| Protected-file manifest from the V5 audit (21,616 files) | `417204f8…b470` = the V5-audit value: **identical** |
| `best.pt` / `best_416.pt` SHA256 | `949868ad…3f23` / `40ec20e9…4e63`: **unchanged** |
| Production `.venv` `pip freeze` | identical to the M6.2 record (SHA256 `fac43e35…5df3`) |
| Files changed anywhere in the project outside `runs/M6/`, `.venv*` and caches during M6.3 | **none** |
| Backend :8000 / Vite :5173 | HTTP 200 / 200; not restarted |

The protected manifest covers the dataset, YAMLs, splits, all three checkpoints, both Roboflow ZIPs, the V9 audit folder including `extracted/`, the M5 folders, and `runs/evidence`, `runs/uploads` and `runs/test_env`.

**Also confirmed:**
- **Nothing was built, copied or remapped.** No training was run, and nothing ran in `.venv-gpu`.
- **`.gitignore` is unchanged.**
- **Python ran with `-B -I`,** so no bytecode cache was written.
- **Commands:**
  - `python -B -I scripts/audit_m6_3.py . <out>`
  - `python -B -I scripts/mirror_family_check.py . <out>`
  - Both ran under the production `.venv`, CPU and read-only. The logs are in `run_log.txt`.

## Files
`runs/M6/m6_3_dataset_audit_20261204_012616/`:
- **Scripts:**
  - `scripts/audit_m6_3.py`: the main audit
  - `scripts/mirror_family_check.py`: the symmetry and family check
- **Main results:**
  - `audit_results.json`
  - `file_manifest.csv`: SHA256 of all 8,179 dataset files
  - `run_log.txt`
- **Leakage:**
  - `holdout_leakage_candidates.csv`
  - `mirror_family.json`
  - `self_mirrored_images.csv`: empty; no self-mirrored images found
- **V9 lists:** `v9_proposed_exclusions.csv` and `v9_collage_candidates.csv`
- **Contact sheets** (`contact_sheets/`):
  - `cross_split_mirrored.jpg`
  - `cross_split_loose_only.jpg`
  - `sequence_00712.jpg`
  - `v9_overlap_with_our_holdouts.jpg`
- **Integrity records:** `dataset_tree_after.txt`, `protected_manifest_after.txt` and `checkpoints_sha256.txt`
