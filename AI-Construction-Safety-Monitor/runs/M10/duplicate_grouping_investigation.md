# M10 Phase A: Duplicate incident grouping (5-second window), read-only investigation

Date: 2026-12-05 (times UTC). Audience: Omar (project owner).

**Status: Phase A complete. Work is STOPPED before Phase B/C because of an unexpected incident status change (section 0).** No code was changed, no backup was needed, and no request other than GET and read-only `SELECT`s was sent.

---

## 0. Blocker: test incident review statuses changed after M9

M9 ended at about 00:58 UTC with test-database statuses of **10 confirmed, 52 unverified**. At 01:09 UTC the test database showed **18 confirmed, 4 dismissed, 40 unverified**. There are still 62 incidents (max id 62).

There were 12 changes, all `POST /incidents/{id}/confirm|dismiss` returning 200 in the test backend's access log. Each was preceded by a browser CORS preflight (`OPTIONS`) from the dashboard.

| Reviewed at (UTC) | Incident | Source | New status | Reviewer | Note |
|---|---|---|---|---|---|
| 01:00:54 | 55 | 10 | confirmed | Unnamed reviewer (dashboard) | — |
| 01:00:59 | 50 | 10 | confirmed | Unnamed reviewer (dashboard) | — |
| 01:01:04 | 39 | 10 | confirmed | Unnamed reviewer (dashboard) | — |
| 01:01:09 | 40 | 10 | confirmed | Unnamed reviewer (dashboard) | — |
| 01:01:14 | 31 | 10 | confirmed | Unnamed reviewer (dashboard) | — |
| 01:01:18 | 32 | 10 | confirmed | Unnamed reviewer (dashboard) | — |
| 01:01:25 | 27 | 9 | **dismissed** | Unnamed reviewer (dashboard) | — |
| 01:01:30 | 34 | 10 | confirmed | Unnamed reviewer (dashboard) | — |
| 01:01:36 | 29 | 9 | **dismissed** | Unnamed reviewer (dashboard) | — |
| 01:01:42 | 25 | 9 | **dismissed** | Unnamed reviewer (dashboard) | — |
| 01:04:19 | 24 | 9 | confirmed | **seif** | SUPERVISOR |
| 01:05:03 | 22 | 9 | **dismissed** | **seif** | SUPERVISOR |

**Why this was not caused by the M9/M10 test runs:**
- The M9 demo script blocked, at the browser protocol level, every write request except one `POST /videos` and one `POST /videos/{id}/annotated`, and it had finished by 00:58.
- Since then, only GET requests and read-only `SELECT`s were sent.
- The reviewer name and note on #24 and #22 were typed by a person.

**Unchanged:**
- The real database: checksums `706998875 / 3746802015 / 3204235448 / 2537886794`. Incident #3 is `confirmed`, reviewed 2026-12-02 22:30:34.
- All other test rows: 24 jobs, 10 sources, 62 incidents.

**Needed from you:**
1. Confirm that these 12 reviews were yours.
2. Confirm that the new baseline is **18 confirmed, 4 dismissed, 40 unverified**. Phases B–E would then preserve exactly that.

---

## 1. Current incident creation architecture (video)

| Step | Code | Detail |
|---|---|---|
| 1. Frame sampling | `monitoring/video.py` `sample_indices`, `process_capture` | Every frame is decoded; frames are selected at 2 fps (`SAMPLE_FPS`) by timestamp: `index / source_fps`, the first frame at or after each 0.5 s step. At 25 fps that is frames 0, 13, 25, 38, 50, … Frame errors are recorded per frame |
| 2. Detection | `PPEPipeline.analyze` (person YOLO, then PPE YOLO, then `monitoring/association.py`) | Per frame: `people[]`, each with `person_id`, `person_box`, `helmet_status` / `vest_status` (`PRESENT` / `MISSING` / `UNKNOWN`), associated PPE and explanations |
| 3. Report | `processing/video_worker.py` `_process` | Writes `results.json` next to the upload, then calls `persist_video_incidents` |
| 4. Rules | `safety_rules/ppe_rules.py` `evaluate_report` + `PPERules.process` | Turns frames into incident candidates (below) |
| 5. Storage | `db/persistence.py` `persist_incidents` | One transaction per video; evidence JPEG of the **candidate's own frame**; `dedup_key`; status `unverified_model_output` |
| 6. Job summary | `video_worker._process`, `db/video_jobs.py` | `incidents_detected` = candidates from rules, `incidents_created`, `incidents_already_recorded` |

