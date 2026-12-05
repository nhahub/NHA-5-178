# M5 Phase 2, Stage A: annotation-quality audit planning

**Date:** 2026-12-03 · **Stage:** A (read-only inspection and planning) · **Verdict:** PASS. Stage B is waiting for approval.

## 1. What was inspected (read-only)
- **Phase 1 outputs** (`runs/M5/baseline_eval_20261203_174822/`): `predictions_raw.json`, `dataset_audit.json`, `all_errors_at_0.25.json` and the error examples.
- **Earlier annotation work:**
  - `runs/PPE/quality_review/` (proposal, provisional "decisions", blank review sheets, patch manifest with 2 unapproved class-change candidates for valid 00269)
  - `runs/PPE/annotation_audit/annotation_audit.csv`
  - `QUALITY_AUDIT_REPORT.md`
- **Dataset documentation:** `data.yaml`, `data_balanced.yaml`, `split_groups.csv`. The raw export, with its Roboflow readme files, is not on this machine; the earlier review recorded its contents.
- **All 6,038 label rows across train, valid and test:**
  - box shape and size per class
  - which annotation scope each image carries (heads, torsos or both)
  - the same broken down by filename family
- **Visual contact sheets** (in a temporary folder, not deliverables): 15 random head-only test images, 10 random torso-only test images, and 10 random NoVest and 10 Vest ground-truth crops.
- **Test-clean sampling statistics:** flags, pool sizes, image brightness and sharpness, review-row counts.

## 2. Findings
1. **No documented class definitions exist.** Only the class map and the YOLO format are verified, and no earlier human review decision exists. The policy therefore has to be agreed now; it can't be inherited.
2. **Observed conventions** (details in `ANNOTATION_POLICY_PROPOSAL.md` §2):
   - Head classes use whole-head boxes, including the face.
   - Torso classes use shoulder-to-hip boxes.
   - NoVest is used on ordinary clothing and Vest on hi-vis or reflective-strip garments.
   - Every person is labelled, including officials who aren't workers.
3. **Main structural finding: annotation scope varies per image.**
   - Across all splits: 39% of images are head-only, 21% torso-only and 40% have both.
   - In test-clean: 145 head-only, 73 torso-only and 116 both.
   - Visual samples show head-only images with visible, unlabelled torsos (including hi-vis vests), and torso-only images with visible, unlabelled helmets.
   - 102 of the 166 background-type NoVest false positives at conf > 0.25 occur in head-only images.

   **This is a strong hypothesis, not a confirmed result:** many apparent missing NoVest labels may be scope gaps rather than individual omissions. Some people are also unlabelled inside an image's own scope; how often is unknown.
4. **The class definitions are not clear enough as they stand.** Clear-cut cases are unambiguous: hard hat on, bare head, hi-vis vest, ordinary shirt. Seven situations have no convention: soft headwear, hi-vis non-vest garments, vest-like clothing, minimum size, box extent, back views, and who counts. Each is decision D2–D7. The largest open question is the scope standard (D1).

## 3. Deliverables created in Stage A
`runs/M5/annotation_audit_20261203_180621/`:

| File | Content |
|---|---|
| `ANNOTATION_POLICY_PROPOSAL.md` | Draft policy v0.1: observed conventions, class rules, general rules, case tags, decision markers |
| `REVIEW_SAMPLING_PLAN.md` | Sampling frame, strata, pools and quotas, seeded procedure, pilot, Stage B material design, recording format, QC protocol, reporting plan |
| `review_template.csv` | 33-column review format, header plus 6 rows clearly marked `EXAMPLE-ONLY` |
| `PHASE2_DECISIONS_REQUIRED.md` | Decisions D1–D13 and the Stage B package proposal |
| `M5_PHASE2_REPORT.md` | This report |
| `scripts/select_sample.py` | The deterministic selection (seed 20261203). Read-only; it writes only if given `--json` |

**Not created (Stage B, awaiting approval):** `review_manifest.csv`, the pre-filled review sheets and `review_images/`.

## 4. Proposed samples (computed in memory, reproducible from the seed)
- **100 images:**
  - S0 random 20
  - S1 NoVest high-confidence unmatched 12 (6 head-only and 6 other)
  - S2 NoHelmet high-confidence unmatched 10
  - S5 NoHelmet / NoVest false negatives 10
  - S3 negative-class mid-confidence 8
  - S4 negative-class low confidence 8
  - S6 wrong class 6
  - S7 Helmet / Vest high-confidence unmatched 6
  - S8 small objects 5
  - S9 crowded (proxy) 5
  - S10 difficult conditions (proxy) 5
  - S11 agreement controls 5

  Scope: 45 head-only, 38 both, 17 torso-only. 306 ground-truth instances (Helmet 113, NoHelmet 89, NoVest 61, Vest 43).
- **Pilot, 20 images inside the 100:**
  - random 5, S1 3, S2 2, S5 2, and 1 each from the 8 other strata
  - scope: 9 both, 7 head-only, 4 torso-only
  - 67 ground-truth instances, all four classes
- **Workload under option D11-B:** about 160 rows for the pilot and about 590 for the remaining 80 images.

## 5. Integrity
- **Dataset and checkpoint:** the 8,179-file manifest (images, labels, `labels.cache`, YAMLs, `best.pt`) is **identical** to the Phase 1 "after" manifest. The `best.pt` SHA256 is unchanged (`949868ad…3f23`).
- **Databases:** `safety_monitor` and `safety_monitor_test` CHECKSUM TABLE values are identical to the Phase 1 values (19 and 14 incidents). Read-only queries only.
- **Phase 1 outputs:** content unchanged (61 files; `scripts/m5_eval.py` SHA256 `c1bb0c2e…` identical to the original).
  - **Disclosure:** while integrity was being verified, `m5_eval.py` was imported from the Phase 1 folder, and Python wrote a bytecode cache, `scripts/__pycache__/m5_eval.cpython-314.pyc`, into it. That file and its folder were deleted straight away, restoring the original file set.
  - The only lasting trace is that the `scripts/` folder's modified time is now 18:09.
  - No existing file was overwritten or edited.
- **Everything else:** no packages installed (pi-heif absent); services not touched; no dashboard or API use; no labels, images or splits changed; no human annotation started.
