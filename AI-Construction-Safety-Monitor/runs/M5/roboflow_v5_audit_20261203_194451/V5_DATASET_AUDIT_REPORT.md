# Roboflow PPE v5: dataset audit and comparison with v9

**Date:** 2026-12-03 · **Scope:** audit only. No integration, remapping, cleaning, training or inference. · **Recommendation:** **REJECT**, both as the primary training dataset and as a replacement for v9 (§10).

**Answer to the key question: no.** Version 5 is **not** better than Version 9, and it isn't suitable as the primary training dataset.
- **V5 and V9 are the same core dataset at two stages.** 6,492 of V5's images are byte-identical to V9 images, and V9 is the later, more fully labelled revision of them.
- **On those shared images V5 is missing 2,988 `no vest` labels** that V9 has. Our weakest class, NoVest, is therefore far worse in V5.
- **V5's 3,168 extra images are mostly not PPE data.** 82% of them carry only `person` boxes and come from crowd webcams, drone footage and night-time street photos. Most of the rest are bareheaded officials and office scenes.
- **V5's own splits leak more than V9's.**

Everything is in `runs/M5/roboflow_v5_audit_20261203_194451/`.
- **Scripts:**
  - `scripts/archive_check_v5.py`: archive safety check
  - `scripts/extract_v5.py`: isolated extraction
  - `scripts/audit_v5.py`: the audit
- **Outputs:** `audit_results.json`, `v5_to_v9_image_matches.csv`, `suspect_*.csv` and `contact_sheets/`.

The audit applies the **same checks and thresholds as the v9 audit**. It also recomputes V9's numbers in the same run, and every recomputed V9 figure matches the V9 report exactly.

How to read the evidence in this report:
- **Automated** means computed by script.
- **Visual check** means a provisional visual inspection of the seeded contact sheets (not human-verified).
- Neither is a human-verified annotation error.

**Path note:** the request named `datasets/roboflow_ppe_v5/…`. The archive is actually at `dataset/roboflow_ppe_v5/PPE.v5i.yolov8.zip`, the same folder as v9, and that's what was audited.

## 1. Archive and dataset integrity

| Check | Result |
|---|---|
| Archive SHA256 | `029b5b1246f3c84e17f3a28b31e99bb2c6231512815565ba848f6927673be05f` (557 MB) |
| ZIP CRC test (all 19,351 entries) | **pass** |
| Unsafe paths, links, encryption | **none** (maximum compression ratio 4.95) |
| Duplicate entry names | **`data.yaml` appears 3 times** (see below) |
| Extracted | 19,349 unique files, 567 MB, into a new isolated `extracted/` |
| Structure | `data.yaml`, two readme files, and `train`, `valid`, `test` each with `images/` and `labels/` |
| Image ↔ label pairing | **exact**: no orphan labels, no images without a label file |
| Images decodable (OpenCV) | 9,673 / 9,673. All are **640×640** |
| Label rows | 75,965, **all 5-field YOLO detection rows** (no polygons) |
| Class IDs 0–4, coordinates in [0, 1], positive sizes, boxes inside the image | all valid |
| Empty label files / background images | 0 |
| Same-class duplicate boxes (IoU > 0.9) | 1 (v9: 7) |
| Helmet / no-helmet or vest / no-vest overlapping at IoU > 0.6 (contradictory) | 3 (v9: 3) |
| **Boxes under 3 px** | **874** (v9: 1). 873 are `person` boxes in crowd and drone images that only V5 has |

**Duplicate `data.yaml`:**
- The three copies are **byte-identical** (same CRC and SHA256 `253c864e…`).
- The first safety check (`archive_check.json`, `safe_to_extract: false`) refused to extract because of them.
- `extract_v5.py` then extracted the archive, allowing duplicate names **only if every copy is identical**, and wrote one copy (`extraction_log.json`). Nothing was lost.
- This is a packaging defect; a normal unzip would silently overwrite the copies.

**Structural verdict: good.** The archive is machine-valid. There are two minor defects: the duplicate entry, and 873 boxes on persons too small to be usable.

