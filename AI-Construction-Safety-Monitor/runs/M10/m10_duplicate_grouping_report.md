# M10 Report: Duplicate incident grouping (5-second first-occurrence window)

Date: 2026-12-05 (times UTC). Audience: Omar (project owner).

**Result:**
- The approved grouping is implemented in the video incident path and verified by:
  - 30 new automated tests;
  - the full backend suite (228 tests) and the frontend suite (112 tests), plus the production build;
  - five isolated integration clips run through the dashboard on `safety_monitor_test`.
- All 62 existing test incidents are unchanged in every column.
- The real database and Incident #3 are untouched.
- The original video is unchanged.
- No retention cleanup ran.

**Duplicate grouping is NOT fully solved.** It removes repeats on the *same unbroken track*. When the tracker loses a worker and issues a new track ID, the result is still a separate incident, by design (section 19).

---

## 1. Final investigation verification (Phase A)

Every file named in `runs/M10/duplicate_grouping_investigation.md` was re-hashed before editing. All are identical to the investigation:

| File | SHA-256 |
|---|---|
| `ppe_rules.py` | `2398bb10…` |
| `persistence.py` | `23b6ef2e…` |
| `video_worker.py` | `879b4c77…` |
| `ingest_video.py` | `e4ef3a4f…` |
| `models.py` | `513fd4dc…` |
| `api/main.py` | `9dfcb267…` |

The flow was re-traced and the conclusions still hold:

| Step | Code | Result of the trace |
|---|---|---|
| 1. Sampling | `monitoring/video.py` `sample_indices` | 2 fps, timestamp = frame index / fps |
| 2. Detection | `PPEPipeline.analyze` | per-frame `people[]`; `person_id` = detector order |
| 3. Track IDs | `PPERules.process` | `dedup_person_id`: adjacent sampled frames, unique mutual IoU ≥ 0.5; new IDs after any reset; never reused |
| 4. Rule output | `evaluate_report` | episode starts per track and type; resets on errors, gaps, non-increasing time and absence |
| 5. Candidates | the rules' incident list | the grouping step is inserted **here** |
| 6. Existing de-duplication | `persistence.dedup_key` (UNIQUE) | fingerprint, frame, type, box |
| 7. Persistence | `persist_incidents` | one transaction; IntegrityError retry |

The grouping step fits between steps 5 and 7 without changing:
- the rules engine;
- Image Detection (`api/main.py` runs `PPERules.process` on one frame and never calls `evaluate_report`);
- the schema;
- review functionality;
- Annotated Video rendering (it draws `results.json` detections, not incidents);
- retention.

The approved baseline at the start, 01:19 UTC:

| Database | State |
|---|---|
| Test | 62 incidents: **18 confirmed, 4 dismissed, 40 unverified**. Checksums: sources `3123465292`, incidents `1769574310`, evidence `1934943643`, video_jobs `2757955198`. Counts 10 / 62 / 62 / 24 |
| Real | Checksums `706998875 / 3746802015 / 3204235448 / 2537886794`. Counts 5 / 19 / 19 / 6. Incident #3 `confirmed`, reviewed 2026-12-02 22:30:34 |

## 2. Root causes of duplicate incidents

| Cause | What happens | Effect of M10 |
|---|---|---|
| **A. Status flicker on the same track** | A worker's MISSING status turns UNKNOWN (or loses confident negative evidence) for one or more samples, then returns, and the rules start a new episode and a new candidate | **Grouped** when within 5 s of the first occurrence |
| **B. Track breaks** | The tracker loses the worker: the box moved too much (IoU < 0.5), a match was ambiguous, the worker left the frame, or a frame error or sampling gap occurred. A new track ID is issued, so the result is a new candidate | **Not grouped** (no verified identity across tracks) |

## 3. Exact grouping policy implemented

Code: `src/safety_rules/incident_grouping.py`, `group_incidents()`. It is applied to the output of `evaluate_report` for **one** job's results.

