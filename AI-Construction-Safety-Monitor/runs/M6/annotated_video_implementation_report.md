# M6 / M1: Annotated Video, implementation report

Date: 2026-12-04. Scope: the approved M1 only. Annotated Video is a **separate, optional feature, disabled by default**. It draws the existing `results.json` of a completed video job onto a playable H.264 MP4.

It adds nothing else: no FFmpeg, no audio, no incident-to-video navigation and no change to detection FPS. The existing video processing (Feature A) was not changed, and no conflict with it was found, so nothing had to be stopped and reported.

Evidence folder: `runs/M6/annotated_video_m1_20261204/`. It holds the snapshots, the browser screenshots, `verify.mjs`, `analyze.py`, `analysis.json` and the run logs.

---

## 1. Files changed and why

| File | Change | Why |
|---|---|---|
| `src/processing/annotated_video.py` | **new** | Renderer and generation service: output size, frame states, drawing, Media Foundation H.264 writer, `AnnotationService` (one background thread, status file, cleanup). It imports no model or pipeline. |
| `src/api/annotated_videos.py` | **new** | The 3 endpoints, the enable flag, storage configuration and validation. |
| `src/api/main.py` | **+2 lines** (one import, one `app.include_router(annotated_router)`) | Registers the new router. Nothing else in the file changed (verified with `diff`). |
| `frontend/src/components/AnnotatedVideoPanel.jsx` | **new** | Separate panel with its own status, polling and actions. |
| `frontend/src/pages/VideoJob.jsx` | **+2 lines** (one import, one render line `{job.status === 'completed' && <AnnotatedVideoPanel …/>}` after the existing grid) | Shows the panel on completed jobs only. Existing content and order are unchanged. |
| `frontend/src/api.js` | **+3 functions** after `retryVideoJob`: `getAnnotatedVideo`, `startAnnotatedVideo`, `annotatedVideoUrl` | Client calls for the new endpoints. Existing functions unchanged. |
| `frontend/src/styles.css` | **appended** `.annot*` rules | Visually distinct panel: violet left border, an "optional" tag and its own status chip. |
| `tests/test_annotated_video.py` | **new**, 29 tests | Renderer, real encode and API. |
| `frontend/src/components/AnnotatedVideoPanel.test.jsx` | **new**, 8 tests | Panel states and page placement. |

**Feature A files are unchanged.** Their SHA-256 hashes match the baseline recorded before M1 started:

| File | Hash |
|---|---|
| `processing/video_worker.py` | `879b4c77…` |
| `api/videos.py` | `15fc13af…` |
| `monitoring/video.py` | `358d9502…` |
| `db/video_jobs.py` | `d09cf8dc…` |
| `db/models.py` | `513fd4dc…` |

The only touched shared files are the additive lines listed above in `main.py`, `VideoJob.jsx` and `api.js`.

There is one deliberate difference from the investigation's sketch. Generation is **on demand through its own endpoint**, not a hook in the worker. That keeps `video_worker.py` byte-identical.

## 2. Endpoints

All are under `/videos/{job_id}/annotated`. No authentication is used, which matches the existing endpoints.

| Method / path | Result |
|---|---|
| `GET /videos/{id}/annotated` | Returns the feature's status: `disabled` / `none` / `queued` / `rendering` (`frames_done` / `frames_total`) / `ready` (output facts) / `failed` (error). When the feature is disabled it answers `{"enabled": false, "status": "disabled"}` without touching the database. |
| `POST /videos/{id}/annotated` | Requests generation. **202** when queued; **200** when the video is already ready (it is not regenerated). |
| `GET /videos/{id}/annotated/video[?download=1]` | Serves the MP4 (`video/mp4`, HTTP Range → 206, `Cache-Control: no-store`). It is `inline` by default; `download=1` sends it as an attachment named `<original name>_annotated.mp4`. |

**Errors.** These use the existing `{detail, code}` format:

