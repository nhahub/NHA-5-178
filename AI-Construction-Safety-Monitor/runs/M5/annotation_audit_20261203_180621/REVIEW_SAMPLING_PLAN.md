# Review sampling plan, review format and QC protocol (draft, not approved)

## 1. Sampling frame
- **Frame:** test-clean from M5 Phase 1: 334 images and 858 ground-truth (GT) instances. This is the benchmark whose metrics the audit is meant to explain.
  - The 9 leaked video frames are excluded.
  - Train and valid are out of scope for now (decision D10).
- **Inputs (read-only):**
  - `runs/M5/baseline_eval_20261203_174822/predictions_raw.json`: GT, and production-NMS predictions down to conf 0.001
  - `dataset_audit.json`
  - test image pixels, for the image-quality statistics only
- **Matching** follows Phase 1 exactly: class-aware greedy matching at IoU ≥ 0.5. "Unmatched" is computed at conf > 0.25, the reference operating point; nothing is changed.
- **Unit of selection:** the **image**. Every selected image is reviewed **completely**: every GT box, every prediction above the display threshold, and any person neither of those covers. So instance-level results come from complete images, and each image's stratum only records why it was chosen.

## 2. Strata (flags computed per image; an image can carry several)

| ID | Stratum | Definition (test-clean) | Pool (images) | Quota |
|---|---|---|---:|---:|
| S0 | **Simple random** | uniform random over all 334 images, drawn first and independent of every flag | 334 | **20** |
| S1 | NoVest high-confidence unmatched | ≥ 1 NoVest prediction with conf ≥ 0.50 and no same-class GT at IoU ≥ 0.5. Split by scope: 6 head-only and 6 other | 42 | **12** |
| S2 | NoHelmet high-confidence unmatched | the same for NoHelmet | 35 | **10** |
| S3 | Negative-class mid-confidence unmatched | NoHelmet / NoVest prediction, 0.25 < conf < 0.50, unmatched | 102 | **8** |
| S4 | Negative-class low confidence | NoHelmet / NoVest prediction with 0.10 < conf ≤ 0.25, not a duplicate of a kept box | 130 | **8** |
| S5 | NoHelmet / NoVest false negatives | ≥ 1 NoHelmet / NoVest GT unmatched at conf > 0.25 | 47 | **10** |
| S6 | Wrong class | an unmatched prediction overlapping a GT of a **different** class at IoU ≥ 0.5 | 18 | **6** |
| S7 | Positive-class high-confidence unmatched | Helmet / Vest prediction with conf ≥ 0.50, unmatched (looks for systematic false-positive patterns) | 93 | **6** |
| S8 | Small objects | ≥ 1 unmatched GT under 1% of the image area, or ≥ 5 GT under 1% | 60 | **5** |
| S9 | Crowded / occlusion (proxy) | two same-type GT boxes overlap (IoU > 0.05), or ≥ 6 heads in GT or in predictions above 0.25 | 22 | **5** |
| S10 | Difficult conditions (proxy) | mean brightness or Laplacian sharpness in the lowest 10% of test-clean, or the shorter side under 300 px | 79 | **5** |
| S11 | Agreement control | every GT matched, no unmatched prediction above 0.25, ≥ 2 classes present (tests whether "correct-looking" images are complete) | 20 | **5** |
| | **Total** | | | **100** |

S9 and S10 are **proxies**: the dataset has no occlusion or lighting labels. Reviewers confirm the condition with case tags.

## 3. Selection procedure (reproducible)
- **Script:** `scripts/select_sample.py`. Seed **20261203** (`random.Random`); pilot seed 20261204. Two runs gave byte-identical output.
1. Compute every flag for each test-clean image.
2. Draw **S0 first**: 20 images uniformly at random from all 334. This keeps a pure random sample for estimating prevalence.
3. Fill the targeted strata **rarest pool first** (S6, S11, S9, S2, S1, S5, …). Within each pool, pick **uniformly at random**, never the top-confidence cases, so the sample isn't limited to obvious examples. An image already chosen is skipped.
4. Each image gets **one primary stratum**, the one that selected it. All its flags are recorded in the manifest (`all_flags`).
5. No stratum ran short. Any future shortfall would be reported, never silently filled.

