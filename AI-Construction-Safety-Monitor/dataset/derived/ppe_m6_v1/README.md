# ppe_m6_v1 (derived, training-ready copy; M6.3)

Built from dataset/processed/PPE (train/valid/test, never train_balanced) and the Roboflow V9 extraction.
Build record: runs/M6/m6_3_build_20261204_181218/M6_3_BUILD_REPORT.md

- `train/` holds every training image; options A/B/C are the lists in `lists/` (see data_A/B/C.yaml).
- `valid/` = valid_v2 (326): epoch and threshold selection.
- `test_clean_v2/` (327) is FROZEN: final comparison only.
- V9 labels remapped (0->0, 1->1, 2->2, 4->3), person rows dropped. V9 vest labels include unworn vests and hi-vis jackets (known label noise, decision P7).
- Ultralytics will create `*.cache` files here on first use; one shared train/labels.cache is rewritten when switching options.
- Do not edit files here; rebuild with the script instead.
