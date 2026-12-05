# M6 — Annotated Video Output: Investigation (read-only)

Date: 2026-12-04 · Status: **investigation only, nothing implemented; awaiting approval**

No source code, tests, configuration, weights, datasets or database were changed. Encoder and playback
experiments wrote only to the session scratchpad. A throwaway Starlette file server ran on port 8010
to test HTTP playback; it was stopped afterwards. Running services (:8000, :5173, MariaDB) were not touched.

---

## 1. Summary

| Question | Answer (measured where marked ✔) |
|---|---|
| Is every frame processed? | No. Every frame is **decoded**, but only frames selected at **2 FPS** run inference (`SAMPLE_FPS = 2.0`). ✔ (the sample video: 206 frames decoded, 17 inferred) |
| Does an annotated video exist today? | **CLI only** (`process_video.py` writes `annotated.mp4`). The upload worker **discards** annotated frames on purpose (`_DiscardWriter`, earlier approved decision **D5: "no annotated output video"**). This milestone reverses D5, so **D5 must be revised explicitly.** |
| Is the existing `annotated.mp4` usable in the dashboard? | **No.** It is 2 FPS only, draws person boxes only, uses a fixed small font, and is encoded as `mp4v`. **Chrome cannot play `mp4v`** (`MEDIA_ERR_SRC_NOT_SUPPORTED`). ✔ |
| Can it be rendered without a second inference? | **Yes.** `results.json` already stores, for every sampled frame, person boxes and statuses, associated PPE, and all accepted PPE detections with class, confidence and box. A render pass can read it and decode the video once more, with **zero inference**. ✔ |
| A browser-playable encoder without new dependencies? | **Yes, on Windows:** OpenCV's **Media Foundation H.264** writer (`CAP_MSMF`, `avc1`) plays in Chrome, including over HTTP with seeking. ✔ VP8/VP9 WebM also play but are far too slow (5.3 / 1.1 fps at 1080p). ✔ |
| Can output size be controlled? | **Not with what is installed.** The Media Foundation writer ignores quality settings and runs at about 20 Mbit/s at 720p, 45 at 1080p and 190 at 4K. ✔ Real size control (CRF), fast-start and audio all need **FFmpeg**, which is **not installed** (no `ffmpeg` executable, no PyAV, no imageio-ffmpeg). ✔ |
| Audio | OpenCV cannot write audio. Muxing the original audio requires FFmpeg. The only sample video (`videos/8964295-…mp4`) **has no audio track** ✔, so audio would need a new test clip. |
| Original FPS and size preserved? | Yes. The writer accepts the source FPS. Write tests at 25 FPS returned exactly 206 frames at 25.00 FPS. ✔ Native 4K output is possible but large; see §8. |
| Dashboard playback and download | `FileResponse` (Starlette 1.10) supports **HTTP Range** ✔. Chrome loaded metadata in 12 ms, seeked to 5.5 s and played. ✔ The browser ignores `<a download>` across origins (dashboard :5173 → API :8000), so downloads need `Content-Disposition: attachment` from the server. |

---

## 2. Existing files and functions involved