**Every image is squashed to 640×640, as in v9:**
- Our own dataset keeps the native aspect ratio. Of the 110 strict near-duplicate pairs between V5 and our dataset, only 4 originals are square.
- The median original width/height is **1.50**, and the 5th–95th percentile range is 0.67–1.66.
- So most V5 images are stretched compared with their originals. Visually, the duplicates look squashed.

## 2. Configuration and splits

```
nc: 5    names: ['helmet', 'no helmet', 'no vest', 'person', 'vest']
train: ../train/images   val: ../valid/images   test: ../test/images
roboflow: workspace yolo-lcvp8, project ppe-i5d8n, version 5, CC BY 4.0
```

V5 has the same class IDs as v9, but the spelling differs: V5 writes `no vest`, v9 writes `no-vest`. The V5 version is dated 2025-10-11, two days **before** v9 (2025-10-13), and was exported on 2026-05-01.

| Split | Images | Label rows | Boxes per image (mean / max) |
|---|---:|---:|---:|
| train | 7,024 (72.6%) | 52,755 | 7.51 / 131 |
| valid | 1,645 (17.0%) | 15,349 | 9.33 / 125 |
| test | 1,004 (10.4%) | 7,861 | 7.83 / 134 |
| **total** | **9,673** | **75,965** | 7.85 / 134 |

## 3. Class distribution and imbalance

| Class (ID) | train | valid | test | **V5 total** | V5 images containing it | **V9 total** | V9 images | Our current dataset* |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| helmet (0) | 13,364 | 1,714 | 1,401 | **16,479** | 5,344 | 16,493 | 5,343 | Helmet 2,421 |
| no helmet (1) | 4,452 | 581 | 466 | **5,499** | 1,129 | 1,987 | 600 | NoHelmet 1,174 |
| no vest (2) | 473 | 210 | 130 | **813** | **275** | **3,510** | 844 | NoVest 1,058 |
| person (3) | 33,016 | 11,977 | 5,499 | **50,492** | 3,188 | 2,252 | 701 | – |
| vest (4) | 1,450 | 867 | 365 | **2,682** | 1,215 | 2,656 | 1,199 | Vest 1,385 |

\*Current train, valid and test combined (2,286 images).

- **`no vest` is critically scarce in V5:**
  - 813 instances in only 275 images (2.8% of images)
  - fewer than our current dataset (1,058), and 4.3 times fewer than v9
  - vest to no-vest is 3.3 : 1 (v9: 0.76 : 1); helmet to no-vest is 20 : 1
- **`no helmet` is the only class V5 has more of:** 5,499, against 1,987 in v9. Helmet to no-helmet is 3.0 : 1 (v9: 8.3 : 1). But 3,503 of those 5,499 (64%) are on images V9 dropped (§6, §7).
- **`person` makes up 66% of all V5 boxes.** Median area is 0.12% of the image; the median long side is 42 px and the 5th percentile 13 px. 41,720 person boxes cover less than 1% of the image. These are crowd-counting style labels, not worker labels.

**Annotation scope per image** (same definitions as the v9 report):

| Scope | V5 images | V5 share | V9 share |
|---|---:|---:|---:|
| head only | 5,279 | 54.6% | 64% |
| torso only | 1,191 | 12.3% | 17% |
| head + torso | 15 | 0.2% | 8% |
| head + person / torso + person / head + torso + person | 330 / 11 / 261 | 6.3% | 11% (all person combinations) |
| **person only, no PPE label at all** | **2,586** | **26.7%** | 0 |

**Images labelled for both head and torso: 276 of the 7,087 V5 images that carry any PPE label (3.9%).** V9 has 896 of 6,491 (13.8%). On that measure **V5 is less complete than V9.** V5's lower head-only share comes only from its 2,586 person-only images, not from better labelling.

## 4. Annotation quality

### Conventions observed (visual check, 20 random instances per class)
**helmet and vest:** the same as v9. The shared images carry essentially identical boxes (§6). V9's vest caveats therefore apply unchanged: unworn or folded vests and hi-vis jackets count as vest.