`db/ingest_video.py` (command-line ingest of a saved `results.json`) uses exactly the same steps 4–5.

### 1.1 Rules engine (`PPERules`)

- **Incident condition.** A person's `<kind>_status` is `MISSING`, there are no association explanations, there is at least one negative detection (NoHelmet/NoVest) with confidence ≥ 0.5, and no positive detection ≥ 0.5.
- **Episode de-duplication (existing).** A worker "track" continues only from the **adjacent sampled frame**, and only if the person box has IoU ≥ 0.5 with exactly one previous box and that previous box is matched by exactly one current person. For each track, an incident is emitted only when a kind becomes active; while it stays active in consecutive frames, nothing more is emitted.
- **Resets: all tracks end and new track IDs are issued.** This happens on a frame error, a frame without a valid people list, a timestamp that does not increase, or a sampling gap larger than one interval. The track counter is never reused within one evaluation.

## 2. Exact source of the duplicate records

The rules were replayed read-only on every `results.json` under `runs/test_env/uploads`. For the 31-second video (job `74f0bdcc`, source 10), the rules emit **33 candidates**, and every one was stored as an incident. They have two causes:

| Cause | Example (job `74f0bdcc`) | Count |
|---|---|---|
| **A. Status flicker on the same track.** The status goes MISSING, then UNKNOWN (or no confident negative), then MISSING, so the episode ends and restarts | track 3 vest at 2.00, 4.00, 5.00, 7.00 s; track 2 helmet at 1.00, 3.52, 5.00 s; track 13 helmet at 13.52, 16.52 s; track 32 helmet at 26.00, 28.52 s, and vest at 26.52, 28.52 s; track 34 helmet at 27.52, 29.00 s | **9** of the 33 are repeats on the same track within 5 s |
| **B. Track breaks.** The same physical worker gets a new track ID because the box moved too much between samples (IoU < 0.5), two boxes competed for one match (ambiguity), or the person left the frame | tracks 13 → 18 → 22 → 24 …; the person in the 1092-px-wide frame moves fast and the camera pans | the remaining repeats |

Second example: the 4K 16-frame video (sources 7/8, `EL_LOLO.mp4`). Track 2 vest at 0.00, 2.52, **5.00** and 7.00 s, all from the same worker flickering between MISSING and UNKNOWN. That is 4 incidents for one continuous violation.

**`person_id` is not an identity.** It is the detector's per-frame index, and the same worker changes `person_id` from frame to frame (for example, track 3 is `person_id` 3, then 2, then 1). The only cross-frame identity is `dedup_person_id` (the track ID above).

## 3. Worker identity mechanisms available

| Mechanism | Stable across frames? | Usable for grouping? |
|---|---|---|
| `person_id` | **No** (detector order per frame) | No |
| `dedup_person_id` (track ID) | Yes, **within one continuous track**: adjacent sampled frames, unique mutual IoU ≥ 0.5, no reset | **Yes, but only within a track.** This is the only verified identity rule the system has |
| Appearance re-identification, a tracker such as ByteTrack, face or badge | Not present | No (it would be new detection logic, out of scope) |

**Conclusion.** Identity is reliable enough to group **candidates of the same track**, which fixes cause A. It is **not** reliable enough to join different tracks (cause B). Joining tracks "because they are close in time and of the same type" is exactly the unsafe merging that was ruled out: two workers in the same frame region within 5 s would be merged. **Attempting cause B is not recommended.**

## 4. Existing de-duplication behaviour

