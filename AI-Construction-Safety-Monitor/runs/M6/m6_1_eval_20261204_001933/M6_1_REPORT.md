# M6.1: image size and per-class threshold evaluation (no training, nothing changed)

**Date:** 2026-12-04 · **Models:** `best.pt` (production) and `best_416.pt` · **Image sizes:** 320, 416, 640 · **Device:** CPU, production `.venv`

**Bottom line:** the quick wins are **small**.
- **Best combination:** `best_416.pt` at imgsz 416. Test-clean mAP50 rises from **0.620 to 0.645** (+0.025, 95% CI +0.004 to +0.043). mAP50-95 rises from 0.429 to 0.443, but its CI includes zero.
- **Per-class thresholds** chosen on valid **don't transfer reliably** to test-clean and don't justify a change. The uniform 0.25 is as good as any tuned set we can defend.
- **No inference-time setting fixes NoVest:** AP50 is at most 0.47 in every configuration.

**The real gain has to come from retraining (M6.3/M6.4) and better labels.**

## 1. Method
- **Harness:** `scripts/m5_eval_copy.py` is a byte-identical copy of the validated Phase 1 harness (SHA256 `c1bb0c2e…`). Only the image size changes between runs. It uses:
  - one forward pass per image
  - validator-style NMS for mAP and production-style NMS for thresholds
  - Ultralytics class-aware matching and 101-point AP
- **Sets:**
  - valid: 343 images
  - test-full: 343 images
  - test-clean: 334 images (the 9 leaked rooftop frames excluded, as in Phase 1)
- **Sanity check:** `best.pt` at 320 reproduces Phase 1 **exactly** (mAP50 0.6202, mAP50-95 0.4290).
- **Threshold protocol (no tuning on test):**
  - **Selection:** a per-class threshold sweep from 0.05 to 0.80 in 0.01 steps, run **on valid only**. Matching is at IoU 0.50, with confidence > t.
  - **Variants:** two variants were chosen, maximum F1 and maximum F2 (recall-weighted, for safety).
  - **Check:** both were applied unchanged to test-clean.
  - **Upper bound only:** the test-clean "oracle" optimum is shown only as an optimistic upper bound.
- **Significance:** a paired bootstrap over test-clean images (2,000 resamples, seed 20261204), comparing each configuration with `best.pt` at 320 on the same resampled images.

## 2. Image size (test-clean, validator mAP)

| Model @ imgsz | mAP50 | Δ vs production (95% CI) | mAP50-95 | AP50 Helmet / NoHelmet / NoVest / Vest | CPU s/img* |
|---|---:|---|---:|---|---:|
| **best.pt @ 320 (production)** | **0.620** | – | 0.429 | 0.649 / 0.590 / 0.410 / 0.832 | 0.023 |
| best.pt @ 416 | 0.637 | +0.017 (−0.002 to +0.035) | 0.438 | 0.659 / 0.628 / 0.421 / 0.841 | 0.022 |
| best.pt @ 640 | 0.618 | −0.003 (−0.036 to +0.025) | 0.413 | 0.621 / 0.633 / 0.424 / 0.793 | 0.033 |
| best_416.pt @ 320 | 0.621 | +0.001 (−0.017 to +0.016) | 0.421 | 0.639 / 0.579 / 0.456 / 0.810 | 0.021 |
| **best_416.pt @ 416** | **0.645** | **+0.025 (+0.004 to +0.043)** | **0.443** | 0.684 / 0.622 / 0.444 / 0.832 | 0.025 |
| best_416.pt @ 640 | 0.635 | +0.015 (−0.019 to +0.042) | 0.435 | 0.658 / 0.639 / 0.443 / 0.800 | 0.033 |

\*Wall-clock time per image for the whole evaluation pass on this laptop's CPU, while the backend was also running. Use it for relative comparison only.

**Reading:**
- **416 helps a little; 640 doesn't.** At 640, both models find more (recall up) but produce many more false positives (precision down). Neither model was trained at 640.
- **Only `best_416.pt` at 416 is reliably better than production on mAP50,** and the margin is small. It's also smaller than the uncertainty of the test set itself: production mAP50 has a 95% CI of 0.589 to 0.666.
- **Valid and test disagree in places.** For example, `best.pt` at 416 is *worse* than at 320 on valid (0.663 against 0.671) but better on test-clean. That is another sign these differences are close to noise.
- **Caveat on `best_416.pt`:** it is an **undocumented pilot**. Its metadata says it was fine-tuned from `best.pt` for 10 epochs at 416 on CPU, run name `small_object_416_pilot`. There is no training log or evaluation in the repository, and the README marks it non-canonical. It **can't be excluded** that it was selected after looking at the test split (Phase 1 already found that the test split had been used by an unidentified checkpoint). Its test-clean advantage should therefore be treated as **possibly optimistic**.