**Composition of the 100-image sample (computed, not yet written as a manifest):**
- **Primary strata:** S0 20, S1 12 (6 head-only and 6 other), S2 10, S5 10, S3 8, S4 8, S6 6, S7 6, S8 5, S9 5, S10 5, S11 5.
- **Annotation scope:** 45 head-only, 38 both, 17 torso-only.
- **GT instances:** 306 in total (Helmet 113, NoHelmet 89, NoVest 61, Vest 43). All four classes are well covered.
- **Images carrying each flag**, counting secondary flags: S1 22, S2 17, S3 45, S4 52, S5 31, S6 10, S7 30, S8 24, S9 14, S10 18, S11 8.
- **Predictions above 0.10:** 669, of which 420 are unmatched at 0.10.

## 4. Pilot (20 images, drawn from inside the 100)

**Composition:**
- **Primary strata:** S0 5, S1 3, S2 2, S5 2, and 1 each from S3, S4, S6, S7, S8, S9, S10 and S11.
- **Scope:** 9 both, 7 head-only, 4 torso-only. At least 2 of each scope is guaranteed.
- **GT:** 67 instances (Helmet 19, NoHelmet 24, NoVest 13, Vest 11), and 134 predictions above 0.10.

**Images:**
```
00147 00185 00231 00340 00395 00475 00624 00826 00939 02514 02685 02691 02766 02893 03022
1027202402 70 helmet_jacket_00018 helmet_jacket_07713 helmet_jacket_08210
```
These are Roboflow stems; the full file names come from the script.

**Purpose:** expose unclear rules before the larger review. Reviewers record case tags, so each open policy question (D2–D7) gets a frequency count.

**After the pilot:** revise the policy (v0.2) and re-review the pilot images under it, then review the remaining 80.

## 5. Per-image review material (Stage B proposal; nothing generated yet)

All files go in `runs/M5/annotation_audit_20261203_180621/review_images/`. There are three files per image so ground truth and predictions are never merged:

| File | Content |
|---|---|
| `originals/<image_id>.jpg` | **byte-identical copy** of the original image, checked with SHA256 |
| `gt/<image_id>_gt.jpg` | original plus **GT only**: solid boxes in class colours, IDs `G01…`, class name |
| `pred/<image_id>_pred.jpg` | original plus **predictions only**: dashed boxes, IDs `P01…`, class and confidence. Thin dotted boxes for 0.10–0.25 |

- Every render has a header (`image_id`, split, file name, primary stratum) and a **legend strip**. Negative classes also differ by line pattern, so colour is never the only cue.
- An optional `index.html` would list the images and link the three files. It would add no new content.
- **Estimated disk:** about 10 MB of originals and about 30 MB of renders, so roughly 40–50 MB for 100 images.
- **Stable image ID:** `T-<first 10 hex characters of the image's SHA256>`. It survives renames and matches the original byte-for-byte.

## 6. Recording format (`review_template.csv`)

There is one row per **review item**, in four types:
- `IMAGE`: one per image, for image-level judgements.
- `GT`: one per existing GT box. A matched prediction is shown on the same row.
- `PRED`: one per prediction with **no** same-class GT at IoU ≥ 0.5 among those shown.
- `ADDED`: rows the reviewer adds for people or objects that neither GT nor the model boxed.

**Prefilled by the script** (Stage B): `image_id, item_id, item_type, split, image_file, selection_category, all_flags, existing_class, existing_bbox_xyxy_px, model_class, model_conf, model_bbox_xyxy_px, auto_match, auto_match_iou`.

**Filled by the reviewer:**

| Field | Allowed values | Notes |
|---|---|---|
| `review_status` | `correct`, `missing_annotation`, `wrong_class`, `wrong_bbox`, `uncertain`, `not_applicable` | Always describes the **ground truth**, never the model (see the next table) |
| `missing_annotation_confirmed` | yes / no / unsure / n/a | |
| `incorrect_class_confirmed` | yes / no / unsure / n/a | |
| `incorrect_bbox_confirmed` | yes / no / unsure / n/a | |
| `existing_label_unsupported` | yes / no / unsure / n/a | For a GT box on a non-existent or unassessable object |
| `insufficient_evidence` | yes / no | yes means a label must not be forced |
| `visibility` | clear / partial / insufficient | |
| `model_assessment` | `model_correct`, `model_false_positive`, `model_wrong_class`, `model_localization_error`, `model_missed`, `unsure`, `n/a` | Kept separate from `review_status` |
| `suggested_class`, `suggested_bbox_xyxy_px` | | For the correction record only; **never applied** to the dataset |
| `case_tags` | from the policy §7, separated by `;` | |
| `image_head_labels_complete`, `image_torso_labels_complete` | yes / no / not_applicable / unsure | `IMAGE` rows only (decision D1) |
| `unlabelled_assessable_people` | integer estimate | `IMAGE` rows only |
| `reviewer_id`, `review_round`, `policy_version`, `review_date`, `reviewer_notes` | | |