1. **Within one evaluation:** the episode logic of section 1.1.
2. **In storage:** `dedup_key = SHA-256(source fingerprint | frame index | type | rounded person box)` with a **UNIQUE** constraint (`incidents.dedup_key`). Re-processing the same video (same bytes, so the same fingerprint, so the same `sources` row) recreates identical keys, and those candidates are reported as "already recorded". This is why the M9 demo showed "0 new · 1 already recorded".
3. **Concurrency:** `persist_incidents` runs in one transaction. On `IntegrityError` (another writer stored the same source or key first) it removes the images it wrote and retries once, after which the keys are duplicates. Sources are unique by fingerprint. The video worker claims jobs with a conditional status transition (`claim_next`), so one job is processed once.
4. **Keys used:** source fingerprint, frame number, violation type and person box. **Not** the job, not the track ID, and not time windows.
5. **Image Detection** (`api/main.py analyze_image`) uses `PPERules.process` on one frame with a fresh rules object. There are no cross-frame episodes there, so a time window cannot apply. **It does not need to change.**

## 5. Recommended grouping policy

Implement it as a **pure post-processing step on the rules output**, inside the video incident path only. `ppe_rules.py`, the detection pipeline and the image path stay unchanged.

- **Grouping key:** `(evaluation run, dedup_person_id, ppe_type)`.
  - The evaluation run is one job's `results.json`, so different jobs and different sources are never compared.
  - Grouping happens before storage, per call.
- **Window:** 5.0 s, **anchored on the group's first occurrence**. A candidate joins the open group for its key when `0 ≤ t − t_first ≤ 5.0 s`. **This is inclusive**: exactly 5.00 s joins, and with 1e-6 s tolerance for floating point the next sampled frame (5.52 s) does not.
  - A candidate outside the window starts a new group, and so a new incident, and becomes the new anchor.
  - Anchoring on the first occurrence means one incident never covers more than 5 s of repeated *episode starts*. That is the literal reading of "timestamps fall within the 5-second window".
  - A gap-based alternative would merge while repeats keep arriving within 5 s of the *previous* one, so one incident could stretch indefinitely. It merges more and is less conservative. **Not recommended without your explicit choice.**
- **Kept candidate:** the **first occurrence**, unchanged: frame, timestamp, person box, confidence, evidence boxes and evidence image. Later candidates in the group are not stored, so no evidence is overwritten.
- **Missing or invalid identity:** if `dedup_person_id` is missing or not an integer, the candidate is never grouped; it is kept as its own incident.
- **Status:** unchanged, `unverified_model_output`. Nothing is confirmed or dismissed.
- **Subsequent occurrences:** the schema has no fields for last occurrence, occurrence count or frame list. **Without a migration they cannot be stored with the incident.** The proposal is to:
  1. return them in the internal summary (`candidates_from_rules`, `grouped_candidates`);
  2. log one INFO line per grouped candidate (job, track, type, first and grouped frame and time).

  Storing them would need a schema change and approval.
- **Job counts:** `incidents_detected` becomes the number of **grouped** incidents, so `incidents_created + incidents_already_recorded = incidents_detected` still holds. The API fields and their types are unchanged. The raw candidate count goes to the log only.

**Effect on existing data** (replay only, nothing written):

| Video | Rules candidates | After grouping |
|---|---|---|
| 31-second video (source 10) | 33 | **24** |
| `EL_LOLO` / `01_36_37` (sources 7/8) | 4 | **2** (0.00 + 2.52 + 5.00 s grouped; 7.00 s new) |
| `8964295` (source 4) | 1 | 1 |
| `02_14_14` | 0 | 0 |

The remaining 24 incidents for the 31-second video are caused by track breaks (cause B), which this policy deliberately does not merge.

**Re-processing a video stored before grouping** yields a *subset* of its old candidates with identical dedup keys, so it is reported as all "already recorded" and creates no new rows. The old extra incidents stay as they are; existing records are never modified.

## 6. Edge cases