| File | Function / item | Role |
|---|---|---|
| `src/api/videos.py` | `upload_video` (POST /videos), `videos_list`, `video_job` (GET /videos/{id}), `video_job_retry`, `UploadSizeLimitMiddleware`, `get_video_worker` | Upload, validation, queueing, job status API |
| `src/processing/video_worker.py` | `safe_filename`, `store_upload`, `probe_video`, `resolve_stored_path`, `remove_job_dir`, `expected_sampled_frames` | Safe storage at `<upload_dir>/<job uuid>/<stored name>`; limits: 200 MiB, 5 min, longest side 4096, 5 active jobs |
| | `VideoJobWorker._process` | Hash check → probe → `process_capture(capture, _DiscardWriter(), infer, …)` → `_write_results` (writes `results.json` next to the upload) → `persist_video_incidents` |
| | `_DiscardWriter` | Throws annotated frames away (D5) |
| | `SequentialFrames` | Bounded-memory frame access (a model for a bounded-memory render pass) |
| `src/monitoring/video.py` | `sample_indices(source_fps, target_fps)` | 2 FPS frame selector |
| | `process_capture(...)` | Decodes all frames; **only sampled frames** go to `infer` **and** to `writer.write`. Current drawing: green person box plus `P{id} H:… V:…` text, font 0.45, thickness 2 (unreadable at 4K, no PPE boxes) |
| `src/api/main.py` | `analyze_video_frame(frame)` | `pipeline.analyze(frame)` under `_inference_lock` → `(associations, ppe_detections)` |
| `src/pipeline/ppe_pipeline.py` | `PPEPipeline.analyze` | Person and PPE boxes in **original-frame pixel xyxy** |
| `src/detection/process_video.py` | `run()` | CLI: same loop, `cv2.VideoWriter(..., "mp4v", min(fps, target_fps))` → 2 FPS `annotated.mp4` |
| `src/db/video_jobs.py`, `src/db/models.py` (`VideoJob`) | `job_to_dict`, `claim_next`, `complete_job`, `fail_job`, `update_progress`, `retry_job`, `recover_interrupted` | Job lifecycle `queued → processing → completed / failed`; no column for an output video |
| `src/api/incidents.py` | `incident_evidence_image` → `FileResponse` | Existing pattern for serving a stored file |
| `frontend/src/pages/VideoJob.jsx` | `VideoJob`, `useJobPolling` (1 s poll), `JobProgress`, `JobIncidents`, `Facts`, `.job-grid` | Where the player belongs: a new panel in `job-grid` when `completed` |
| `frontend/src/api.js` | `getVideoJob`, `uploadVideo`, `evidenceImageUrl` | Add an `annotatedVideoUrl(id, {download})` in the same style as `evidenceImageUrl` |
| `frontend/src/components/DetectionView.jsx` | `CLASS_COLORS`, dashed negative classes | Colour scheme to reuse so image and video look the same |

---

## 3. Current upload-to-processing workflow

1. **POST /videos:** `safe_filename` → `store_upload` copies the upload in 1 MiB chunks to `<upload_dir>/<uuid>/<name>` while computing SHA-256 → `probe_video` checks fps, size, length, 4096 px and 5 min and decodes the first frame → `create_job` (queued) → `worker.notify()`. Returns 202.
2. **Background worker** (one thread, one job at a time, oldest first):
   - `claim_next` → `_process`: verifies the fingerprint, probes again, loads the models
   - `process_capture` decodes every frame and runs `analyze_video_frame` on the 2 FPS samples (inference lock shared with image requests)
   - `results.json` is written to the job folder
   - `evaluate_report` + `persist_incidents` store incidents and evidence JPEGs
   - `complete_job` / `fail_job` with counts
3. **Frontend** (`VideoJob.jsx`) polls `GET /videos/{id}` every second and shows progress, incidents and video facts.

---

## 4. Reusable components

- **Per-frame results:** `results.json` contains, per sampled frame: `frame_index`, `timestamp_seconds`, `status`, `people[]` (`person_box`, `person_confidence`, `helmet_status`, `vest_status`, `associated_ppe[]`) and `ppe_detections[]` (`class_name`, `confidence`, `box`). That is everything needed for drawing.
- **Frame access and selection:** `sample_indices` (identifies sampled frames by index) and the decoding approach of `SequentialFrames` (one frame in memory).
- **File handling:** `resolve_stored_path` and `remove_job_dir` (path confinement and cleanup); the `FileResponse` serving pattern.
- **Frontend:** `CLASS_COLORS` and the dashed-negative convention; the polling and panel layout of `VideoJob.jsx`.

---

## 5. Proposed architecture

**A separate render pass after incidents are saved, driven by `results.json`:**

```
_process():  ... process_capture (unchanged, 2 FPS inference) -> results.json -> persist incidents
             -> render_annotated(video, results.json) -> <job dir>/annotated.mp4     (NEW, never infers)
```

- **Decoupled from decisions:**
  - The render pass never calls the model, never touches incidents and never changes `process_capture`.
  - A render failure is recorded only as the annotated video's own status; the job and its incidents stay completed.
  - Incidents, dedup keys and evidence images are therefore unaffected by design.