**What each status means for each row type**

| Row type | `correct` | `missing_annotation` | `wrong_class` | `wrong_bbox` | `uncertain` | `not_applicable` |
|---|---|---|---|---|---|---|
| GT | label right (class and extent) | – | GT class is wrong | GT box extent is wrong | cannot decide | object outside the policy (e.g. a poster) |
| PRED | GT rightly has no box here, so this is **a genuine model false positive** | a real, assessable object is missing from GT; give `suggested_class` | the prediction overlaps a GT whose class is wrong | the prediction overlaps a same-class GT whose box is wrong | insufficient evidence | duplicate prediction, or outside the policy |
| ADDED | – | always | – | – | allowed | – |

**An unmatched prediction is never assumed to be a missing annotation.** It counts as one only when a reviewer marks it `missing_annotation`.

## 7. Quality control

1. **Written definitions:** the reviewers use the approved policy version, recorded in `policy_version` on every row.
2. **Two-pass viewing, to reduce anchoring on the model:**
   - Pass 1: original plus GT only. Judge GT boxes and image completeness, and add `ADDED` rows.
   - Pass 2: open the prediction render and judge the `PRED` rows.
   - The pass 1 fields are not changed after viewing predictions, except through a note.
3. **Two independent reviewers:**
   - **all** 20 pilot images
   - a seeded random **25%** of the main 80 (20 images)
   - **every** item either reviewer marks `uncertain`, plus every `IMAGE` row in strata S1, S2 and S5

   Reviewers work blind to each other's sheets.
4. **Agreement:** Cohen's κ and percent agreement on `review_status` over items both reviewed, reported per class and for the `IMAGE` completeness fields.
   - Proposed bar: **κ ≥ 0.6** after the pilot before the main review starts.
   - Below that, revise the policy and repeat the pilot disagreements.
5. **Adjudication:** a third person (proposed: the project owner) resolves disagreements in an `adjudicated_status` column. All three values are kept.
6. **Uncertainty is a result.** `uncertain` and `insufficient_evidence = yes` are counted and reported, never converted into a class.

**How the audit separates the outcomes**

| Outcome | How it is identified |
|---|---|
| Genuine model false positive | PRED `correct`, with `model_false_positive` |
| Missing GT annotation | PRED `missing_annotation`, or an ADDED row; further split by `case_tags` and image scope into within-scope omissions and scope gaps |
| Incorrect GT label | GT `wrong_class`, `wrong_bbox`, or `existing_label_unsupported = yes` |
| Model localisation error | PRED or GT row with `model_localization_error` while the GT is `correct` |
| Ambiguous | `uncertain` or `insufficient_evidence = yes`, with case tags |

## 8. How results will be reported (planned)
- **S0 (random):** estimates prevalence for test-clean with 95% Wilson intervals: the share of GT labels that are wrong, missing objects per image, and the share of images whose in-scope labels are complete. With n = 20 these intervals are wide, and they will be reported as such.
- **Targeted strata:** rates **conditional on the stratum**, for example the share of high-confidence unmatched NoVest predictions that reviewers confirm as missing annotations. They are not pooled without weights. Pool sizes are known, so weighted estimates can be added if requested.
- **Re-scoring:** recomputing metrics with reviewed labels (from the saved predictions, without re-running the model) is a **later step** that needs separate approval. It is not part of this phase.

## 9. Known limitations
- The strata come from model predictions, so they over-represent objects the model can see. The random stratum, the ADDED rows and the image-level completeness questions counteract this.
- A sample of 100 is diagnostic. It shows which failure modes occur and roughly how often they occur where they are concentrated. It cannot give precise population rates.
- The proxy strata (S9, S10) may include easy images. Reviewers confirm the condition with case tags.