- **Key:** (same evaluation, so same job and source) + **same valid track ID** (`dedup_person_id`, an `int`, not a `bool`) + **same violation type**.
- **Window:** fixed, **5.0 s from the first occurrence**. It is never extended by later occurrences. The first candidate outside the window starts a new incident and becomes that window's anchor.
- **Never grouped:**
  - different track IDs;
  - different types;
  - different jobs or sources (each call sees one job only);
  - a missing, `None`, boolean, string or float track ID;
  - a candidate earlier than its anchor.
- **`person_id` is never used**, and neither are box proximity or time alone.
- **Kept incident:** the first occurrence, **unchanged**: its frame, timestamp, person box, confidence, evidence boxes and evidence image. Grouped candidates are not stored, so nothing is overwritten.
- **Status:** new incidents are `unverified_model_output`, exactly as before. Nothing is confirmed or dismissed.
- **Later occurrences:** returned in the internal summary (`grouped_candidates`, `candidates_from_rules`) and logged with one INFO line each on logger `safety_monitor.video`. Nothing is stored in the database, and the schema is unchanged.
- **Job counts:** `incidents_detected` is now the number of grouped incidents, so `created + already recorded = detected` still holds. The API fields are unchanged.
- **Timing:** grouping runs after processing, on finished results. It does not delay inference, frame processing or playback.

## 4. Exact 5-second boundary

The window is **inclusive**: `0 ≤ t − t_first ≤ 5.0 s`, with a 1e-6 s float tolerance, far below one frame.

| Seconds after first | Result |
|---|---|
| exactly 5.00 | **grouped** |
| 5.04 (next frame at 25 fps) | **new incident** |
| 5.033 (30 fps) | **new incident** |
| 5.5 (next 2 fps sample) | **new incident** |

This is verified by unit tests, by a rules replay, and **on real video**: in clip 1, track 3's vest at exactly +5.00 s was grouped (section 12).

## 5–7. Files changed, backups and hashes

Backups (made with `cp -n` before editing): `runs/M10/backup_20261205/` plus `SHA256SUMS.txt` (backup = original).

| File | Change | Original SHA-256 | Modified SHA-256 |
|---|---|---|---|
| `src/safety_rules/incident_grouping.py` | **new**, 59 lines | — | `2ccc241f57624e0a2c336dc5587b3c718195dd17be55d9024c14365c4420b702` |
| `src/processing/video_worker.py` | `persist_video_incidents` calls `group_incidents` and logs grouped candidates via a new `log_grouped`; two summary keys; one import; one docstring line. 1 line replaced, 15 added | `879b4c7709dbbced766f873440b24099fd5485a85c828646b70abcbd12853b2e` (backup: `runs/M10/backup_20261205/src/processing/video_worker.py`) | `9eb92d3c762eefe9d9d36e1015f3227cb809b8d7866cd9bea9f29fec1198d234` |
| `src/db/ingest_video.py` | the same grouping call, so the command-line ingest stores what the worker stores; two summary keys; docstring | `e4ef3a4f02bb26b4b83663f1c2ec442677438812f4fa06c57ba8d01e727a7ebd` (backup: `runs/M10/backup_20261205/src/db/ingest_video.py`) | `a2e46b5a6ea1703ce735877a86b12c15e12168c2bf6998fb92c275438861cd7c` |
| `tests/test_incident_grouping.py` | **new**, 30 tests | — | `a991bbed660facc35be140df3b2c043e315a34d4c3d4398030bf2bcc08c22794` |

**Verified unchanged after all testing:**

