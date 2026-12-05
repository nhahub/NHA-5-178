# M6.4: controlled training of options A, B and C (ppe_m6_v1)

**Date:** 2026-12-04 · **Status:** all three experiments trained and evaluated. **Nothing deployed.** Production thresholds, `best.pt` and `best_416.pt` are unchanged.

## Recommendation
**Option C (our train + the V9 images labelled for both head and torso) is the best of the three and the only one worth carrying forward. It is not yet a deployment candidate.**

- **Overall accuracy:** on the frozen `test_clean_v2`, C has the best mAP50 (**0.629**, against 0.614 for the baseline) and mAP50-95 (**0.439** against 0.424). The paired bootstrap puts these gains at **+0.015 / +0.015, with 95% CIs that include zero**. So C is probably better overall (P(gain > 0) = 0.83 / 0.91), but not demonstrably.
- **Violation classes:**
  - **NoHelmet is clearly better:** AP50 **+0.068**, CI [+0.020, +0.115]. Recall at the production threshold rises from 0.715 to **0.834**.
  - **NoVest recall improves:** 0.710 → **0.815**. AP50 rises +0.031, but this is not significant.
  - **Missed violations** fall from 71 to **44**, out of 275 NoHelmet + NoVest instances (§6).
- **Costs:**
  - More false alarms at 0.25: precision drops from 0.509 to 0.483.
  - Vest AP50 drops slightly (−0.027, not significant).
  - Inference at 640 costs about 55% more CPU time per image than production's 320.
- **Option B (all V9) is rejected,** and the imbalance you flagged is the reason. Its 6.4 : 1 Helmet : NoHelmet mix helps NoHelmet (+0.094 AP50, significant), but **NoVest falls significantly** (−0.121 AP50 against A, CI excludes 0). Its overall mAP50 is below the baseline.
- **Option A (our data only, retrained at 640)** is a modest, non-significant improvement on the baseline (+0.010 mAP50). This shows that most of the M5 shortfall is not fixed by retraining alone.

**Why not deploy C:**
1. **The overall gain is within noise:** the CI includes zero.
2. **Only one seed per option.** Seed-to-seed variation for yolov8n can be about ±0.01 mAP, which is the size of the A/C difference.
3. **640 inference raises CPU cost by about 55%,** and C hasn't been evaluated at production's 320 (that choice must be made on valid_v2, not test).

The next steps proposed in §9 address these. **They need your approval.**

## 1. Experimental controls (identical for A, B and C)
| Item | Value |
|---|---|
| Environment | `.venv-gpu` (torch 2.14.1+cu130, Ultralytics 8.4.202), RTX 5060 Laptop (8 GB), mains power |
| Architecture | YOLOv8n (as in production) |
| Initial checkpoint | `init/yolov8n_coco_init.pt`, a byte copy of the project's `yolov8n.pt`. This is the official COCO-pretrained YOLOv8n (Ultralytics 8.0.0, 2022-12-30, 80 classes, 3.16 M parameters), **SHA256 `f59b3d833e2ff32e194b5bb8e08d211dc7c5bdf144b90d2c8412c47ccfc83b36`**. It was re-hashed after each run and was unchanged |
| Why not `best.pt` as the starting point | it was trained on our train data, so it would favour A, and its training set (`train_balanced`) is excluded by P6 |
| Data | `dataset/derived/ppe_m6_v1/data_{A,B,C}.yaml`; val = valid_v2 (326); **test_clean_v2 never passed to training** |
| imgsz / batch / workers | 640 / **32** / 6 |
| Optimizer | **SGD pinned**: lr0 0.01, lrf 0.01 (linear), momentum 0.937, weight decay 0.0005, warmup 3 epochs, nbs 64. Ultralytics' `optimizer=auto` would have chosen AdamW for A and C but MuSGD for B (by iteration count), so it was overridden |
| Epochs / early stopping | max 100, patience 30 on valid_v2 fitness. In 8.4.202, fitness = **mAP50-95** |
| Augmentation | Ultralytics defaults: mosaic 1.0 (off for the last 10 epochs), HSV, translate 0.1, scale 0.5, fliplr 0.5. No mixup or copy-paste |
| Balancing | **none**: no class weights, no oversampling, no `train_balanced`, no offline flips |
| Seed / determinism | 20261204, `deterministic=True` |
| Precision | `amp=True`; the AMP self-check **passed** in every run |
| Network | `YOLO_OFFLINE=1` (asserted in the script): no telemetry, no downloads (see the AMP note below) |

