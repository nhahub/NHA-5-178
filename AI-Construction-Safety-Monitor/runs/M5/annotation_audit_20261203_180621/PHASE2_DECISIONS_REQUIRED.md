# M5 Phase 2: decisions required

Each decision lists a proposed default. Until a decision is approved, reviewers use the default: in most cases that means recording the case as `uncertain` with a case tag, so the pilot measures how often it occurs instead of the policy guessing.

## Policy decisions (`ANNOTATION_POLICY_PROPOSAL.md`)

| ID | Question | Why it is open | Proposed default |
|---|---|---|---|
| **D1** | **Annotation scope:** must every assessable person carry both a head label and a torso label (exhaustive), or is each image judged only for the attributes it already carries? | 39% of images have head labels only and 21% torso labels only, yet both body regions are visible. This is the largest probable source of "missing" labels. | During the audit, record completeness separately for heads and torsos in every image. Choose the benchmark standard after the pilot. |
| D2 | Do soft caps, hats, hoods, headscarves or bicycle and motorcycle helmets count as Helmet, NoHelmet, or neither? | No documented convention. Phase 1 found Helmet↔NoHelmet confusions on caps. | `uncertain`, tagged `soft_headwear` or `non_hard_hat_helmet` |
| D3 | Do hi-vis jackets or coveralls with reflective strips count as Vest? Does bright ordinary clothing without strips count as NoVest? | Observed Vest labels include dark garments with strips, but no rule covers coveralls or bright clothing. | `uncertain`, tagged `hivis_non_vest_garment` or `vest_like_clothing` |
| D4 | Minimum assessable size | No convention; many labels are under 1% of the image. | "Decidable at native resolution and 100% zoom"; set a pixel threshold from the pilot's recorded sizes |
| D5 | Box extent: visible part only, or the estimated full extent? Do head boxes include the face? | Observed practice: whole-head boxes including the face; torso boxes from shoulders to hips; whole-body NoVest boxes are occasional. | Head boxes include the face; boxes cover the visible extent only. Whole-body torso boxes are tagged `whole_body_box`, not corrected. |
| D6 | Back views: confirm NoHelmet and NoVest are decidable from behind | Observed labels include back views; the earlier example 00637 was ambiguous. | Decidable when the relevant region is visible |
| D7 | Who gets labelled: every real person (observed practice), workers only, or also people in posters, screens and reflections? | Officials in suits are labelled in practice. | Every real person; people in posters, screens and reflections are not labelled (`not_applicable`) |

## Process decisions

| ID | Question | Proposed default |
|---|---|---|
| D8 | Reviewers: who are reviewer 1, reviewer 2 and the adjudicator? | Two team members review independently; the project owner adjudicates. |
| D9 | Agreement bar after the pilot | Cohen's κ ≥ 0.6 on `review_status`; below that, revise the policy and repeat the pilot disagreements. |
| D10 | Frame: test-clean only for now, or also valid and train? | Test-clean only. Valid and train audits come later, because any label change there affects training and model selection. |
| D11 | Prediction rows to review | Option B: every unmatched prediction above 0.25, plus NoHelmet/NoVest between 0.10 and 0.25. That is about 342 PRED rows for the 100 images, against about 420 if every class is shown from 0.10. Helmet and Vest predictions between 0.10 and 0.25 still appear in the render, but need no row. |
| D12 | Two-pass viewing (GT first, predictions second) to reduce anchoring on the model | Yes |
| D13 | Rows already viewed in the provisional Phase 1 review (e.g. 02707, 02617, 00288, 08406) | Keep them if sampled. The provisional review notes are not shown to the reviewers. |

## Stage B package (needs explicit approval)

| Item | Proposal |
|---|---|
| Output directory | `runs/M5/annotation_audit_20261203_180621/` (the same new folder) |
| New files | `review_manifest.csv` (100 rows; pilot marked); `review_sheet_pilot.csv` and `review_sheet_main.csv` (template prefilled with the IMAGE, GT and PRED rows; about 160–170 and about 590–650 rows under option B); `review_images/originals/` (100 byte-identical copies); `review_images/gt/` (100 GT-only renders); `review_images/pred/` (100 prediction-only renders); `review_images/index.html` (optional); `scripts/build_review_package.py` |
| Selected images | 100, including the 20-image pilot (breakdown in `REVIEW_SAMPLING_PLAN.md` §3–4) |
| Visualisation | Three separate files per image. GT and predictions are never drawn together; boxes have distinct styles and IDs; every render has a legend. |
| Estimated disk | About 40–50 MB |
| Existing files touched | None. Originals are copied and checked by SHA256; dataset, labels, checkpoint, databases and Phase 1 outputs are read-only. |
| Time and resources | CPU only, under 2 minutes, no model inference: every prediction comes from Phase 1's `predictions_raw.json`. |

## Not proposed in this phase
No label corrections, no new split, no re-scoring, no retraining, no threshold changes.
