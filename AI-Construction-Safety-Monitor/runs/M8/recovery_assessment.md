# M8 Recovery Assessment: test uploads and Annotated Videos (read-only)

Date: 2026-12-05 (local time UTC+2). Audience: Omar (project owner).

Context: you confirmed that the test uploads (`runs/test_env/uploads/<job>/`) and the Annotated Video outputs (`runs/test_env/annotated/<job>/`) were deleted manually.

This report is the only file written. Nothing was restored, copied, renamed, regenerated, uploaded or deleted; no service was restarted; no database row was changed. Working notes are in the session scratchpad (`…/scratchpad/m8/`: `test_jobs.tsv`, `video_hashes.txt`, `snapshot_recovery.txt`).

---

## 1. Summary

| Question | Answer |
|---|---|
| Why is `7e7d60b1/results.json` 0 bytes? | It is **not the original file**. The folder and the file were **newly created** at 2026-12-05 01:35:46, after the deletion and 17 minutes after the job finished (01:18). The backend cannot have created it (section 2). The most likely cause is an editor saving an open, emptied buffer; VS Code auto-save is on. This is **not proven**. |
| Does its original upload exist? | Not at the job's stored path. A **byte-identical copy** exists (SHA-256 = the job's fingerprint): `runs/uploads/5b8cd3a5-…/WhatsApp_Video_2026-12-03_at_01_20_24.mp4`. |
| Do the original per-frame results exist elsewhere? | The **original files of all 16 test jobs are lost.** For all 6 distinct videos, **equivalent** per-frame results exist from earlier real-backend runs of the same bytes, with the same weights and settings. They are not the original files: they carry a different `job_id` and input path. |
| Recycle Bin | **None** of the project's files are in the Recycle Bin (0 entries with the project path). They cannot be restored from there. |
| Classification of the 16 test jobs | **0 fully recoverable, 16 partially recoverable, 0 not recoverable** under your definitions. Details in section 4. |
| Annotated Videos regenerable without new inference? | **Technically yes for all 11 lost outputs.** The renderer never runs a model; it needs only the video and `results.json`. Through the API this needs files placed at the job's stored path and a `results.json` whose `job_id` matches. Both are writes needing approval. Exact original bytes survive for **2** outputs (`319a72f3`, `41a9fdcc`), but without their `status.json`. |
| Evidence | **All 29** test evidence images are present, match their database paths, and are served (HTTP 200). |
| Continue the M8 plan? | **Yes, safely**, with three adjustments (section 7). |

---

## 2. Job `7e7d60b1-10da-4f3d-90cc-da14d180be80`: the 0-byte `results.json`

| Item | Value |
|---|---|
| Job (test database) | `completed`, `rules_status complete`, 152/152 frames, 0 incidents, `created_at 2026-12-04T23:18:01Z` (01:18 local), source video `WhatsApp Video 2026-12-03 at 01.20.24.mp4`, 12,585,636 bytes, SHA-256 `205809618ec69efe876756d73079e5b16193911b5f7bba43c888db392813d414` |
| Stored path | `runs/test_env/uploads/7e7d60b1-10da-4f3d-90cc-da14d180be80/WhatsApp_Video_2026-12-03_at_01_20_24.mp4`: **missing** |
| Present now | `runs/test_env/uploads/7e7d60b1-…/results.json`: **0 bytes**, attributes `Archive`, **CreationTime = LastWriteTime = 2026-12-05 01:35:46**. The folder itself also has CreationTime 01:35:46. |

**Evidence that the backend did not create it:**
- The backend creates a job folder **only at upload** (`video_worker.py:115`, `mkdir(exist_ok=False)`). The only upload of this job is logged before its processing (01:18).
- It writes `results.json` **only once**, at the end of processing, with the full JSON (`video_worker.py:455`). The serialised content is built before the file is opened, so a failure cannot leave a 0-byte file.
- After processing, the backend log shows only `GET` requests for this job, plus one `POST …/annotated` (202). That request writes only under `runs/test_env/annotated/`, never under uploads.
- The backend log contains no warning or error line about it.

**Conclusion:** an outside process created an empty folder and file after the manual deletion.
- Consistent with: an editor that had `results.json` open and saved its buffer after the file was deleted. `files.autoSave` is `afterDelay` in the VS Code user settings.
- Cannot be confirmed from the available evidence.
- The file has **no recoverable content**.
- Effect if left in place: once a video is back at the stored path, a generation request for this job would fail with **422 `results_invalid`** instead of 409 `results_missing`. Nothing breaks while the video is absent.