**AMP self-check: no download was needed.**
- **What I said in M6.2 was wrong for this version.** In Ultralytics **8.4.202**, `check_amp()` (`ultralytics/utils/checks.py`, lines 985–1051) doesn't download a model. It builds an **untrained** YOLO26n from the YAML bundled with the package (`cfg/models/26/yolo26.yaml`), and compares FP32 against FP16 layer by layer on random input.
- **So nothing was downloaded,** and the approval's download conditions were never triggered.
- **Checked after the runs:** no new `.pt` file anywhere, the `%APPDATA%\Ultralytics` contents unchanged, and the `settings.json` hash unchanged.

**Telemetry: disabled for these runs only.**
- **What I found:** the shared Ultralytics settings have `"sync": true`. Without action, training would have sent anonymous usage events to Google Analytics.
- **How it was disabled:** with `YOLO_OFFLINE=1` per process. The script asserts that both `ONLINE` and `events.enabled` are False.
- **What was not touched:** the shared `settings.json`.
- **Possible follow-up:** you may want to set `sync: false` permanently. That changes a shared settings file, so it's your decision.

## 2. Smoke test (`runs/M6/m6_4_smoke_B_20261204_184147`)
- **Setup:** Option B, 25% of its images (1,940), 2 epochs, the exact controls above. B was chosen because it has the most boxes per image, so it is the worst case for memory.
- **Result:**
  - AMP check passed and SGD was applied as pinned.
  - **Peak GPU memory was 3.80 GB allocated and 4.41 GB reserved** (`nvidia-smi` max 4,338 MiB of 8,151).
  - About 13 s per epoch (roughly 150 images/s).
  - valid_v2 mAP50 went from 0.32 to 0.53.
  - Peak 65 °C and 73 W.
  - **Passed; batch 32 kept** with about 3.5 GB of headroom. **No OOM in any run and no batch adjustment.**