**no helmet:** whole-head boxes, as in v9. The class sheet and a separate 20-image sample of V5-only `no helmet` images (from the 489 numeric-name V5-only images that carry the label) show **officials and office staff, bareheaded**:
- about half are officials visiting a site
- about 8 of 20 are offices, meeting rooms, shops, a terminal hall, an apartment interior and a notice board

Their visible torsos are **not** labelled.

**no vest:** torso boxes, but the class sheet includes **non-site scenes**:
- a guitarist at a concert, a woman at a street festival and a crowd at an event
- students in safety goggles in a school chemistry lab (`00591`)

**person:** full-body boxes, mostly on tiny pedestrians in crowd-webcam frames (`crowd2_*`), drone shots of a sports field (`DJI_*`) and night-time streets (`DSC_*`). A few non-crowd cases exist, for example a cropped legs-only stock photo.

**Collage and cut-out images:**
- The `r###` family with black cut-out squares is present in V5 too (231 images; v9 has 228).
- The "largest black area" heuristic, by contrast, picked up **night photos** (`DSC_*`), not collages (`contact_sheets/highest_black_area.jpg`).

**Non-construction scenes are much more common than in v9.** They include:
- a beach boardwalk webcam
- people beside a Christmas tree
- a sports field seen from a drone
- night parks
- a political ceremony
- a school lab

### Automated completeness heuristics (suspicion only)

| Heuristic (same method as v9) | V5 | V9 |
|---|---|---|
| person boxes | 50,492 | 2,252 |
| person with no head label in the top 40% | 48,651 (96%) | 201 (9%) |
| person with no torso label in the 15–80% band | 49,704 (98%) | 1,122 (50%) |
| **same, only on the 6,505 images shared with V9** | **no head 117 / 1,648 (7%); no torso 1,035 / 1,648 (63%)** | (no head 9%; no torso 50%) |
| head / torso label outside every person box | 81 / 18 | 98 / 22 |

- **The overall V5 figures are dominated by the V5-only person-only images:** 48,534 and 48,669 of the flags are there.
- **Visual check of 20 random "person without torso label" cases** (`suspect_person_without_torso_label.jpg`): almost all are members of the public in crowd or street scenes, with no PPE labels of any kind.
- **On the comparable shared images, V5 is less complete than V9:** 63% against 50% for missing torso labels. This fits the label difference in §6: V9 added the missing `no vest` boxes.

**Visual check of 16 random train images** (`random_train.jpg`): the same partial-scope pattern as v9 and as our own dataset. For example, `001581` and `002801` have visible torsos without vest or no-vest labels, and `DJI_0018_134` is labelled person only.

**Training risk:** if `person` is dropped for our four-class detector, the 2,586 person-only images become images full of **visible, unlabelled bare heads and torsos**. That teaches the model to stay silent on NoHelmet and NoVest, which is the failure mode M5 Phase 1–2 is investigating.

## 5. Image quality (automated)

| Metric | V5 | V9 |
|---|---:|---:|
| Median brightness / 5th percentile | 123 / **16.6** | 126 / 68.6 |
| Dark images (mean < 50) | **1,236 (12.8%)** | 109 (1.7%) |
| Blurry (Laplacian variance < 50) | **332** | 52 |
| Near-black area > 10% of the image | **1,448** | 335 |
| Over-exposed (mean > 200) / grayscale | 113 / 15 | 102 / 13 |
| Median JPEG size | 56.8 KB | 58.6 KB |

**Visual check** (`lowest_sharpness.jpg`, `highest_black_area.jpg`): the extra dark and blurry images are the `DSC_*` night-street person-only family. Night footage isn't worthless in itself, but here it carries no PPE labels.

## 6. Cross-version comparison: V5 against V9

### Image overlap (automated: SHA256 exact match, then filename, then strict pHash ≤ 4 and dHash ≤ 6)
| Finding | Count |
|---|---|
| V5 images **byte-identical** to a V9 image | **6,492** |
| plus strict near-duplicates | 13 (6,505 matched in total) |
| V5 images with **no** counterpart in V9 | **3,168** |
| V9 images with no counterpart in V5 | **5** (e.g. `r336`, `ppe_0941`, `image_300`) |

**V9 is V5's shared core, plus 5 images and more labels, with 3,168 V5 images removed.**