---

## 3. What is still present

### 3.1 Test storage (`runs/test_env`)

| Path | Present | Size | Notes |
|---|---|---|---|
| `runs/test_env/uploads/input_copies/WhatsApp_Video_2026-12-03_at_01_36_37.mp4` | yes | 23,429,894 B | SHA-256 `85224cd19b7ac7f3c4ae3db88093794814c27fbc7bbc8e5ae01fd005d93fe880`, identical to the 9 jobs of source 7. Created 2026-12-03 17:21. Not referenced by any job. |
| `runs/test_env/uploads/7e7d60b1-…/results.json` | yes | **0 B** | Recreated, empty (section 2) |
| All other `runs/test_env/uploads/<job>/` folders (15 jobs) | **no** | | Video and `results.json` deleted |
| `runs/test_env/annotated/` | empty | 0 | All 11 outputs and their `status.json` deleted |
| `runs/test_env/evidence/source_1 … source_9/` | **29 / 29** | 7,274,884 B | Every `incidents.evidence_image_path` in the test database resolves to an existing file. Hashes are identical to the snapshot taken before the deletion. `GET /incidents/1/evidence-image` and `/incidents/29/evidence-image` return 200. |

### 3.2 Byte-identical copies of the test videos (SHA-256 verified; **all read-only sources**)

| Video (job fingerprint) | Size (B) | Surviving copies (full SHA-256 matches the job fingerprint) |
|---|---|---|
| `8964295-uhd_3840_2160_25fps.mp4` `2e633994b2a2f205c3a68786bb33940889cbf614d6b01bf96cdefcf2045cd8e5` | 24,134,881 | `videos/8964295-uhd_3840_2160_25fps.mp4`; `runs/uploads/205ebc4e-3993-4d2f-8b1d-bdde16266c51/8964295-uhd_3840_2160_25fps.mp4` |
| `WhatsApp…01_36_37.mp4` `85224cd19b7ac7f3c4ae3db88093794814c27fbc7bbc8e5ae01fd005d93fe880` | 23,429,894 | `runs/test_env/uploads/input_copies/WhatsApp_Video_2026-12-03_at_01_36_37.mp4`; `runs/uploads/f5fc7285-3160-4161-809f-d4feea21ab45/WhatsApp_Video_2026-12-03_at_01_36_37.mp4` |
| `WhatsApp…01_20_24.mp4` `205809618ec69efe876756d73079e5b16193911b5f7bba43c888db392813d414` | 12,585,636 | `runs/uploads/5b8cd3a5-43eb-4726-ae1f-5f90079a4214/WhatsApp_Video_2026-12-03_at_01_20_24.mp4` |
| `15282762_3840_2160_30fps.mp4` `b522f8ee756bc49fcd95ab14851f33065f632364cc3f1920043f8ea17ee8b331` | 77,455,449 | `runs/uploads/8ded1644-e835-4dde-8cee-3928cd678ca1/15282762_3840_2160_30fps.mp4` |
| `WhatsApp…01_31_05 (1).mp4` `4bcd06d8ec27fb865aca56f678d3ce78657cf9f7f354d1d43957edc3e7fbe35c` | 42,634,887 | `runs/uploads/0199ef07-fc20-43a8-899d-8033ea656d8d/WhatsApp_Video_2026-12-03_at_01_31_05.mp4` |
| `5434223-hd_1920_1080_24fps.mp4` `df2f645caad8d90eee93ad1c5b012de4394981e5eeabd92e37bfc16101ea2fa4` | 18,041,361 | `runs/uploads/30f53f4e-893f-4503-99c4-cfa0cea54a54/5434223-hd_1920_1080_24fps.mp4` |

**Important:** `runs/uploads/` is the **real backend's** upload storage, referenced by the real database's `video_jobs`. These files may only ever be **copied from**, never moved, renamed or edited. Otherwise the real jobs would break, and the real data must stay untouched.

### 3.3 Equivalent per-frame inference results (not the test jobs' originals)