### Recall and precision at the production threshold (0.25, test-clean)

| Model @ imgsz | NoHelmet P / R | NoVest P / R | All classes P / R / F1 |
|---|---|---|---|
| best.pt @ 320 | 0.561 / 0.721 | 0.345 / 0.714 | 0.509 / 0.777 / 0.615 |
| best.pt @ 416 | 0.529 / 0.760 | 0.336 / 0.786 | 0.508 / 0.832 / 0.631 |
| best_416.pt @ 416 | 0.527 / 0.766 | 0.314 / 0.809 | 0.492 / 0.821 / 0.615 |
| best_416.pt @ 640 | 0.494 / 0.818 | 0.281 / 0.841 | 0.459 / 0.858 / 0.598 |

Larger input sizes trade precision for recall. Even at best, **about 2 of every 3 NoVest detections are false positives** against the current labels (some are probably unlabelled people; see M5 Phase 2).

## 3. Per-class thresholds (selected on valid, checked on test-clean)

| Model @ imgsz | Uniform 0.25: F1 (all) | Valid max-F1 thresholds (He / NoH / NoV / Ve) → test F1 | Valid max-F2 thresholds → test F1 / recall | Test oracle F1 (optimistic) |
|---|---:|---|---|---:|
| best.pt @ 320 | 0.615 | 0.32 / 0.44 / 0.31 / 0.31 → **0.626** | 0.17 / 0.19 / 0.12 / 0.18 → 0.586 / R 0.840 | 0.634 |
| best.pt @ 416 | **0.631** | 0.41 / 0.45 / 0.23 / 0.44 → 0.624 | → 0.599 / R 0.879 | 0.654 |
| best_416.pt @ 416 | 0.615 | 0.38 / 0.44 / 0.51 / 0.45 → **0.636** | → 0.581 / R 0.883 | 0.645 |

**Findings:**
- **Thresholds tuned on valid change F1 on test-clean by only −0.007 to +0.021.** For `best.pt` at 416 they make it *worse*. The selected values also jump around between configurations (NoVest from 0.23 to 0.58). Each class has only about 126–383 test instances, so the optimum is poorly determined.
- **Raising thresholds costs violation recall,** which matters most for safety. For `best.pt` at 320, the max-F1 thresholds drop **NoHelmet recall from 0.721 to 0.604** and NoVest recall from 0.714 to 0.667.
- **The recall-weighted (F2) thresholds** raise all-class recall to about 0.84–0.88, but roughly double the false positives. For example, NoVest precision falls to 0.27.

**Recommendation:** **don't change the production thresholds now.** Uniform 0.25 is a reasonable, explainable operating point for the current model. Per-class threshold tuning is worth repeating **after retraining**, on a larger independent validation set, choosing the recall target for NoHelmet and NoVest as a safety decision rather than by maximising F1.

## 4. What this means for M6.3 / M6.4
- **No inference setting gives a material improvement.** The ceiling is in the model and the data, which confirms the case for retraining.
- **Training at a larger image size (416–640) is promising,** because recall on small heads and torsos rises with input size even for models trained at 320.
- **Any new model must be compared on this same test-clean with this same harness and bootstrap.** A difference of about 0.02 mAP50 is within noise at this test-set size.

## 5. Integrity
- **Checkpoints:** SHA256 identical before and after: `best.pt` `949868ad…3f23`, `best_416.pt` `40ec20e9…4e63`.
- **Read-only manifest** (8,180 files: dataset splits, YAMLs and both checkpoints): **identical before and after**.
- **Nothing written outside this folder.** No `labels.cache` was touched, because no Ultralytics validator or dataloader was used. Python ran with `-B -I`.
- **No production setting, model, dataset or service changed.**

## Files
`runs/M6/m6_1_eval_20261204_001933/`:
- **Scripts:**
  - `scripts/m5_eval_copy.py` (the Phase 1 harness, byte-identical)
  - `scripts/m6_1_eval.py`
  - `scripts/m6_1_bootstrap.py`
- **`metrics.json`:** all metrics, the thresholds and the integrity record.
- **`summary.csv`:** mAP and per-class AP, P and R for each model, image size and set.
- **`threshold_sweep.csv`:** P, R, F1 and F2 for each class at every threshold, on valid and test-clean.
- **`per_class_thresholds.csv`:** the four threshold variants applied to test-clean.
- **`bootstrap.json`:** the paired bootstrap confidence intervals.
- **Logs:** `run_log.txt` and `bootstrap_log.txt`.