### Labels on the 6,505 shared images (same image, boxes matched at IoU ≥ 0.5)
| | Count |
|---|---|
| identical label sets | 5,694 (87.5%) |
| images where V9 has more boxes / fewer boxes | 799 / 12 |
| boxes **added in V9** / removed in V9 / class changed | **3,643** / 26 / 1 (`person`→`vest`) |
| `no vest` boxes, V5 → V9 | **522 → 3,510 (+2,988)** |
| `person` boxes, V5 → V9 | 1,648 → 2,261 (+613) |
| helmet / no helmet / vest | essentially unchanged (16,478→16,494 / 1,996→1,990 / 2,670→2,676) |

**Visual check of 8 random pairs** (`v5_vs_v9_label_differences.jpg`): on the same photos, V9 adds `no vest` boxes on visible torsos that V5 leaves unlabelled, for example `000590`, `000165` and `000235`. **V9 is the corrected, more complete revision; V5 predates that correction.**

### What V5 has that V9 doesn't (3,168 images; `v5_only_images.jpg`)
| Filename family | Images | Person-only images | Main labels |
|---|---:|---:|---|
| `DSC_*` (night streets and plazas) | 1,334 | 1,308 | person 5,454 |
| numeric names (`000711` etc.) | 839 | 305 | **no helmet 3,429**, person 2,455, no vest 206 |
| `crowd2_*` / `crowd_*` (boardwalk webcam) | 520 | 519 | person 35,036 |
| `DJI_*` (drone, sports field) | 282 | 282 | person 5,699 |
| `Video*`, `#_#_#` and others | 193 | 172 | person, 17 `sleeveless-shirt` no-vest |

**82% of V5-only images (2,585) have no PPE label at all.** The project owner apparently removed them in v9, consistent with v9 being a curated PPE dataset.

### Comparison summary
| Aspect | V5 | V9 | Better |
|---|---|---|---|
| Archive and format integrity | valid; duplicate `data.yaml`; 873 boxes < 3 px | valid; 1 box < 3 px | V9 (slightly) |
| Images / PPE-labelled images | 9,673 / 7,087 | 6,491 / 6,491 | V9 has fewer images, but every one carries PPE labels |
| NoVest instances / images | **813 / 275** | **3,510 / 844** | **V9 (4.3×)** |
| NoHelmet instances | 5,499 (64% on off-topic or office images) | 1,987 | V5 has more, but of doubtful relevance |
| Head + torso fully scoped images | 3.9% of PPE images | 13.8% | **V9** |
| Missing-torso suspicion on shared images | 63% | 50% | **V9** |
| Non-construction content | large (crowds, drone, night streets, offices) | small | **V9** |
| Dark / blurry images | 1,236 / 332 | 109 / 52 | **V9** |
| Valid / test near-dup in train | **28.6% / 18.3%** | 13.1% / 14.9% | **V9** |
| Overlap with our test split | 18 of our test images | 18 | equal |
| Aspect-ratio distortion | squashed 640×640 | squashed 640×640 | equal |
| Licence | CC BY 4.0, same project | CC BY 4.0 | equal; V5 adds identifiable-public and webcam provenance |

## 7. Duplicates and split leakage

### Inside V5
| Finding | V5 | V9 |
|---|---|---|
| Exact duplicate groups (SHA256), across splits | 6 (5 across splits) | 5 (2) |
| Roboflow source stems in more than one split | **413** | 200 |
| Near-duplicate pairs, loose / strict | **20,168 / 6,759** | 4,598 / 2,189 |
| Near-duplicate groups / spanning splits | 388 / **273** | 338 / 182 |
| Images in near-dup groups / redundant beyond the first | 1,884 / 1,496 | 1,035 / 697 |
| **valid** images with a near-duplicate in train | **470 / 1,645 (28.6%)** | 136 / 1,036 (13.1%) |
| **test** images with a near-duplicate in train | **184 / 1,004 (18.3%)** | 132 / 885 (14.9%) |
| test images with a near-duplicate in valid | **152** | 66 |
| Video frames (3 clips, all spanning splits) | 181: 121 / 43 / 17 | 181: 135 / 23 / 23 |