| File | Size (B) | SHA-256 | Frames | `job_id` inside |
|---|---|---|---|---|
| `runs/uploads/205ebc4e-…/results.json` (8964295) | 64,951 | `3209cac1576492fc04105c455a2bfbd56e650a2ff37d4c8ce44b9c43a0701fbc` | 17 | `205ebc4e-…` |
| `runs/uploads/f5fc7285-…/results.json` (01_36_37) | 61,874 | `f6eb88f4ab42ba4c4925559dfe6f6b63f5f55008baeb15d4b6de7415e8906436` | 16 | `f5fc7285-…` |
| `runs/uploads/5b8cd3a5-…/results.json` (01_20_24) | 268,560 | `e4cc169b7fa32f8ba6a200312f868db570beac129f0ec82da0fac90ca4ce06cd` | 152 | `5b8cd3a5-…` |
| `runs/uploads/8ded1644-…/results.json` (15282762) | 507,955 | `4695f50de592ab5c4da22cdf2c63e0c4765808e0553ace108cbbc895630533b0` | 26 | `8ded1644-…` |
| `runs/uploads/0199ef07-…/results.json` (01_31_05) | 128,222 | `d549e2c8f0329b37d265f430601f79612a65a0db8ebdb246427a7207a1324d51` | 33 | `0199ef07-…` |
| `runs/uploads/30f53f4e-…/results.json` (5434223) | 154,692 | `4282f795f771ffd57b37e41f82b365558adf6ce671ce01e802527368e9cdc61e` | 49 | `30f53f4e-…` |

Why they are equivalent but not identical:
- They were written 2026-12-03 01:16–01:37 with the **same** weight files (`best.pt`, `yolov8n.pt`, unchanged since 2026-12-02) and the **same** settings (CPU; PPE 320 / conf 0.25; person 640 / 0.25; association 0.5 / 0.6 / 0.15; 2 FPS). All have `status complete` and 0 errors.
- Their frame counts equal each test job's `processed_frames`.
- For sources 4, 7 and 9, the incidents derived from them reproduce the test database incidents **exactly** (frame, type, track, confidence; M8 pre-implementation audit, B.2).
- They differ from the lost originals in `job_id`, `input` path and `elapsed_seconds`.

Other files named `results.json` (`runs/PPE/step4_person_association/*`, `runs/PPE/step5_video/*`) belong to older command-line runs on other inputs. They are **not** test-job results. The scratchpad file `p2_audit/video/results.json` holds an earlier run of the 8964295 video with `job_id = null`, but it is in a temporary folder.

### 3.4 Surviving Annotated Video bytes

| Job | Previously stored output | Surviving copy | Status |
|---|---|---|---|
| `319a72f3` | 19,584,168 B | `runs/M6/annotated_video_m1_20261204/browser_319a72f3/downloads/WhatsApp_Video_2026-12-03_at_01_36_37_annotated.mp4` (SHA-256 `191c5828bad85a037ff9fe489fe14b17fe9390c092047dbaf81ba75561ae5403`) | **Exact original bytes.** Identical to the download I verified against the server file in the end-to-end audit. |
| `41a9fdcc` | 21,811,499 B | `runs/M6/annotated_video_m1_20261204/browser_41a9fdcc/downloads/8964295-uhd_3840_2160_25fps_annotated.mp4` (SHA-256 `d9b896bc8132ceb50427e0f950c4f9f64d33568b4ac04bb8f8f8f59f1de85192`) | Same size as the server's reported output. Recorded as byte-identical in the M1 verification. |
| `88783733`, `8acaafe1`, `d3702b67`, `fe7e4966`, `cbb494a0`, `ff9dbb51`, `7e7d60b1`, `23bdac48`, `b8c29124` | (deleted) | none | Lost |

All 11 `status.json` files (with `finished_at` and `output.bytes`) are lost. Without one, the server reports `none` even if a video file is put back.

---

## 4. Recoverability of all 16 test video jobs

Definitions as given:
- **Fully recoverable** = the original video and inference results exist.
- **Partially recoverable** = the original video exists but the inference results are missing.
- **Not recoverable** = required original data is missing.

"Original video" is judged by SHA-256: a copy with the job's fingerprint *is* the original upload's bytes. The job's own `results.json` is lost for every job. Equivalent results exist for all of them (3.3).

