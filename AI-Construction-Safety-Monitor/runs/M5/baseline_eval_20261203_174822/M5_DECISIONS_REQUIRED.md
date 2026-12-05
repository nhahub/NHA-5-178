# M5: decisions required before Phase 2

These are proposals only. None has been carried out. Each one needs the project owner's approval.

## D1. Label policy and adjudication (recommended first)

**Problem.** Many high-confidence NoHelmet and NoVest "false positives" appear to be unlabelled people (provisional review, not human-verified: 15/15 and 13/15 of the top cases). Labelling is also inconsistent within single images. Until this is fixed, measured precision, the threshold analysis and any retraining decision are unreliable.

**Proposal.**
1. Write a one-page class policy that covers:
   - When NoHelmet applies: soft caps, hoods, partly visible or back-of-head views, people too small to judge.
   - When NoVest applies: business clothes, reflective coveralls or jackets, back views, a torso that is not visible.
   - When a person is "not assessable", meaning neither the positive nor the negative label applies.
2. Have a human adjudicate a stratified sample of test-clean that includes:
   - all 87 NoHelmet and 171 NoVest FPs at conf > 0.25
   - all 43 NoHelmet and 36 NoVest FNs
   - about 40 random images
   That is roughly 150–200 images. Record the result as a separate review file. **Do not edit the original labels.**
3. Re-score from `predictions_raw.json`. No inference is needed, so nothing is re-run on the model.

**Decision needed.** Who adjudicates, which policy, and whether the corrected labels become a new versioned "test-clean-v2" benchmark.

## D2. Test-set status

- test-clean is the best available benchmark, but its earlier use is uncertain (an old confusion matrix from an unidentified checkpoint).
- **Decision needed:** accept test-clean as the frozen benchmark for Phase 2 comparisons, with that uncertainty disclosed, or set aside a new holdout built by source.
- If a new holdout is wanted, the grouping should come from the raw provenance, which is not on this machine (`dataset/raw/PPE` is absent). Group by:
  - Roboflow source stem
  - camera recording, using the 1280×720 timestamped frames as one group per recording
  - perceptual-hash clusters at threshold 12 or below
- Its size would depend on new data.

## D3. Operating thresholds (analysis only, no change made)

- The offline analysis shows a flat F1 between 0.20 and 0.40.
- The real constraint is downstream: association and rules use 0.5, which caps NoVest recall entering incidents at about 0.37.
- **Decision needed, after D1:** whether a Phase 2 experiment should study the detector threshold together with `association_min_confidence` and `rules_min_confidence`, using a pre-agreed target, for example a minimum NoVest recall at a maximum false-MISSING rate.
- No threshold should be chosen from the current labels, because precision is biased low.

## D4. Small-object recall (candidate experiment, after D1)

- Recall for objects under 1% of the image is 0.55–0.68 at imgsz 320.
- A Phase 2 offline comparison could test imgsz 416/640 with the same weights, reporting accuracy and latency.
- The historical 640 result on valid was worse overall, so this needs a fresh measurement on test-clean-v2, not an assumption.
- **No retraining is proposed yet.** Consider it only if D1 shows a detector-specific error pattern that persists after the labels are corrected.

## D5. Association benchmark (cannot be measured now)

- The dataset has no person boxes or worker-to-PPE ownership labels, so no association metric was reported.
- **Proposed benchmark:**
  - at least 20 distinct scenes and at least 50 assessable worker instances
  - at least 10 crowded or occluded workers
  - at least 10 independently confirmed missing-PPE instances, covering both NoHelmet and NoVest
  - at least 20 confirmed compliant person-item pairs
- **Labels:** a person box, per-item visible status (PRESENT / MISSING / NOT ASSESSABLE), and the ID of the owning person for each PPE box.
- **Metrics to define:**
  - person recall at IoU 0.5
  - ownership precision among assigned PPE boxes
  - per-item status accuracy on assessable items
  - UNKNOWN rate
  - false-MISSING count and rate on confirmed compliant items
  - missed-MISSING rate
- **Gates** (from the earlier audit, still to be agreed): person coverage ≥ 90%, ownership ≥ 95% among assigned boxes, zero false MISSING on at least 20 confirmed compliant examples.
- **Decision needed:** approve the benchmark definition and who annotates it.

## D6. Housekeeping (optional)

- Record the provenance of `runs/detect/runs/PPE/test_evaluation/` (which checkpoint produced it), or label it explicitly as "unidentified checkpoint, not best.pt".
- Note that `fix_split_leakage.py`'s move of 00721 into train did not survive the later re-split, because `split_dataset.py` re-groups from the raw data.