**Visual check of 8 random cross-split groups** (`near_duplicates_cross_split.jpg`): all 8 are the same photo or consecutive video frames, including `construction-work-mp4-frame-200` and `-212` both in test, the webcam frames `crowd2_00054` and `00104`, and `r361`. **V5's shipped splits are less independent than V9's.**

### V5 and V9 splits are incompatible
Of the 6,505 shared images, **only 3,697 (57%) are in the same split in both versions.**
- 691 V5-train images are V9-test.
- 441 V5-test images are V9-train.

Any model trained on one version's train split and scored on the other version's test split is heavily contaminated. Results reported against "the Roboflow test set" are not comparable across versions.

### Against our current dataset (`dataset/processed/PPE`)
| Finding | V5 | V9 |
|---|---|---|
| Exact SHA256 matches | 0 | 0 |
| V5 images with a near-duplicate in our dataset | **112** (116 pairs) | 107 (111 pairs) |
| Our **test** images matched | **18** | 18 |
| Our valid images matched | 10 | 8 |
| Pairs into our test, by V5 split | train → our test 12, valid → our test 6 | train 11, valid 4, test 3 |

**Visual check of 8 random pairs** (`overlap_with_old_dataset.jpg`): all 8 are the same photo, including our test image `00470`. The V5 copies are squashed.

**Training on V5 as shipped would contaminate our test-clean benchmark,** exactly as v9 would.

## 8. Licence and provenance
- **CC BY 4.0,** stated in `README.dataset.txt` and `data.yaml`. Same creator, workspace and project as v9 (`yolo-lcvp8/ppe-i5d8n`, version 5). Details are in `ATTRIBUTION.md`; the original readme files are kept unmodified in `extracted/`.
- **Open risks:**
  - **Inherited from v9:** watermarked news and stock images whose relicensing right is unverified.
  - **Added by V5:**
    - frames from a commercial live webcam stream (the on-screen text advertises the camera service)
    - drone and night-time street photos of identifiable members of the public
    - photos of identifiable officials and a political ceremony

  The uploader's right to license these, and any privacy or consent obligations, are unverified. Get them checked before any redistribution or commercial use.

## 9. Compatibility with the current four-class pipeline (no file modified or remapped)

| V5 | ID | → Pipeline (`PPE_CLASS_NAMES`) | ID |
|---|---:|---|---:|
| helmet | 0 | Helmet | 0 |
| no helmet | 1 | NoHelmet | 1 |
| no vest | 2 | NoVest | 2 |
| **person** | **3** | *(no PPE class; the pipeline uses a separate COCO person detector)* | drop |
| vest | **4** | Vest | **3** |

- **Format:** YOLO detection with normalised `cls cx cy w h`. Compatible.
- **Mapping:** the same as v9. Vest is 4, not 3, and `person` (3) has no counterpart. Training on the YAML as-is would produce a 5-class model whose class 3 means "person", silently breaking `PPE_CLASS_NAMES`, association and the safety rules.
- **Class names differ from both ours and v9's:** `no vest` here, `no-vest` in v9. Any name-based lookup must map them explicitly.
- **How `person` should be handled:**
  - **Don't train it into the PPE detector**; the pipeline already has its own person detector.
  - **Don't use it as person ground truth either.** In the PPE images it isn't exhaustive. In the crowd and drone images it's crowd-counting labelling of tiny people, a different domain from site cameras.
  - **Dropping `person` leaves 2,586 images with no labels at all.** They would become false "background" images, although they contain people whose heads and torsos are unlabelled. They must be **excluded** rather than kept as negatives.
- **Image domain:** squashed 640×640 (as v9), while the pipeline letterboxes native-aspect frames at imgsz 320. V5 adds a large share of night-time and webcam crowd imagery that our site cameras don't produce.

## 10. Recommendation: **REJECT**