| File | SHA-256 |
|---|---|
| `ppe_rules.py` | `2398bb10…` |
| `persistence.py` | `23b6ef2e…` |
| `models.py` | `513fd4dc…` |
| `api/main.py` | `9dfcb267…` |
| `api/incidents.py` | `04f4e266…` |
| `repository.py` | `eb59071f…` |
| `annotated_video.py` | `a4bce475…` |
| `annotated_retention.py` | `c7d6c63f…` |
| `api/annotated_videos.py` | `9dba1adc…` |
| `monitoring/video.py` | `358d9502…` |
| `association.py` | `28fb004a…` |
| `ppe_pipeline.py` | `a1b5009e…` |
| `best.pt` | `949868ad…` |
| `yolov8n.pt` | `f59b3d83…` |
| `startup_guard.py` | `1787b606…` |

No frontend file changed. No schema change and no migration.

## 8. Tests added and results

`tests/test_incident_grouping.py`: **30 tests, all OK.**

The grouping tests use either the pure function or the unchanged rules engine replaying synthetic reports. The storage tests use `db_support`'s temporary SQLite database. Every incident used was created by the test itself in that temporary database.

| Required case | Test(s) | Result |
|---|---|---|
| Same worker and violation within 5 s → one | `test_same_track_same_type_within_window_is_one_incident`, `test_flicker_on_one_track_within_window_is_one_incident` | OK |
| Exactly 5.00 s → grouped | `test_exactly_five_seconds_is_grouped_inclusive`, `test_boundary_on_real_sampling` | OK |
| After 5 s → new incident | `test_after_five_seconds_starts_a_new_incident`, `test_boundary_on_real_sampling` (5.5 s) | OK |
| Repeats don't extend the window | `test_window_is_fixed_from_first_occurrence_not_extended` (0, 3, 6, 9, 11.5 s → 0, 6, 11.5), `test_repeats_do_not_extend_the_window` | OK |
| Different workers → separate | `test_different_tracks_are_never_grouped`, `test_person_id_is_not_used_as_identity` | OK |
| Same worker, different violations → separate | `test_different_types_are_never_grouped` | OK |
| Different jobs → separate | `test_two_evaluations_are_independent`, `test_different_sources_and_jobs_are_never_grouped_together` | OK |
| Different sources → separate | `test_different_sources_and_jobs_are_never_grouped_together` | OK |
| Missing or invalid track ID → never grouped | `test_missing_or_invalid_track_ids_are_never_grouped` (None, True, False, "3", 3.0, [3], key absent; invalid never joins a valid group) | OK |
| Same valid track after a gap → follow the track | `test_same_valid_track_after_a_gap_follows_the_track` | OK |
| Disappearance or tracking loss → new ID → separate | `test_disappearance_ends_the_track_so_reappearance_is_separate`, `test_tracking_loss_gives_new_track_and_separate_incident` | OK |
| Two workers simultaneously → two | `test_two_workers_simultaneously_are_two_incidents` (detector order swaps; tracks don't) | OK |
| Helmet and vest on one worker → two | `test_one_worker_missing_helmet_and_vest_is_two_incidents` | OK |
| Processing errors and sampling gaps → no false grouping | `test_processing_error_prevents_grouping`, `test_sampling_gap_prevents_grouping` | OK |
| Repeated processing → no duplicates | `test_repeated_processing_creates_no_new_rows` | OK |
| Concurrent creation → no duplicates | `test_concurrent_processing_of_the_same_video_creates_no_duplicates` (two threads, barrier; 1 source, rows = grouped count, one call creates all, the other 0) | OK |
| Existing confirmed and dismissed → unchanged | `test_existing_confirmed_and_dismissed_incidents_are_unchanged` (fixture incidents in the temporary DB; status, reviewer, time, note, key, frame and evidence unchanged after reprocessing and a new ingest) | OK |

Also tested:
- the first occurrence is kept as the same object, and the input is not modified;
- the output is an ordered subset of the rules output;
- the worker path stores only the first occurrence, with an existing evidence file, and logs 2 grouped lines;
- the ingest path matches the worker path;
- the window constant is 5.0;
- an invalid window is refused.

## 9–11. Full test suites and build

| Suite | Command | Result |
|---|---|---|
| Backend | `python -B -m unittest discover -s tests` (all `SAFETY_*` database and storage variables unset, so temporary SQLite) | **Ran 228 tests, OK (skipped=1)**, exit 0. 228 = 198 before + 30 new |
| Skipped | `test_annotated_retention…test_file_symlink_inside_a_job_folder_blocks_the_folder` | Windows needs a privilege to create file symlinks. The same rule is covered by the junction test (M9) |
| Frontend | `vitest run` | **11 files, 112 tests passed**, 0 skipped |
| Production build | `vite build` into the session scratchpad, so the project's `frontend/dist` was not overwritten | **OK** (327 kB JS, 35.5 kB CSS) |

There was no change in `src`, `tests`, `runs/test_env`, `runs/uploads`, `runs/evidence` or `videos` from the test runs apart from `__pycache__`.

## Test backend restart (Phase E)

| Check | Result |
|---|---|
| Before: guard SHA-256 | `1787b6065ad9…` (verified, also printed in the launch log) |
| Before: launch configuration | the same as M9: `safety_monitor_test` at 127.0.0.1:3306, `runs/test_env/{uploads,evidence,annotated}`, `SAFETY_ANNOTATED_VIDEO=1`, `SAFETY_TEST_DB_URL` and `SAFETY_ANNOTATED_RETENTION_DAYS` unset |
| Before: no work interrupted | 24/24 jobs completed; 5/5 annotated outputs ready; no `.part` files |
| Restart | Stopped only PID 36448 (identified as `uvicorn src.api.main:app … --port 8000`, no children). Started **PID 31392** through `runs/M9/startup_guard.py` (`ALL STARTUP CHECKS PASS`) plus the annotated check (`PASS SAFETY_ANNOTATED_DIR…`, `PASS SAFETY_ANNOTATED_VIDEO=1`) |
| After: health | `healthy, models_loaded true, database ok` |
| After: database connections | the only backend connection (`netstat` + `PROCESSLIST`) is on `safety_monitor_test` |
| After: Annotated Video | `enabled: true` |
| After: real database | checksums identical; Incident #3 untouched |
| After: 62 incidents | id, status, reviewer, time, note and dedup key **identical** to the baseline (diff empty) |

## 12. Integration results (Phase D + F)

**Clips:** cut with OpenCV from the stored copy of the 31-second test video, `runs/test_env/uploads/74f0bdcc…/WhatsApp_Video_2026-12-05_at_02_22_58.mp4`.
- SHA-256 `8217047cc022…`, 5,270,198 B.
- The original was opened read-only. Its SHA-256, size and modification time are **identical before, after clip generation, and at the end**.
- The clips are MJPG AVI files written only to the session scratchpad (`…/scratchpad/m10/clips/`).
- None of their fingerprints existed in the test database.

**Upload:** through the dashboard (`#/videos`) in headless Chrome, at the protocol level allowing only GET/HEAD/OPTIONS and at most 6 `POST /videos`. Six were made; nothing was blocked because nothing else was attempted. Backend log: exactly 6 `POST /videos 202` since the restart and **no confirm or dismiss**. 0 browser console errors.

**Expected outcomes:** for each job, its `results.json` was replayed read-only to list the rules candidates ("raw") and what grouping keeps. The stored rows were matched by dedup key.

| # | Clip (source frames) | Job | Frames | Raw candidates | Stored (new) | Grouped | Scenario verdict |
|---|---|---|---|---|---|---|---|
| 1 | `c1_repeat_same_track` (50–199, 6 s) | `b8a66592` | 12/12, 0 errors | 11 | **7** (#63–69, source 11) | 4 | **PASS.** Track 3 vest at 0.00, +2.00, +3.52 and **+5.00 s** gives **one** incident (#67, frame 0); track 4 helmet 1.52, +1.48 s gives one (#69) |
| 2 | `c2_two_workers_same_rule` (0–49) | `1762df90` | 4/4, 0 errors | 6 | **5** (#70–74, source 12) | 1 | **PASS.** Missing helmet on tracks 1, 2 and 4 in the same frame gives **three separate incidents** (#70, #71, #73); track 2's repeat at +1.52 s is grouped |
| 3 | `c3_one_worker_two_rules` (450–499) | `2e20e9bd` | 4/4, 0 errors | 4 | **4** (#75–78, source 13) | 0 | **PASS.** Track 2 helmet **and** vest gives **two incidents** (#76, #77); track 1 vest (#75) and helmet (#78) give two |
| 4 | `c4_separated_over_5s` (325–524, 8 s) | `1a9d9168` | 16/16, 0 errors | 9 | **8** (#79–86, source 14) | 1 | **PASS.** Track 2 helmet at 0.52 s (#81), then 3.52 s grouped (+3.00), then **7.00 s, +6.48 s, a new incident** (#86) |
| 5 | `c5_no_violation` (250–299) | `94c17ae6` | 4/4, 0 errors | 0 | **0** (no source row, as designed) | 0 | **PASS** |
| 6 | clip 1 again (repeated processing) | `ed7d6bab` | 12/12, 0 errors | 11 | **0 new, 7 already recorded** (#63–69) | 4 | **PASS.** No duplicate records |

**For all 24 new incidents:**
- **Separation:** job and source are distinct per clip (sources 11–14). Workers are separated by track ID, and `person_id` varied within a track (for example clip 4, track 2 is `person_id` 2 then 1), confirming it was not used. Violation types are always separate.
- **First occurrence:** every stored incident is the first candidate of its group. The stored frame and timestamp equal the first occurrence. The stored rows of each source equal exactly the dedup keys of the kept candidates, so no grouped candidate was stored. Clip 4 frame 88 does have stored rows, but they belong to track 3; the grouped candidate there is track 2's.
- **Evidence:** every row has `evidence_image_path` `source_<id>/<key>.jpg`, and the file exists (7, 5, 4 and 8 images). The dashboard incident pages loaded the evidence image (1092×576).
- **Review status:** all `unverified_model_output`. The dashboard shows "Needs review", with Confirm and Dismiss buttons present but **never clicked**.
- **Dashboard:** the job pages showed processed = expected frames, 0 frame errors and the new / already-recorded counts above. The incident lists filtered by source showed exactly the stored ids.

**Effect on the original videos** (replay only; existing rows are not changed):

| Video | Before grouping | After grouping |
|---|---|---|
| 31-second video | 33 | 24 |
| `EL_LOLO` / `01_36_37` | 4 | 2 (there the boundary at exactly +5.00 s is also grouped) |

## 13. Before/after test database counts

| Table | Before | After | Change | Explanation |
|---|---|---|---|---|
| sources | 10 | 14 | **+4** | clips 1–4 (new fingerprints). Clip 5 had no incidents, so no source row; the clip 1 re-upload reused source 11 |
| incidents | 62 (18 confirmed, 4 dismissed, 40 unverified) | 86 (18 confirmed, 4 dismissed, 64 unverified) | **+24** | 7 + 5 + 4 + 8 new grouped incidents (#63–86), all unverified |
| evidence | 62 | 86 | **+24** | one evidence detection row per new incident |
| video_jobs | 24 | 30 | **+6** | 5 clips + 1 repeat; all completed |

**Files:** `runs/test_env` went from 90 to 126 files: +12 upload files (6 job folders, each with the clip and `results.json`) and +24 evidence JPEGs (`source_11`–`source_14`). Nothing existing was changed or removed.

## 14. All 62 existing incidents preserved

1. The id, status, reviewer, review time, note and dedup key of incidents 1–62 are **identical** to the baseline (diff empty), both after the restart and at the end.
2. **Every column of every pre-existing row** was copied into session-only temporary tables and checksummed. These are dropped automatically and the test database tables list is unchanged. All four equal the baseline exactly:

| Rows | Checksum |
|---|---|
| incidents (62 rows) | `1769574310` |
| evidence (62) | `1934943643` |
| sources (10) | `3123465292` |
| video_jobs (24) | `2757955198` |

The 12 authorized reviews from 2026-12-05 are part of that baseline and are unchanged.

## 15–16. Real database and Incident #3

| Item | Result |
|---|---|
| `safety_monitor` checksums | `706998875 / 3746802015 / 3204235448 / 2537886794` and counts 5 / 19 / 19 / 6, **identical** before, after the restart and at the end |
| Incident #3 | `confirmed`, reviewed 2026-12-02 22:30:34, **untouched** |
| Connections | No backend connection to the real database at any check |

## 17. Original video hash

`runs/test_env/uploads/74f0bdcc…/WhatsApp_Video_2026-12-05_at_02_22_58.mp4`: SHA-256 `8217047cc02211e35c361ff9f1bfbe4a33bae9d58b208859f30ad23234712e13`, 5,270,198 B, mtime 2026-12-05 02:25:24 (local), **unchanged** before, after clip generation and at the end. `videos/8964295…` is also unchanged (`2e633994…`).

## 18. Retention

- The retention code is unchanged (`annotated_retention.py` `c7d6c63f…`, `annotated_video.py` `a4bce475…`).
- Nothing calls `cleanup()`, and no cleanup or dry run was executed in M10.
- No annotated render was requested.
- The annotated root still has the same 5 `ready` outputs.
- Policy unchanged: **manual only, Dry Run default, no startup or 6-hour cleanup, no deletion.**

## 19. Known limitations

1. **Tracker ID resets still produce separate incidents.** The track ID lasts only while a worker is matched between adjacent 0.5 s samples with IoU ≥ 0.5 and no ambiguity. Fast movement, camera panning, occlusion, crossing workers, leaving the frame, frame errors and sampling gaps all start a new track, and so a new incident. For the 31-second video, grouping reduces 33 to 24 candidates; the remaining repeats are mostly track breaks. **Duplicates of this kind remain.**
2. **Inherited identity risk:** if the rules make an unambiguous but wrong IoU match (two workers swapping boxes between samples), grouping inherits it. This needs a 0.5-second overlap swap and is unlikely, but it is not excluded.
3. **Later occurrences are not stored.** There are no database fields for them without a migration. They are logged at INFO on `safety_monitor.video`, **but the server currently has no logging configuration for application INFO messages.** The lines are emitted (unit-tested with `assertLogs`) but do not appear in the uvicorn console. The same applies to the M9 retention INFO logs.
4. **Existing records are not regrouped.** The 33 incidents of source 10 and the 4 of sources 7/8 stay as they were. Re-processing those videos now reports a subset as "already recorded" and creates nothing.
5. **Integration clips are re-encoded** (MJPG). Their detections differ slightly from the original video, so the clip results are measured, not predicted. All five scenarios were reproduced and none had to be reported as untested.
6. **The grouped candidate count is not shown in the dashboard.** `incidents_detected` now counts grouped incidents; the raw count is only in the internal summary and logs.

## 20. Recommendations (none implemented; each needs your approval)

1. **Logging:** run uvicorn with a log configuration, or add a small `logging` setup, so INFO lines from `safety_monitor.*` (grouping and retention) reach the server log.
2. **Track breaks (cause B):** a real multi-object tracker (for example ByteTrack with appearance features) would give longer-lived worker IDs. That is a detection-logic change, with its own evaluation on labelled video.
3. **Occurrence details:** if first/last occurrence and count should be visible to reviewers, add nullable columns (`last_timestamp_seconds`, `occurrence_count`). This is a schema change and needs approval.
4. **Old duplicates:** the existing source-10 incidents can be reviewed manually (dismiss obvious repeats). Records should never be merged automatically.