- **Cost:** one extra decode of the video. Measured 2.9 s for 8.2 s of 4K, so about 1.8 min for a 5-minute 4K clip, plus drawing and encoding.
- **Bounded memory:** sequential decode → draw → `write`; only one frame plus the small per-frame result index in memory.
- **Atomic output:** write `annotated.part.mp4`, then rename to `annotated.mp4` when it finishes; delete the part file on any failure.
- **State without a schema change:** a sidecar `annotated.json` in the job folder holds `status` (`rendering` / `ready` / `failed` / `unavailable`), codec, fps, width, height, frames, bytes and a user-safe error. `job_to_dict` gains an additive `annotated_video` block read from the sidecar; older jobs show `unavailable`. **No migration.**
- **Retry:** `retry_job` re-runs the whole job; the render overwrites the output atomically. A separate "re-render only" endpoint can come later.

---

## 6. Frame sampling vs output FPS

- **Detection stays at the approved 2 FPS.** Changing it changes incident timing and dedup behaviour and multiplies CPU time: measured about 0.21 s inference per 4K frame, so every frame of a 5-minute 25 FPS video would take about 26 minutes versus about 2 minutes now. A configurable detection rate is technically simple (`sample_fps` is already a per-job column), but it is **a separate decision.**
- **Output at the original FPS and frame count:** every decoded frame is written, so playback has the real speed and smoothness.
- **No pretending:** frames between samples are drawn with the **most recent sampled result, clearly marked as held:**
  - On a **sampled frame:** solid boxes, a banner `DETECTED · frame 125 · t=5.00 s`.
  - On **in-between frames:** the same boxes, drawn thinner and semi-transparent, with a banner `HELD from t=5.00 s (+0.32 s)`. They are never relabelled as new detections. Held boxes lag moving people by up to 0.5 s; the banner says so.
  - **Frame error** on a sampled frame: banner `NOT ANALYSED (frame error)` and **no held boxes**, so a failure is never hidden.
  - **Rejected alternatives:** boxes only on sampled frames (they flash for 1 of every 12–13 frames, unreadable); interpolating boxes between samples (invents positions the model never produced).