**V5 is not demonstrably better than V9. On every measure that matters for our detector, it is worse or equal:**
1. **NoVest, our weakest class (AP50 0.410 in Phase 1):** V5 has 813 instances against V9's 3,510. On identical images, V5 lacks the 2,988 `no vest` boxes that V9 added.
2. **Completeness:** fewer fully scoped images (3.9% against 13.8%) and more missing-torso suspicion on the same images (63% against 50%).
3. **Relevance:**
   - 3,168 extra images, 82% of them with no PPE label, from crowd webcams, drones and night streets.
   - The extra NoHelmet labels are mostly bareheaded officials and office scenes, with unlabelled torsos.
4. **Leakage:** valid and test are more contaminated by train (28.6% and 18.3%, against 13.1% and 14.9%). The same 18 of our test images overlap.
5. **Quality:** 12.8% dark images and 873 unusable tiny boxes.
6. **Provenance:** wider privacy and licensing exposure (public crowds, webcam stream, officials).

**What V5 offers that V9 doesn't:** about 600 V5-only images carrying 3,500 extra `no helmet` boxes. Given their content (officials, offices, unlabelled torsos, partial scope), using them now is not recommended. They could be reconsidered later only if NoHelmet data proves to be the bottleneck, and only after review under the Phase 2 policy.

**Primary dataset:** neither Roboflow version should be the *primary* dataset as shipped. **V9 remains the better candidate,** under the conditions in the V9 audit:
- re-split by group
- exclude images that overlap our benchmark
- remap the classes
- review a sample under the Phase 2 policy
- compare against `best.pt` on test-clean

## 11. Integrity of protected project assets

**Before/after manifest of 21,616 files: identical** (`417204f8…`). It covers:
- the current dataset (images, labels, YAMLs, splits)
- the `best.pt`, `best_416.pt` and `yolov8n.pt` checkpoints
- **both** ZIP archives (V5 SHA256 unchanged)
- the M5 Phase 1 folder and the Stage A/B review package
- the **V9 audit folder, including `extracted/` and its report**
- `runs/evidence`, `runs/uploads` and `runs/test_env`

**Databases:** CHECKSUM TABLE values are identical before and after this audit, for both `safety_monitor` (19 incidents) and `safety_monitor_test`. Only read-only queries were run.

**Disclosure:** `safety_monitor_test` changed *before* this audit started compared with the V9-audit baseline:
- 18 incidents now, 14 then
- different checksums on sources, incidents and evidence

This audit didn't cause it; something used the test backend between the two audits. The production `safety_monitor` matches every earlier baseline.

**Other checks:**
- **`best.pt`:** SHA256 `949868ad…3f23`, unchanged.
- **Environment:** no packages installed and site-packages untouched since 2026-12-02. The count reads 53 with `pip list --format=freeze`; the earlier 52 came from a different counting method. pi-heif is absent and PyYAML absent; YAML was parsed with a small built-in reader.
- **Python cache:** all Python ran with `-B -I`, and no `__pycache__` was written into `runs/M5` or `dataset/`.
- **Services:** untouched. The backend on :8000 and Vite on :5173 both still answer 200.
- **No model inference, training, remapping or integration.**

## Files created
`runs/M5/roboflow_v5_audit_20261203_194451/` (582 MB):
- `extracted/` (19,349 files, unmodified archive contents; the three identical `data.yaml` entries written once)
- `archive_check.json` (the first check, which refused extraction because of duplicate names) and `extraction_log.json`
- `scripts/archive_check_v5.py`, `scripts/extract_v5.py` and `scripts/audit_v5.py`
- `audit_results.json` (V5 results plus V9 recomputed with identical code)
- `v5_to_v9_image_matches.csv` (every V5 image, its V9 counterpart and the label difference)
- `suspect_person_without_head_label.csv` and `suspect_person_without_torso_label.csv`
- `contact_sheets/` with 17 sheets:
  - random images: `random_train`, `random_valid`, `random_test`
  - five class sheets
  - two suspicion sheets
  - `near_duplicates_cross_split`
  - `overlap_with_old_dataset`
  - `v5_only_images`
  - `v5_vs_v9_label_differences`
  - `v9_only_images`
  - `highest_black_area`
  - `lowest_sharpness`
- `ATTRIBUTION.md`
- `V5_DATASET_AUDIT_REPORT.md`

A temporary folder outside the project holds two helper analyses and one extra contact sheet of V5-only no-helmet images. They aren't deliverables.