- **First attempt failed** (`m6_4_smoke_B_20261204_184025`, log `logs/smoke_attempt1_FAILED_worker_reimport.txt`):
  - **Cause:** my script checked "the run folder must not exist" at module level. On Windows, dataloader workers re-import the script, so the check fired in the workers once the trainer had created the folder.
  - **Fix:** the check was moved into `main()`. I stopped the hung process myself (only my two python processes; the services weren't touched).
  - **Left in place:** the failed folder (args, labels plot and empty weights) is kept as evidence.

## 3. Training results
| Run | Train images | Epochs run | Best epoch (valid_v2 mAP50-95) | valid_v2 mAP50 / mAP50-95 at best | Time | s/epoch | Peak GPU memory (allocated / reserved) | Peak temperature / power |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| A | 1,617 | 62 (early stop) | 32 | 0.646 / 0.444 | 11.4 min | 11 | 3.83 / 4.33 GB | 80 °C / 97 W |
| C | 2,497 | 80 (early stop) | 50 | 0.650 / 0.454 | 20.9 min | 16 | 3.99 / 4.51 GB | 70 °C / 97 W |
| B | 7,762 | 100 (did not stop) | 78 | 0.642 / 0.446 | 74.8 min | 45 | 3.97 / 4.33 GB | 82 °C / 106 W |

- **Selection:** each option is represented by the `weights/best.pt` that Ultralytics selected on valid_v2. Nothing about test_clean_v2 was looked at before selection.
- **Same epoch cap for all:** B therefore received about 4.8 times more optimizer steps than A. That is inherent to "same protocol, different dataset size" and is recorded as a limitation.
- **Per-run memory logs:** `m6_4_gpu_memory.json` in each run folder. Its last row is written by Ultralytics' final validation, not by an extra training epoch.

## 4. Test comparison on `test_clean_v2` (327 images, 846 instances; same harness as M6.1/M6.3)
| Model | mAP50 | mAP50-95 | AP50 Helmet | AP50 **NoHelmet** | AP50 **NoVest** | AP50 Vest | CPU s/img |
|---|---:|---:|---:|---:|---:|---:|---:|
| **Baseline** `best.pt` @320 | 0.6141 | 0.4240 | 0.653 | 0.575 | 0.396 | 0.833 | 0.023 |
| Reference `best.pt` @640 | 0.6120 | 0.4120 | 0.623 | 0.621 | 0.408 | 0.795 | 0.038 |
| **A** @640 | 0.6237 | 0.4305 | 0.645 | 0.610 | 0.455 | 0.784 | 0.035 |
| **B** @640 | 0.6108 | 0.4272 | 0.626 | **0.669** | **0.334** | 0.814 | 0.036 |
| **C** @640 | **0.6291** | **0.4393** | 0.642 | 0.643 | 0.426 | 0.806 | 0.036 |

| Model | AP50-95 Helmet | NoHelmet | NoVest | Vest |
|---|---:|---:|---:|---:|
| Baseline @320 | 0.452 | 0.408 | 0.258 | 0.577 |
| A | 0.458 | 0.430 | 0.297 | 0.538 |
| B | 0.435 | 0.474 | 0.238 | 0.562 |
| C | 0.458 | 0.449 | 0.288 | 0.561 |

**Precision / recall at the production threshold 0.25** (production-style NMS, IoU 0.50):

| Model | Helmet P / R | **NoHelmet P / R** | **NoVest P / R** | Vest P / R | All (micro) P / R / F1 |
|---|---|---|---|---|---|
| Baseline @320 | 0.504 / 0.783 | 0.554 / 0.715 | 0.340 / 0.710 | 0.661 / 0.862 | 0.509 / 0.778 / 0.615 |
| A | 0.479 / 0.882 | 0.544 / 0.695 | 0.407 / 0.653 | 0.720 / 0.808 | 0.517 / 0.799 / 0.628 |
| B | 0.507 / 0.901 | 0.545 / 0.808 | 0.310 / 0.637 | 0.681 / 0.840 | 0.506 / 0.832 / 0.629 |
| C | 0.490 / 0.875 | 0.492 / **0.834** | 0.326 / **0.815** | 0.653 / 0.840 | 0.483 / **0.851** / 0.616 |

The reference row (`best.pt` at 640, no retraining) separates the image-size effect from the data effect. Running the old model at 640 doesn't help overall (−0.002 mAP50). The gains of A and C therefore come from **training** at 640 on the cleaned data, not from the inference size alone.

## 5. Paired bootstrap (2,000 image resamples, seed 20261204; same resample indices for every model)
**Against the baseline `best.pt@320`.** Δ is the full-set difference; † marks a 95% CI that excludes 0.

| Model | Δ mAP50 [95% CI] | Δ mAP50-95 [95% CI] | Δ AP50 NoHelmet | Δ AP50 NoVest | Δ AP50 Vest |
|---|---|---|---|---|---|
| A | +0.010 [−0.025, +0.040] | +0.007 [−0.018, +0.029] | +0.035 [−0.026, +0.095] | +0.060 [−0.028, +0.133] | −0.049 [−0.095, +0.011] |
| B | −0.003 [−0.035, +0.027] | +0.003 [−0.020, +0.027] | **+0.094 [+0.027, +0.150] †** | −0.061 [−0.129, +0.003] | −0.019 [−0.071, +0.035] |
| C | +0.015 [−0.015, +0.045] | +0.015 [−0.008, +0.037] | **+0.068 [+0.020, +0.115] †** | +0.031 [−0.050, +0.104] | −0.027 [−0.083, +0.024] |
| `best.pt` @640 | −0.002 [−0.038, +0.027] | −0.012 [−0.040, +0.011] | +0.047 [−0.025, +0.104] | +0.012 [−0.072, +0.079] | −0.037 [−0.098, +0.021] |

**NoHelmet AP50-95** is also significantly better for B (+0.066 [+0.017, +0.109]) and C (+0.041 [+0.009, +0.074]).

**Pairwise:**

| Comparison | Δ mAP50 | Δ mAP50-95 | Notable class differences |
|---|---|---|---|
| B − A | −0.013 [−0.042, +0.018] | −0.003 [−0.026, +0.019] | **NoVest AP50 −0.121 [−0.185, −0.039] †**; NoHelmet +0.059 [−0.007, +0.114] |
| C − A | +0.005 [−0.021, +0.034] | +0.009 [−0.012, +0.032] | no significant class difference |
| C − B | +0.018 [−0.008, +0.046] | +0.012 [−0.009, +0.033] | **NoVest AP50 +0.092 [+0.018, +0.169] †** |

## 6. Confusion matrices (test_clean_v2, conf > 0.25, one-to-one matching at IoU > 0.45; `eval/m6_4_confusion_matrices_test_clean_v2.csv`)
| Model | Correct H / NH / NV / V | **Missed** H / NH / NV / V | Spurious detections H / NH / NV / V | Wrong-class confusions |
|---|---|---|---|---|
| Baseline @320 | 300 / 108 / 88 / 161 | 79 / **37 / 34** / 26 | 289 / 85 / 169 / 81 | 13 |
| A | 337 / 104 / 81 / 153 | 44 / 38 / 42 / 31 | 359 / 88 / 113 / 57 | 16 |
| B | 344 / 121 / 79 / 159 | 33 / 29 / **44** / 27 | 335 / 99 / 174 / 71 | 10 |
| C | 334 / 126 / 101 / 157 | 43 / **22 / 22** / 29 | 344 / 126 / 208 / 83 | 12 |

- **Errors are almost all detection errors, not class confusion.** Every model makes only 10 to 16 wrong-class confusions; Helmet ↔ NoHelmet in particular is rare.
- **Where C stands:** it misses the fewest violations (22 NoHelmet + 22 NoVest, against 37 + 34 for the baseline). In exchange it raises more NoHelmet and NoVest false alarms (126 and 208, against 85 and 169).
- **Training-time matrices on valid_v2:** Ultralytics' own `confusion_matrix*.png` are in each run folder.

## 7. Class-imbalance findings (you asked for these specifically)
- **B (Helmet : NoHelmet 6.4 : 1):**
  - Despite the imbalance, **NoHelmet improved** (+0.094 AP50). That class also gained 1,939 instances.
  - The cost fell on **NoVest**, which dropped significantly. A likely explanation is that 64% of B's images are labelled for the head only, so many unlabelled torsos act as "background" and teach the model to ignore vest regions.
  - That is the failure mode M6.3 predicted. It is a hypothesis, not proven.
- **C (NoVest : Vest 3.8 : 1):**
  - NoVest recall rose the most of any option (0.815), with somewhat lower precision (NoVest false alarms 208 against 169).
  - **Vest didn't collapse** (AP50 0.806 against 0.833 for the baseline, not significant), despite the inverted vest ratio.
- **No balancing technique was applied,** as instructed. Class weighting or sampling would be a separate, approved experiment.

## 8. Thresholds (reference only; production unchanged)
Per-class max-F1 thresholds were selected on valid_v2 and applied unchanged to test_clean_v2.

| Model | Thresholds selected on valid_v2 (H / NH / NV / V) | test P / R / F1 (micro) |
|---|---|---|
| Baseline | 0.37 / 0.44 / 0.31 / 0.31 | 0.569 / 0.690 / 0.624 |
| A | 0.34 / 0.31 / 0.25 / 0.26 | 0.544 / 0.764 / 0.635 |
| B | 0.44 / 0.42 / 0.47 / 0.48 | 0.584 / 0.697 / 0.636 |
| C | 0.45 / 0.48 / 0.40 / 0.47 | 0.562 / 0.714 / 0.629 |

At F1-optimal thresholds the four models are within 0.012 F1 of each other. The practical difference between them is **where they sit on the recall-versus-false-alarm curve.** For a safety monitor that is a policy choice: how many false alarms are acceptable per missed violation. It is for you to decide, not a tuning detail.

## 9. Proposed next steps (none started; each needs your approval)
1. **Seed repeats:** A and C with 2 more seeds each, about 65 minutes of GPU time. This tells us whether C's lead over A is real or seed noise. **Recommended before any other decision.**
2. **Inference size for C:** evaluate C at 320, 416 and 640 **on valid_v2** and choose the size by the accuracy/latency trade-off. Only the chosen size is then scored once on test_clean_v2. This addresses the +55% CPU cost.
3. **A larger architecture** (YOLOv8s) on C. This is a separate experiment, with more latency again.
4. **Balancing as its own experiment** (for example, class-weighted loss or sampling), compared against C. Only if 1 shows C is stable.
5. **Human review** of the NoVest false alarms and misses on valid_v2 (not test), linked to the open Phase 2 annotation review and P7's vest-label noise.
6. **Not proposed:** deploying any of these checkpoints. The evidence so far isn't strong enough.

**Protecting the test set:** test_clean_v2 has now been used once for these five models. Every future look at it erodes its independence, so model and size choices should continue to be made on valid_v2.

## 10. Limitations
1. **One seed per option.** The differences between options (0.005–0.018 mAP) are within plausible seed variance; only the class-level differences marked † are significant on this test set.
2. **Different dataset sizes under the same protocol:** B received about 4.8 times more optimizer steps than A, and C about 1.5 times. The comparison is "same recipe", not "same compute".
3. **Known data-quality issues:**
   - 11 label warnings in **7** V9 training images. The M6.3 build report said "4 images"; that was my counting error, corrected there too.
   - All 7 are in B, and 5 are also in C:
     - duplicate same-class boxes: `v9-train__006049` and `006043` (in C), `002433` (B only)
     - Helmet/NoHelmet overlaps: `v9-train__002109` and `v9-test__003385` (in C), `002686` (B only)
     - one box under 3 px: `000217` (in C)
   - None are in A.
   - V9 vest semantics (unworn vests, hi-vis jackets) as accepted under P7.
4. **The baseline's valid number isn't comparable:** `best.pt`'s 0.666 on valid_v2 is optimistic, because `best.pt`'s epoch and thresholds were selected on the old valid split, which contains valid_v2. The fair comparison is on test_clean_v2.
5. **Test-set size:** 327 images (124 NoVest and 151 NoHelmet instances), so per-class CIs are wide.
6. **CPU latency** comes from the harness (single images, sequential, CPU of this laptop, with the backend running). It is indicative, not a production benchmark.
7. **Determinism:** `deterministic=True` with a fixed seed, but CUDA/cuDNN and AMP still don't guarantee bit-identical re-runs on Windows. A repeat could differ slightly.
8. **Thermals:** B ran at up to 82 °C and 106 W for 75 minutes. There was no throttling-related slowdown in the per-epoch times, but long sessions should stay on mains power with good cooling.
9. **Shared `train/labels.cache`:** the cache in the derived train folder was rebuilt for each option; the last one written is B's. This is expected (M6.3 build report), and the image and label files are verified unchanged.

## 11. Integrity (start of M6.4 → after evaluation)
| Check | Result |
|---|---|
| Protected manifest (21,616 files: original dataset, V9 extraction, ZIPs, `best.pt`, `best_416.pt`, `yolov8n.pt`, M5 outputs, evidence and uploads) | `417204f8…b470` → **identical** |
| `best.pt` / `best_416.pt` / `yolov8n.pt` SHA256 | **identical** (`949868ad…`, `40ec20e9…`, `f59b3d83…`) |
| Initial-checkpoint copy | `f59b3d83…` before and after every run |
| Production `.venv` `pip freeze` | `fac43e35…` → **identical** (production `.venv` not used for training or evaluation) |
| `.venv-gpu` `pip freeze` | `873742f6…` → **identical** (nothing installed) |
| Ultralytics `settings.json` | `aacba14a…` → **identical**; `%APPDATA%\Ultralytics` still holds only `Arial.ttf` and `settings.json` |
| Derived dataset files (16,830 images and labels against `manifests/files_sha256.csv`) | **0 mismatches**; only `train/labels.cache` and `valid/labels.cache` were added by Ultralytics; **no cache in `test_clean_v2`** |
| Read-only manifest around the evaluation (valid, test, all 4 checkpoints evaluated) | **identical** |
| Files changed outside `runs/M6/` and `dataset/derived/` | **none** (project-wide scan) |
| Downloads | **none** (`YOLO_OFFLINE=1`; no new weights anywhere) |
| `.gitignore`, production settings, databases | not touched |
| Backend :8000 / Vite :5173 | **200 / 200**, never restarted. The only processes I stopped were my own hung smoke-test processes |

## Files
**Shared folder `runs/M6/m6_4_common_20261204_183958/`:**
- **This report:** `M6_4_REPORT.md`.
- **Scripts (`scripts/`):**
  - `train_m6_4.py`
  - `m6_4_eval.py`
  - `m5_eval_copy.py` (the harness, `c1bb0c2e…`)
- **Initial checkpoint (`init/`):** `yolov8n_coco_init.pt` and `init_checkpoint_sha256.txt`.
- **Evaluation (`eval/`):**
  - `m6_4_eval_metrics.json`: every metric, threshold and bootstrap result
  - `m6_4_comparison.csv`
  - `m6_4_confusion_matrices_test_clean_v2.csv`
- **Logs (`logs/`):**
  - `train_{A,B,C}_log.txt` and `eval_log.txt`
  - smoke-test logs, including the failed attempt
  - `gpu_samples_*.csv`: `nvidia-smi` sampled every 5 s in the smoke test and every 15 s in training
  - `run_names.txt`
- **Integrity records:** the `*_before.txt` / `*_after.txt` pairs and `integrity_after.txt`.

**Run folders (`runs/M6/`):**
- **Training:**
  - `m6_4_train_A_20261204_184331`
  - `m6_4_train_B_20261204_184331`
  - `m6_4_train_C_20261204_184331`
- **Smoke tests:** `m6_4_smoke_B_20261204_184147` (passed) and `m6_4_smoke_B_20261204_184025` (failed first attempt).
- **Contents of each:** `args.yaml` (full training arguments), `results.csv` and `results.png`, valid_v2 confusion matrices and PR/F1 curves, `m6_4_gpu_memory.json`, `m6_4_run_record.json` (hashes, timing and the environment), and `weights/best.pt` + `last.pt`.

**Checkpoint SHA256s:**

| Run | `best.pt` | `last.pt` |
|---|---|---|
| A | `27a5802b23d2a8a8cc027d79ba88381adf60e89a23d20200645cc0b16ecdd7e7` | `2a4db33b…` |
| B | `32804b8177269e2c46638208db453d7fb7ee2dfbc06a0a5bdbc7cf319a8ccfcc` | `5de149cf…` |
| C | `5b70a63119f354930cb7a506e688c606a48660680e794fe00357a722cd23f28a` | `6285521c…` |