| Status | Codes |
|---|---|
| 404 | `job_not_found`, `annotated_video_not_ready` |
| 409 | `job_not_completed`, `source_unavailable`, `results_missing`, `source_changed` (the upload's SHA-256 no longer matches the job), `annotation_in_progress` |
| 422 | `results_invalid` (unreadable, or belongs to another job), and an invalid UUID |
| 503 | `annotated_video_disabled`, `annotated_storage_invalid` |
| 507 | `insufficient_storage` (checked before any write: estimated size + 512 MiB margin) |

**Configuration.**
- `SAFETY_ANNOTATED_VIDEO=1` enables the feature. It is off by default.
- `SAFETY_ANNOTATED_DIR` sets the output root. The default is an `annotated` folder next to the upload directory.
- The root is refused if it equals, contains or lies inside the upload or evidence directory.
- Paths come only from the job record and the job's own folder. The client never supplies a path, and responses never contain server paths (tested).

## 3. Components (frontend)

`AnnotatedVideoPanel` is shown only for **completed** jobs, below the existing results. It has its own states:

- **Disabled:** a note saying the feature is off on this server; no action.
- **Not generated:** a "Generate annotated video" button.
- **Waiting / Rendering:** a progress bar showing "frame N of M".
- **Ready:** a `<video controls preload="metadata">` player, a legend explaining ANALYSED / HELD / NOT ANALYSED and dashed boxes, facts (resolution, FPS, frame counts, size, audio: none) and a **Download MP4** link.
- **Failed:** the error, the sentence "The video job and its results are not affected", and "Generate again".
- **Refused request:** shown as an alert with its HTTP code.

The panel polls only its own endpoint and never calls a job endpoint with POST.

## 4. Isolation from the existing video processing

- **No second inference.** The renderer imports no detector or pipeline. It reads `results.json` and decodes the upload again. The test asserts the analyzer call count is unchanged; at runtime the backend log shows no inference.
- **No database writes.** The only database access is a read of the job record. The feature has no schema, no migration and no table. Its state is a `status.json` file next to its output.
- **Separate storage.** Outputs are written to `<annotated root>/<job id>/annotated.mp4`; on the test backend that is `runs/test_env/annotated/`. Nothing is written into uploads or evidence.
- **Atomic, clean output.**
  - Rendering goes to `annotated.part.mp4`, which `os.replace` renames to the final name only after the frame count has been read back.
  - On any failure, the partial and final files are deleted and the status is recorded as `failed`.
  - The status file is written atomically, with a retry against Windows file locks.
  - A generation that is in progress is held in memory, so polls never read a half-written file.
- **Failure handling.**
  - A failure is the feature's own status; the job is never modified.
  - An interrupted generation (the server stopped during it) is reported as `failed (interrupted)` and can be started again.
  - A "ready" status whose file is missing or the wrong size is reported as failed.
- **No duplicates.** A per-job in-memory reservation answers a second request with 409 while a generation is queued or running. Generation runs in one thread, one video at a time.
- **Separate from the job worker.** The video job worker thread is not involved.

## 5. Rendering rules (as implemented)

- **Frames and size.**
  - Every decoded frame is written at the **original FPS**.
  - The output is scaled to fit 1280×720 (720×1280 for portrait) with the aspect ratio preserved. It is never upscaled and never stretched, and both sides are even.
- **Frame states.**
  - **ANALYSED** (green banner): the frame has an `"ok"` entry in `results.json`.
  - **HELD from t=X.XXs (+Δs)** (amber banner, thinner boxes): frames after an analysed frame. A result is held for at most 2 sampling intervals (1.0 s at 2 FPS).
  - **NOT ANALYSED** (grey banner, **no boxes**): used when
    - analysis of the frame failed
    - the frame comes after a failed analysis
    - no frame has been analysed yet
    - the held result is too old
    - the frame is undecodable
    - the frame lies beyond the frames the job decoded
- **Boxes and labels.**
  - Worker boxes are labelled `W{id} H:{status} V:{status} {conf}` above the box.
  - PPE boxes are labelled inside the top of their own box. Workers are drawn last, so their labels are never covered; this was fixed during browser verification (section 7).
  - NoHelmet and NoVest boxes are **dashed**.
  - The colours are the dashboard's class colours.
  - A footer reads "AI model output – unverified – requires human review".
- **No changes to the analysis.** Thresholds, predictions, rules and incident decisions are not touched. The statuses drawn are exactly those in `results.json`.

## 6. Test results

| Suite | Result |
|---|---|
| Backend, full (`python -B -m unittest discover -s tests`) | **178 / 178 OK** (149 existing + 29 new) |
| Frontend, full (`vitest run`) | **112 / 112 passed** (104 existing + 8 new). The existing `VideoJob` tests pass unchanged. |
| Frontend build (`vite build`) | OK |

**New backend tests:**
- output size for 9 source sizes, with aspect error < 1%
- frame states (analysed / held / failed / before first / hold limit)
- `load_results` validation (failed frames carry no boxes; non-finite boxes and unknown classes are dropped)
- pixel checks: solid vs dashed boxes, thinner held boxes, no boxes when not analysed, a worker label never covered by a PPE label
- a real Media Foundation H.264 encode (frame count, FPS, size, codec)
- API:
  - disabled by default (nothing created)
  - full flow with a **snapshot of the job, job list, incidents, uploads, evidence, `results.json` and inference call count unchanged**
  - Range 206 and download header
  - repeated and concurrent requests (409, then 200 without regeneration and with byte-identical output)
  - not-completed, unknown or invalid job; not ready
  - missing, invalid or foreign results; changed or missing source
  - storage overlap refused (4 cases); insufficient disk
  - encoder unavailable (job unchanged, no files left, retry works)
  - error mid-encode (partial file removed)
  - interrupted state; ready without its file
  - Feature A gives identical results with the feature enabled and disabled

## 7. Runtime and browser verification (real dashboard, guarded test backend)

**Backend.**
- The earlier test backend on :8000 (PIDs 33400/34592, `safety_monitor_test`) was stopped. Before stopping it, it was checked that no video job was queued or processing.
- It was restarted with the same startup guard. All checks passed: database `safety_monitor_test` on 127.0.0.1:3306; uploads and evidence under `runs/test_env`; `YOLO_AUTOINSTALL=false`.
- Two settings were added: `SAFETY_ANNOTATED_VIDEO=1`, and `SAFETY_ANNOTATED_DIR=runs/test_env/annotated` (an extra check passed).
- It was restarted once more to load the label fix below. The first two outputs (pre-fix test outputs) were deleted and generated again.

**Browser.** Headless Chrome drove the dashboard at `http://127.0.0.1:5173` on two completed 4K test jobs, using the panel's own buttons:

| Check | `319a72f3…` (195 frames) | `41a9fdcc…` (206 frames) |
|---|---|---|
| Panel before generation | "Not generated" + button | same |
| Progress shown | "frame 1 of 195" | "frame 1 of 206" |
| Click → ready | 7.2 s | 6.3 s |
| `<video>` metadata | 1280×720, 7.80 s, `error` null, `canPlayType(avc1)` = "probably" | 1280×720, 8.24 s, no error |
| Playback | `currentTime` 0 → 1.50 s in 1.5 s, 0 dropped frames | same |
| Seeking 5.0 / 1.2 / 0.2 / 7.5 s | all exact, 4–48 ms | all exact, 4–41 ms |
| HTTP Range (206) responses | 7 | 8 |
| Download via the panel link | `…_annotated.mp4`, byte-identical to the server file | same |
| Job header after reload | identical ("Completed") | identical |
| Console errors | 0 | 0 |
| Requests other than GET | only the one annotation POST | same |

Screenshots are in `browser_319a72f3/` and `browser_41a9fdcc/`: the panel in each state, the decoded frames at each seek point, and the ready panel.

**Label fix found in the browser.** The first browser run showed the PPE labels covering part of the worker labels ("W2 H:PRE… 94%"). Two changes fixed it: PPE labels are now drawn inside their own box, and worker labels are drawn last. After the fix, `05_panel_ready.png` shows "W2 H:PRESENT V:PRESENT 94%" and "W1 H:PRESENT V:MISSING 95%" in full. A regression test was added.

**Runtime API checks on a third job (`fe7e4966…`):**
- Two simultaneous POSTs → **202** and **409** `annotation_in_progress`.
- After it was ready, POST → **200** `ready`, not regenerated.
- `Range: bytes=0-1023` with `download=1` → **206**, `content-range: bytes 0-1023/19584168`, attachment header.
- Unknown job → 404.
- No `.part` or `.tmp` files are left.

**Offline frame check** (`analyze.py` → `analysis.json`). It decodes the output and the original side by side:

| | `319a72f3…` | `41a9fdcc…` |
|---|---|---|
| Frames (output = original, both end together) | 195 = 195 | 206 = 206 |
| FPS | 25 = 25 | 25 = 25 |
| Aspect ratio (source / output) | 1.7778 / 1.7778 | 1.7778 / 1.7778 |
| Banner state per frame vs `results.json` (ANALYSED exactly on the `ok` frame indices) | **0 mismatches** (16 analysed, 179 held, 0 not analysed) | **0 mismatches** (17 / 189 / 0) |
| Worker box edge at the scaled position on analysed frames | 32 / 32 | 34 / 34 |

## 8. Quality and file size

| Job | Source | Output | Size | Bitrate | Encode PSNR vs exact expected frame (mean / min) | Render time |
|---|---|---|---|---|---|---|
| `319a72f3…` | 3840×2160, 22.3 MiB | 1280×720 @ 25 fps | 18.7 MiB | 20.1 Mbit/s | 33.0 / 31.8 dB | ≈ 5–7 s |
| `41a9fdcc…` | 3840×2160, 23.0 MiB | 1280×720 @ 25 fps | 20.8 MiB | 21.2 Mbit/s | 32.9 / 32.0 dB | ≈ 6 s |

- PSNR is measured against the source resized to 720p with the same overlay, so it isolates the loss added by H.264.
- Media Foundation's bitrate is fixed at about 20 Mbit/s at 720p and cannot be set through OpenCV, so the files are large for their quality (≈ 150 MB per minute). The disk check reserves the estimate + 512 MiB before writing.

## 9. Database and storage integrity

The snapshot tool `runs/debug_view_runtime_20261204/snapshot.sh` was run before the restart (`before.txt`) and after all verification (`after.txt`). **The two files are identical.**

- **Real `safety_monitor`:** table checksums, counts (5 sources, 19 incidents, 19 evidence, 6 video jobs) and all 19 review statuses are unchanged. It was never connected to.
- **`safety_monitor_test`:** checksums, counts (8 / 18 / 18 / 5) and review statuses are unchanged. No incident was confirmed or dismissed, and no job row changed (`status`, `attempts` and `updated_at` are identical).
- **Hashes:** the model weights (`best.pt`, `yolov8n.pt`, `best_416.pt`), the pipeline, rules, association and persistence code, and the settings and class names are unchanged.
- **Storage:** the manifests of `runs/evidence`, `runs/uploads`, `runs/test_env/evidence` and `runs/test_env/uploads` are unchanged.
  - The only new files are in `runs/test_env/annotated/`: 3 job folders, each with `annotated.mp4` and `status.json`.
  - For job `319a72f3`, the job JSON, its incidents list, the upload and `results.json` are byte-identical before and after.
- **External change:** since the last report, a new test-DB video job `fafdf5dc-896b-42be-82f5-86b4b250c266` was uploaded through the dashboard at 21:16 UTC. It recorded 0 new incidents (4 already recorded). It was not created by this test run; it is included in the "before" baseline.

## 10. Existing video processing unchanged (confirmation)

- The upload, the job and its statuses, 2 FPS sampling, detection, incident generation, results, the dashboard job view, the existing API contracts and database behaviour are unchanged. The five core files are byte-identical, and the shared files changed only by the additions in section 1.
- Shown by:
  - the 149 existing backend tests (including the full video upload / worker / API suites)
  - the existing `VideoJob` frontend tests
  - a new test that processes the same upload with the feature on and off and compares the job fields and per-frame results
  - the runtime snapshots
- The video job worker is not imported by the feature except for two read-only path helpers (`resolve_stored_path`, `safe_filename`).

## 11. Limitations

1. **Large files.** The bitrate is fixed (~20 Mbit/s at 720p). Shrinking it needs FFmpeg (M2, not approved).
2. **Windows only.** It needs Windows Media Foundation H.264 (`cv2.CAP_MSMF`). Elsewhere, generation fails cleanly with an "encoder not available" status; the job is not affected.
3. **No audio** (M1 scope).
4. **NOT ANALYSED was not exercised by real data.** Both real jobs had no failed frames, so it was verified by unit and pixel tests only.
5. **Frames dropped from `results.json`.** When the processing run dropped a sampled frame as an invalid decode (it does not appear in `results.json`), the previous result is held across it, still capped at 1.0 s. A re-decode that also fails shows NOT ANALYSED.
6. **Held detections are not tracked.** They are the last analysed boxes, unchanged; moving workers drift away from held boxes for up to 0.5 s at 2 FPS. The banner and thinner boxes mark them as held.
7. **Timing assumes constant frame rate.** Timestamps are `index / FPS`, as in the processing.
8. **One generation at a time per server process.** There is no automatic clean-up or retention policy for `annotated/` (the disk policy is still pending your decision). Outputs are not removed when a job is retried or re-uploaded; a "ready" output stays tied to the same file (the SHA-256 is checked on every request).
9. **Same-origin limitation for frame capture.** The frontend (:5173) and API (:8000) are different origins. This doesn't affect playback or download, but in-page canvas capture of frames is not possible, so the browser test used element screenshots.

## 12. Services left running

- The guarded test backend on :8000 (now PID 13488) is left running. It replaces the earlier test backend the dashboard was using, with the Annotated Video feature enabled for the test environment only.
- The Vite dev server (:5173) and MariaDB were not touched.
- The headless Chrome instances used for verification were closed by their scripts.