| Job ID | Upload name | Video bytes | Job's own results | Equivalent results | Incidents (test DB) | Annotated before deletion | **Class** |
|---|---|---|---|---|---|---|---|
| `41a9fdcc-7b74-4c46-88f2-7d90263400af` | 8964295-uhd_3840_2160_25fps.mp4 | copy ✔ (2) | lost | ✔ `205ebc4e` | 1 (#5) | ready; exact copy survives | **Partial** |
| `319a72f3-34f3-4611-b01b-55a77d58b857` | WhatsApp_Video_…01_36_37.mp4 | copy ✔ (2) | lost | ✔ `f5fc7285` | 4 (#11–14) | ready; exact copy survives | **Partial** |
| `fe7e4966-69ce-4f6b-b5fe-1dcdd4ddb078` | WhatsApp_Video_…01_36_37.mp4 | copy ✔ | lost | ✔ `f5fc7285` | (same 4) | ready; lost | **Partial** |
| `563d7d20-5f80-4259-9529-593d4f18f93a` | WhatsApp Video …01.20.24.mp4 | copy ✔ | lost | ✔ `5b8cd3a5` | 0 | never generated | **Partial** |
| `fafdf5dc-896b-42be-82f5-86b4b250c266` | WhatsApp Video …01.36.37.mp4 | copy ✔ | lost | ✔ `f5fc7285` | (same 4) | never generated | **Partial** |
| `38818fc7-01b4-4281-b76d-98febb3a9dc1` | WhatsApp Video …01.36.37.mp4 | copy ✔ | lost | ✔ `f5fc7285` | (same 4) | never generated | **Partial** |
| `e35aa46c-118f-4328-94fc-21844d43bb63` | WhatsApp Video …01.20.24.mp4 | copy ✔ | lost | ✔ `5b8cd3a5` | 0 | never generated | **Partial** |
| `ff9dbb51-cd01-46eb-8a1b-2bdcfc04c1a8` | 15282762_3840_2160_30fps.mp4 | copy ✔ | lost | ✔ `8ded1644` | 11 (#19–29) | ready; lost | **Partial** |
| `cbb494a0-0a18-46fe-ac26-c110c0809b4f` | WhatsApp Video …01.20.24.mp4 | copy ✔ | lost | ✔ `5b8cd3a5` | 0 | ready; lost (509 MB) | **Partial** |
| `8acaafe1-c1bc-4926-b652-2dd10bb6d6ec` | WhatsApp Video …01.36.37.mp4 | copy ✔ | lost | ✔ `f5fc7285` | (same 4) | ready; lost | **Partial** |
| `d3702b67-ceec-45b6-9d2d-9517f11e4ab0` | WhatsApp Video …01.36.37.mp4 | copy ✔ | lost | ✔ `f5fc7285` | (same 4) | ready; lost | **Partial** |
| `e3ec38da-30e8-4049-a85b-ac42674e0c8b` | WhatsApp Video …01.36.37.mp4 | copy ✔ | lost | ✔ `f5fc7285` | (same 4) | never generated | **Partial** |
| `88783733-c452-4f5f-b340-c6599896e82d` | WhatsApp Video …01.36.37.mp4 | copy ✔ | lost | ✔ `f5fc7285` | (same 4) | ready; lost | **Partial** |
| `7e7d60b1-10da-4f3d-90cc-da14d180be80` | WhatsApp Video …01.20.24.mp4 | copy ✔ | lost (0-byte file) | ✔ `5b8cd3a5` | 0 | ready; lost | **Partial** |
| `23bdac48-5e8a-4ad4-bcba-bc1ace8605d4` | WhatsApp Video …01.31.05 (1).mp4 | copy ✔ | lost | ✔ `0199ef07` | 0 | ready; lost | **Partial** |
| `b8c29124-7a64-48bd-a795-8d6e37c8bdf3` | 5434223-hd_1920_1080_24fps.mp4 | copy ✔ | lost | ✔ `30f53f4e` | 0 | ready; lost | **Partial** |

**Totals:**
- Fully recoverable: **0**.
- Partially recoverable: **16**. Every one has its original video bytes and an equivalent set of results.
- Not recoverable: **0** in terms of what the system needs.

What is **permanently lost:**
- the 16 original `results.json` files (including their timings and job-specific fields);
- 9 of the 11 annotated videos;
- all 11 annotated `status.json` files.

The **database records** of all 16 jobs, 9 sources, 29 incidents and 29 evidence rows are intact. Incident review data does not depend on the deleted files.

---

## 5. Can the deleted Annotated Videos be regenerated without new AI inference?

**Yes, technically, for all 11.** `processing/annotated_video.py` imports no model. It decodes the video and draws the stored per-frame results.

Through the existing API, `POST /videos/{id}/annotated` requires, in order:
1. the job is `completed` (true for all 16);
2. the video exists at `runs/test_env/uploads/<stored_path>`, the job's own path;
3. a `results.json` next to it;
4. SHA-256 of the video = the job fingerprint;
5. `results.json` has `job_id` equal to the test job's id, or null. **The surviving equivalent files carry the real jobs' ids, so they would be rejected with 422.**

| Option | What it needs (all writes, need approval) | Fidelity | Inference |
|---|---|---|---|
| **R1. Reconstruct inputs, then regenerate** | For each chosen job: copy the hash-verified video to its stored path. Write a `results.json` derived from the equivalent file with `job_id` set to the test job id (or null) and the `input` path updated. Clearly label it as reconstructed. Then `POST …/annotated` | Drawings use equivalent detections (proven identical incidents for sources 4, 7 and 9); output bytes may differ from the lost ones | **None** |
| **R2. Re-process** | A new upload of the same file creates a new job (re-detected, "already recorded" incidents), then generate | Fresh, original results for the new job | **Yes** (full inference) |
| **R3. Restore exact bytes (2 jobs only)** | Copy the surviving MP4 into `runs/test_env/annotated/<job>/annotated.mp4` **and hand-write a `status.json`** | Exact video; the status metadata would be reconstructed by hand | None |

**Recommendation:**
- Do **not** use R3. A hand-made `status.json` presents reconstructed metadata as server output.
- Prefer **no restoration** of the old test jobs. The M8 plan already needs fresh test data, and annotated outputs are reproducible by design.
- If you want a working annotated demo, use **R1 for one job** (for example `319a72f3`, whose original output survives as a comparison reference), or **R2** with one new upload.
- Whichever you choose, mark reconstructed files as such in a note next to them.

---

## 6. Recovery recommendations (none executed; each needs your approval)

1. **Decide the 0-byte file** `runs/test_env/uploads/7e7d60b1-…/results.json`. Leave it (harmless while the video is absent) or delete it (it has no content). If you restore job `7e7d60b1`, it must be replaced.
2. **Protect the sources.** Treat `runs/uploads/*`, `videos/` and `runs/test_env/uploads/input_copies/` as read-only references. Copy from them, never move them.
3. **Optional reconstruction (R1)** for at most the jobs you want to demonstrate, with hash checks before and after and a `RECONSTRUCTED.txt` note per job.
4. **Do not reconstruct `status.json` by hand.**
5. **Close the editor tabs** of files under `runs/test_env` (and `runs/uploads`) before any future manual clean-up, so auto-save cannot recreate deleted files.
6. **Prefer Explorer (Recycle Bin) or a reviewed script for manual clean-ups.** This deletion bypassed the Recycle Bin, so there is no undo.

---

## 7. Can M8 safely continue?

**Yes.** The deletion affected only test-environment files:
- No database row, evidence image, model, code or configuration changed. The database tables, model, code and config hashes are identical before and after this assessment, and identical to the M8 pre-implementation audit.
- The real database (19 incidents, incident #3 `confirmed`) and the real storage (`runs/evidence` 19 files, `runs/uploads` 12 files) are intact and hash-verified.
- The backend still runs on `safety_monitor_test` (POST count unchanged at 25).

Adjustments to the approved M8 plan:

| M8 task | Effect of the deletion | Adjustment |
|---|---|---|
| T1 live image upload | **None.** Image uploads do not use the deleted files. Evidence storage is intact. | Proceed as planned after approval. |
| T2 grouping rule | **None for development.** The regression data (`runs/uploads/*/results.json`, read-only) still exists and was already validated against the test database. | Tests should read **copies** or fixtures, never write into `runs/uploads`. |
| T3 deploy grouping | An end-to-end check on old test jobs is no longer possible (their uploads are gone). | Use one **new** upload of a hash-verified copy (needs approval), or option R1. |
| T4/T5 retention | Nothing to delete now. End-to-end testing needs at least one ready output. | Unit tests in a temporary folder (planned). For a live check, one new annotated output (needs approval). |
| Data hygiene | 16 test jobs now point to missing files. The UI shows "Generate annotated video", which would fail with 409 `source_unavailable` (422 for `7e7d60b1` once its video is back). | Expected behaviour, and safe. Mention it in demos, or reconstruct one job (R1). |

No blocker remains from this incident, provided recovery actions (if any) stay copy-only and approved, and `runs/uploads` is never modified.

---

## Integrity record

- **Project writes:** only this report.
- **Read-only actions:**
  - file listings, timestamps and SHA-256 hashing;
  - Recycle Bin listing filtered to the project path (no item opened or restored);
  - one VS Code settings key read (`files.autoSave`);
  - database `SELECT`s on `safety_monitor_test`, plus the snapshot script's checksums and counts for both databases;
  - API `GET`s (`/incidents/{1,29}/evidence-image`).
- **Before/after:** database checksums and counts, every incident status, model, code and config hashes are identical to the M8 pre-implementation audit snapshot. The backend POST count is unchanged (25). Real incident #3: `confirmed`, untouched.