- **Optional later:** a "sampled frames only" output (today's 2 FPS slideshow, but playable) for strict review.

---

## 7. Box and label rendering

- **Colours:** the dashboard `CLASS_COLORS`, converted to BGR (Person blue, Helmet green, Vest teal, NoHelmet red, NoVest orange). **NoHelmet/NoVest are dashed** (drawn as segments, since OpenCV has no dashed line), so colour is never the only cue, matching the image view.
- **Labels:** `Worker 2 · H:MISSING V:PRESENT`, and for PPE `No helmet 92%`, on a filled label background. Labels are clamped inside the frame and placed above the box, or inside it at the top edge.
- **Scale with resolution:** line thickness about 0.0025 × the long side (minimum 2 px), Hershey font scale chosen so text is about 2% of the long side. The current fixed 0.45 font is unreadable at 4K.
- **Fixed frame elements:**
  - a top-left banner with the sampled / held / not-analysed state and timestamp
  - a bottom note "AI model output · unverified · requires human review"
  - a small class legend
- **Content scope:** pipeline statuses only (PRESENT / MISSING / UNKNOWN) and accepted detections. No debug-view estimates and no rejected candidates.
- **Text:** ASCII only (Hershey fonts), so worker and class names stay simple.

---

## 8. Encoding, quality and size

| Option | Plays in browser | Speed (measured) | Size (measured) | New dependency |
|---|---|---|---|---|
| `mp4v` (current CLI) | **No** | fast | — | no |
| **Media Foundation H.264** | **Yes** (incl. HTTP seek) | 44 fps at 4K, 64 fps at 1080p | **fixed high bitrate:** 4K ≈ 190 Mbit/s, 1080p ≈ 45, 720p ≈ 20 → **5 min ≈ 7.1 GB / 1.7 GB / 0.76 GB** | no (Windows only) |
| VP8 / VP9 WebM (OpenCV FFmpeg) | Yes | 5.3 / 1.1 fps at 1080p | 18–22 MB per 8 s at 1080p | no, but too slow |
| H.264 via OpenCV FFmpeg | — | — | — | needs the OpenH264 DLL (failed to load) |
| **FFmpeg executable** (e.g. `imageio-ffmpeg`, or a system install): raw frames piped to libx264 with CRF and `-movflags +faststart` | Yes | typically real-time or faster at 1080p (not measured here) | typically a few Mbit/s at 1080p (not measured) | **yes:** needs your approval; the bundled builds include GPL x264, so check licensing before any redistribution |

**Recommendation:**
- **First milestone:** Media Foundation H.264 with **output scaled down to a long side ≤ 1280 px** (720p for 16:9). The aspect ratio is kept and coordinates are scaled with the frame. About 760 MB for a maximum-length (5-minute) video; much less for typical short clips.
- Show the output resolution in the UI. Native-resolution output is not recommended until FFmpeg is approved.
- **Fast-start:** the Media Foundation MP4 has its index at the end. With Range support that costs one extra request, and seeking worked in the test. FFmpeg would fix it properly.

---

## 9. Audio preservation

- OpenCV cannot write audio. Preserving audio needs **FFmpeg**:
  - `ffmpeg -i annotated.mp4 -i original -map 0:v -map 1:a? -c:v copy -c:a aac -shortest -movflags +faststart out.mp4`
  - `1:a?` makes audio optional, so a silent source still works.
  - Alternatively, pipe frames straight into one FFmpeg encode that also maps the audio, which solves size, fast-start and audio together.
- **Sync:** output frames correspond one-to-one with decoded source frames at the source FPS, so audio stays in sync for constant-frame-rate video. For **variable-frame-rate** sources (common on phones) OpenCV timestamps are index / FPS estimates (already noted in `results.json`); audio can drift and should be verified per clip. FFmpeg with `-vsync`/`-fps_mode` handling is the robust fix.
- **Plan:** milestone 1 is silent and says so in the UI ("Audio is not included"). Audio comes in the phase that adds FFmpeg, after approval, and needs a new test clip with audio (the existing sample has none).

---

## 10. Storage and download

- **Location:** `<upload_dir>/<job uuid>/annotated.mp4`, next to the upload and `results.json`. Test runs use `runs/test_env/uploads`, keeping evidence and uploads isolated as today.
- **Serving:** `GET /videos/{job_id}/annotated` returns a `FileResponse`:
  - `media_type="video/mp4"`, Range supported
  - **404** until the status is `ready`
  - the path built only from the validated UUID plus a fixed file name, then confined with `resolve_stored_path` (never from user input)
- **Download:** the same endpoint with `?download=1` adds `Content-Disposition: attachment; filename="<safe stem>_annotated.mp4"`, derived from `safe_filename`. Needed because the dashboard and API are on different origins.
- **Disk:** check free space before rendering (estimate = bitrate × duration; refuse with a clear error if below a margin). The output lives and is removed with the job folder (`remove_job_dir`). No retention policy exists today for uploads either; propose one separately.
- **Large uploads:** existing limits (200 MiB, 5 min, 4096 px, 5 active jobs) still apply. The 720p output cap bounds the output at about 0.8 GB.

---

## 11. API and frontend changes (proposed)

**Backend** (all additive; no schema change, no migration):
- `processing/annotated_video.py` (new): `render_annotated(video, results, out_dir)` covering the renderer, writer selection (`CAP_MSMF` / `avc1`, verifying `isOpened()`), sidecar and atomic rename.
- `video_worker._process`: after `persist_video_incidents`, call the renderer inside `try/except`. On failure only the sidecar becomes `failed`; the job still completes. Render progress goes to the sidecar.
- `video_jobs.job_to_dict`: an additive `annotated_video: {status, width, height, fps, frames, bytes, has_audio:false, error}` field (read from the sidecar by the API layer).
- `api/videos.py`: `GET /videos/{job_id}/annotated[?download=1]`.
- A feature switch (environment variable, default **off** until approved for production use) so current behaviour stays identical.
- `process_video.py` (CLI) can later reuse the renderer instead of `mp4v`; not in milestone 1.

**Frontend** (`VideoJob.jsx`, `api.js`, `styles.css`):
- New panel "Annotated video" in `job-grid` when `completed`, with states:
  - rendering (progress text)
  - ready: `<video controls preload="metadata" src=…>` plus a **Download** button
  - failed (message)
  - unavailable (older job / feature off)
- Caption explaining "boxes between analysed frames are held from the last analysed frame (2 per second)" and "AI output, unverified".
- `api.js`: `annotatedVideoUrl(id, { download })`.
- Later: clicking an incident row seeks the player to its `timestamp_seconds`.
- Standard incident list and progress panel unchanged.

---

## 12. Performance and quality

| Item | Estimate for a 5-minute 4K clip at 25 FPS |
|---|---|
| Inference (unchanged, 2 FPS ≈ 600 frames × ~0.21 s) | ≈ 2 min |
| Extra decode for rendering (measured 2.9 s per 8.2 s of 4K) | ≈ 1.8 min |
| Resize to 720p + draw + Media Foundation encode (measured 3.5 s per 8.2 s, without drawing) | ≈ 2–3 min |
| Output size at 720p (Media Foundation) | ≈ 760 MB |

- The render pass holds **no inference lock**, so image requests are not blocked. It does occupy the single worker thread, so the next queued video waits a few minutes longer. An option is to mark the job completed first and render in a second low-priority thread (phase 2).
- Media Foundation is **Windows-only**, and Windows "N" editions may lack the H.264 encoder. The writer must check `isOpened()` and degrade to `unavailable` with a clear message. A Linux deployment needs the FFmpeg path.

---

## 13. Testing strategy

**Backend (unittest, temporary SQLite / test DB only):**
- Renderer on a synthetic video (coloured frames with known boxes from a hand-made `results.json`):
  - output frame count = decoded frames; FPS = source FPS; size = expected (scaled)
  - pixel colour checks at box edges for each class; dashed pattern for negative classes
  - "held" banner on in-between frames; no boxes after an error frame
- **No inference during rendering** (spy on the pipeline: zero calls).
- **Incidents identical** with rendering on, off, or forced to fail; the job still `completed`; sidecar `failed`; no part file left behind.
- Endpoint:
  - 404 before ready
  - 200 and **206 for a Range request**
  - `?download=1` sets the attachment header
  - path confinement: an unknown or invalid UUID returns 404/422, and no traversal is possible
- Feature switch off gives behaviour byte-identical to today (existing tests unchanged).
- Encoder unavailable (mocked `isOpened() == False`) gives `unavailable` and the job still completes.

**Frontend (vitest):** panel states (rendering / ready / failed / unavailable), video `src` and download link, caption text, nothing shown for older jobs.

**Runtime:** headless Chrome plays the produced MP4 from the API, seeks, and the download works (method already proven in this investigation). Full backend and frontend suites plus the production build. Before/after DB checksums on `safety_monitor_test`; the real DB untouched.

---

## 14. Phased plan

| Phase | Content | Needs |
|---|---|---|
| **M1 (smallest safe first milestone)** | Render pass from `results.json` → H.264 (Media Foundation), **720p cap, original FPS, every frame, held-box marking, no audio**; sidecar status; `GET /videos/{id}/annotated` (+ download); "Annotated video" panel; feature switch default off; tests | Approval to **revise D5**; no new dependency, no schema change |
| M2 | Add **FFmpeg** (e.g. `imageio-ffmpeg` pinned in `requirements.lock.txt`): CRF size control, fast-start, native resolution option, **original audio**, VFR-safe timing; test clip with audio | Approval of the dependency (license) |
| M3 | Seek-to-incident from the incident list; render in a separate low-priority thread; "re-render only" endpoint; CLI `process_video.py` switched from `mp4v` to the shared renderer | — |
| M4 (separate decision) | Configurable detection FPS per job (affects incidents and CPU time) | Product decision + rule re-validation |

**Recommended first milestone: M1.**
- It uses only what is installed and verified here: OpenCV's Media Foundation H.264, Range-capable `FileResponse`, and Chrome playback with seeking.
- It reuses the existing inference results without running the model again.
- It leaves inference, rules, incidents, persistence and the database schema untouched, and it is behind a switch.

---

## 15. Decisions needed before implementation

1. **Revise D5** (an annotated output video is now wanted for uploaded videos).
2. Approve **M1** as scoped: 720p cap, silent, held boxes between 2 FPS samples, Windows Media Foundation encoder.
3. Whether to approve **FFmpeg** (M2) now, for audio, size control and native resolution.
4. Disk policy: is about 0.8 GB per maximum-length video acceptable, and should old annotated outputs be cleaned up after N days?