| Case | Behaviour under the proposal |
|---|---|
| Worker disappears and reappears | The rules end the track (no IoU match) and issue a new ID, so **not grouped** (identity is not verified) |
| Two workers close together | IoU ambiguity means the rules issue new IDs instead of guessing, so not grouped. Residual risk: an unambiguous but wrong IoU match (identity swap) is inherited from the existing rules |
| Several workers, same rule, same time | Different track IDs, so separate incidents |
| One worker, helmet and vest missing | Different `ppe_type`, so separate incidents |
| Violation disappears and returns on the same track | Grouped if within 5 s of the first occurrence; otherwise a new incident |
| Different sampling intervals or gaps | A gap larger than one interval resets tracks, so not grouped across gaps |
| Processing errors | A frame error resets tracks, so not grouped across errors |
| Repeated processing (same video) | Same candidates and same keys, so "already recorded" (existing storage rule) |
| Concurrent requests | Grouping is deterministic and per job; storage uniqueness plus retry prevents duplicate rows |
| Different jobs, same original video | Grouping never crosses jobs. Storage de-duplication by content still applies (existing behaviour, as in M9) |
| Non-increasing timestamps | Not grouped (`t − t_first < 0`) |

## 7. Files that would change (after backup and SHA-256)

| File | Change | Current SHA-256 |
|---|---|---|
| `src/safety_rules/incident_grouping.py` | **new**: `GROUPING_WINDOW_SECONDS = 5.0`, `group_incidents()` (pure, no I/O) | — |
| `src/processing/video_worker.py` | call `group_incidents` in `persist_video_incidents`; log grouped candidates; summary counts | `879b4c7709dbbced766f873440b24099fd5485a85c828646b70abcbd12853b2e` |
| `src/db/ingest_video.py` | the same call, so the command-line ingest stays identical to the worker | `e4ef3a4f02bb26b4b83663f1c2ec442677438812f4fa06c57ba8d01e727a7ebd` |
| `tests/test_incident_grouping.py` | **new** | — |

**Not changed:**
- `ppe_rules.py` `2398bb10…`
- `persistence.py` `23b6ef2e…`
- `models.py` `513fd4dc…` (no schema change, **no migration**)
- `api/main.py` `9dfcb267…` (image path)
- the frontend
- the retention code
- models and datasets

**No database migration is needed.**

## 8. Proposed tests

**Unit tests** (pure function and rules replay):
- same track and type within 5 s → 1 incident;
- the exact 5.00 s boundary (inclusive) and 5.52 s (new);
- the anchor stays on the first occurrence: 0, 3 and 6 s give 2 incidents;
- different tracks, or different types → separate;
- missing, `None`, boolean or string identity → never grouped;
- disappearance and reappearance, a frame error and a sampling gap → separate (via `evaluate_report`);
- two workers simultaneously → 2;
- non-increasing time → not grouped;
- input is not mutated and order is preserved.

**Database tests** (temporary SQLite from `db_support`, or a `*_test` server):
- flicker → 1 stored incident;
- re-ingest → 0 new;
- two sources with the same pattern → separate;
- two jobs (different files) → separate;
- concurrent ingest of the same report from two threads → 1 row;
- fixture incidents set to confirmed and dismissed keep their status and review fields after grouping ingests;
- `incidents_detected = created + already recorded`.

**Integration on `safety_monitor_test`:** no video in the project is new to the test database, so clips would be cut with OpenCV from the stored copy of the 31-second test video (read-only, written to a temporary folder as MJPG AVI) to get new fingerprints:

| Clip | Purpose |
|---|---|
| 2–8 s | repeated violation |
| 0–2 s | two workers, same rule |
| 18–20 s | one worker, two rules |
| 12–21 s | repeats more than 5 s apart |
| 10–12 s | no violations |

Plus a re-upload of one clip to show that repeated processing adds nothing. Re-encoding can shift detections slightly, so each clip's outcome would be reported as measured, with an offline replay showing the ungrouped count for comparison.

## 9. Can it be done without a migration?

**Yes.** Grouping filters candidates before storage. The kept candidates are stored exactly as today. Only the "last occurrence / occurrence count" details cannot be persisted without a schema change; they would be logged instead.
