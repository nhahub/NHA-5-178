# M6: Image vs video detection performance (read-only investigation)

Date: 2026-12-05. Nothing was modified: no code, tests, weights, settings, datasets, database records or services. The experiments ran in a separate process with **no database configured** and nothing persisted. Scripts and raw outputs are in the session scratchpad (see section 9).

## Answer in brief

**Both paths run identical inference.** Image detection and video processing call the same cached pipeline object with the same weights and settings. The same frame gives **bit-identical** detections, confidences, boxes, associations, statuses and raw candidates through both paths. That held on all 293 analysed frames of 6 test videos, on all 17 test images and on all 343 labelled dataset images, with **0 differences**.

**The observed difference comes from the inputs and the presentation, not the inference:**

1. **Worker size at the model input (strongest evidence).** The PPE model sees the whole frame scaled to 320 px. In the videos that looked good, workers are about 100–157 px tall at that scale. In the test images the median is 53 px, and 54% of workers are below 60 px. Below 60 px the model decides almost nothing in *either* source. Two videos with distant workers do just as badly as the hard images.
2. **Many frames per video, and the video page shows only confident results.**
   - A video gets about 16–150 analysed frames, and one confident frame is enough to report a violation.
   - The video job page lists only incidents (confidence ≥ 0.5).
   - The image page shows every worker, including all the "Unknown" ones.
   - In video V2, the vest status is Unknown on 37.5% of individual frames, yet the video reports its violations.

Ground-truth comparison: labels exist only for still images. On the labelled test split, both paths give **identical per-class precision and recall** (section 6). The video frames have no labels, so the video comparison is **diagnostic, not an accuracy benchmark**.

---

## 1. Files and functions inspected

| Path | Code path |
|---|---|
| **Image detection** | `src/api/main.py`: `predict_image` (`POST /predict/image`). It reads the bytes, checks the header pixels, calls `cv2.imdecode(…, IMREAD_COLOR)`, then `timed_analyze_image` → `analyze_image`. That calls `get_pipeline().analyze(image)` under the inference lock, then `pipeline.new_rules().process(frame 0)`: a **fresh rules object per image**. Persistence happens only with `persist=true`. |
| | Frontend: `frontend/src/api.js` `detectImage` sends the **original file bytes** (no resizing or re-encoding; only the MIME type is set if missing). `pages/ImageDetection.jsx` shows every worker with Present / Missing / Unknown, every PPE box, and the Unknown count. |
| **Video processing** | `src/api/videos.py` (upload) → `src/processing/video_worker.py` `VideoJobWorker._process` → `monitoring/video.py` `process_capture`. It decodes every frame with `cv2.VideoCapture` and picks frames at 2 FPS via `sample_indices`. For each sampled frame it calls `api/main.py` `analyze_video_frame` → `get_pipeline().analyze(frame)` under the same lock. Then `safety_rules/ppe_rules.py` `evaluate_report` runs **one rules object across all frames**: episodes are de-duplicated by person-box IoU ≥ 0.5 between adjacent sampled frames, with resets on gaps and errors. Then `persist_incidents`. |
| | Frontend: `pages/VideoJob.jsx` shows job progress, the **incident list only** and video facts. Evidence images come from `db/persistence.render_evidence_image`. |
| **Annotated video** (M1) | `src/processing/annotated_video.py` **performs no inference.** It imports no model or pipeline. It reads `results.json` (written by the video worker), decodes the video again and **draws the stored results**. Between analysed frames it repeats the last result for up to 1 s (labelled HELD). This was checked: the code has no model import, and its unit tests assert the analyzer call count is unchanged. |
| **Shared pipeline** | `src/pipeline/ppe_pipeline.py`: `build_pipeline`, `PPEPipeline.analyze` / `detect_ppe`, `InferenceSettings`, `load_ppe_model`. `src/person_detection/person_detector.py` `PersonDetector.detect`. `src/monitoring/association.py` `associate_ppe`. `src/safety_rules/ppe_rules.py` `PPERules`, `evaluate_report`. |

## 2. Side-by-side configuration (loaded at runtime, not only read from code)

| Item | Image detection | Video processing | Same? |
|---|---|---|---|
| Pipeline object | `api.main.get_pipeline()` (lru_cache) | the same call (`analyze_video_frame`, and the worker's `prepare`) | **Same object** (`is` check: true) |
| PPE weights | `best.pt` SHA-256 `949868ad…3f23` | same file | Yes |
| Person weights | `yolov8n.pt` SHA-256 `f59b3d83…3b36`, person class 0 | same | Yes |
| PPE class map | {0 Helmet, 1 NoHelmet, 2 NoVest, 3 Vest}, verified at load | same | Yes |
| PPE predictor args (read from the Ultralytics predictor after the runs) | imgsz 320, conf 0.25, NMS IoU 0.7, max_det 300, agnostic_nms False, augment False, rect True, batch 1, CPU | identical | Yes |
| Person predictor args | imgsz 640, conf 0.25, IoU 0.7, classes [0], rect True, CPU | identical | Yes |
| Resize / letterbox | Ultralytics LetterBox to the long side (rect mode, minimal padding) | same code | Yes |
| Colour | `cv2.imdecode` → BGR uint8; Ultralytics converts BGR → RGB | `VideoCapture.read` → BGR uint8; same conversion | Yes |
| Normalisation | Ultralytics /255, float32 | same | Yes |
| Orientation | `IMREAD_COLOR` applies EXIF orientation. **None** of the 17 test images has an EXIF orientation tag. | VideoCapture auto-rotation is on; **no** test video has rotation metadata | No effect on this data |
| Association | min_conf 0.5, min_overlap 0.6, ambiguity margin 0.15 | same | Yes |
| Rules thresholds | `PPERules(match_iou 0.5, min_conf 0.5)` | the same defaults | Yes |
| **Rules state** | **New per image:** each image is one frame | **One object across the video:** an incident only at the *start* of each missing-PPE episode; resets on gaps and errors | **Different by design.** It affects incident *counts*, not detections or statuses. |
| Frames analysed | 1 | every 2-FPS sample (16–152 per test video) | **Different by design** |
| Input pixels | the uploaded file as decoded (often web JPEGs) | H.264 frames decoded from the video | Different *inputs*, same code |
| What the UI shows | every worker, every PPE box, Unknown statuses | job page: incidents only (≥ 0.5, de-duplicated); Annotated Video: stored boxes with a 1 s hold | **Different presentation** |

Library versions: ultralytics 8.4.202, torch 2.14.1+cpu, OpenCV 5.0.0. Every stored `results.json` records exactly these settings.

## 3. Same-frame experiment (A = image path, B = video path)

**Method.**
- Each test video was decoded once through the production loop (`process_capture`), with the exact production analyzer `analyze_video_frame` (**B**).
- Inside the loop, the **same decoded frame** was also run through the image path (**A**): it was encoded to PNG bytes (lossless; the decoded pixels were checked identical), decoded with `cv2.imdecode(IMREAD_COLOR)` as the endpoint does, and passed to `analyze_image`. This ran with `debug=true`, for the accepted and rejected detections and the decision trace, and again with `debug=false`.
- The raw detector candidates (the debug trace) were compared too.
- The B rerun was compared against the **stored** production `results.json` of each job.
- Incidents were computed without saving: A with fresh rules per frame, B with `evaluate_report` over the video.

| Video | Frames | Pixels identical | A = B (people incl. boxes, conf, associations) | A = B (PPE dets) | A = B statuses | Raw candidates equal | Debug flag changes nothing | B rerun = stored results.json | Video incidents rerun = stored |
|---|---|---|---|---|---|---|---|---|---|
| V1 8964295 (4K, 25 fps) | 17 | 17 | 17 | 17 | 17 | 17 | 17 | 17 | 1 = 1 |
| V2 WhatsApp 01_36_37 (4K, 25 fps) | 16 | 16 | 16 | 16 | 16 | 16 | 16 | 16 | 4 = 4 |
| V3 WhatsApp 01_20_24 (1080p, 59.94 fps) | 152 | 152 | 152 | 152 | 152 | 152 | 152 | 152 | 0 = 0 |
| V4 15282762 (4K, 29.97 fps) | 26 | 26 | 26 | 26 | 26 | 26 | 26 | 26 | 11 = 11 |
| V5 5434223 (1080p, 23.98 fps) | 49 | 49 | 49 | 49 | 49 | 49 | 49 | 49 | 0 = 0 |
| V6 WhatsApp 01_31_05 (1080p, 29.97 fps) | 33 | 33 | 33 | 33 | 33 | 33 | 33 | 33 | 0 = 0 |
| **Total** | **293** | **293** | **293** | **293** | **293** | **293** | **293** | **293** | |

**Test images, the other direction.**
- The 17 files in `test_images/` were posted to the real endpoint (`POST /predict/image`, persist off, in-process TestClient, no database).
- The same decoded pixels were also run through the production video loop (`process_capture` + `analyze_video_frame`) using a one-frame capture stub. OpenCV in this environment cannot write a truly lossless video: raw, FFV1 and HuffYUV all go through YUV conversion, which I checked.
- **17 / 17 identical** in people and PPE detections.

"Identical" means exact equality of every class, confidence (full float), box coordinate, association and status, after the same JSON normalisation the results file uses.

**Incident counts differ by design, not because of detection.** These are the same per-frame results:

| Video | Incidents if every sampled frame were an image upload (fresh rules each time) | Incidents from the video path (episodes) |
|---|---|---|
| V1 | 17 | 1 |
| V2 | 10 | 4 |
| V4 | 22 | 11 |
| V3, V5, V6 | 0 | 0 |

The video path reports each continuous missing-PPE episode once. The image path, by definition, reports every image on its own.

**Sensitivity to re-encoding** (diagnostic). The same frames were saved as JPEG at quality 95, which is what a photo or screenshot of the frame would be:
- Detections changed on 0–3 frames per video, with confidence changes ≤ 0.12.
- **Statuses changed on up to 10 of 26 frames in V4, and 10 of 33 in V6.** Both have small, distant workers whose evidence sits near the 0.5 association threshold.
- Large-worker videos barely moved (V1: 0 changes).

So small workers are unstable; tiny pixel differences flip them between Unknown and a decision.

### Examples (identical in A and B)

- **V1, frame 0 (4K, 2 workers about 1,880 px tall):**
  - W1 Helmet PRESENT, Vest PRESENT.
  - W2 Helmet PRESENT, Vest **MISSING** (NoVest 0.62) → 1 incident.
  - 4 PPE detections, all ≥ 0.6; 0 rejected candidates.
- **V2, frame 100:**
  - Both workers Helmet PRESENT (0.86 / 0.67), Vest **UNKNOWN**: the only vest evidence is Vest 0.39 and NoVest 0.37, below 0.5.
  - The video still reports the vest violation from other frames.
- **V4, frame 0 (4K, 22 distant workers):** all 22 are UNKNOWN. There are 6 accepted PPE detections (max 0.51) and 15 rejected candidates.
- **`construction.jpg` (1536×1024, 4 workers):**
  - W2 Helmet MISSING and Vest MISSING (NoVest 0.91, NoHelmet 0.80) → 2 incidents.
  - W3 is fully PRESENT.
  - W1 and W4 have Helmet UNKNOWN.
- **`11111images.jpg` (547×365, 17 workers about 46 px at the model input):** 16 of 17 workers fully UNKNOWN; 12 PPE detections with median confidence 0.36.
- **`7777images.jpg` (515×388 close-up):** Helmet PRESENT (0.64), Vest MISSING (NoVest 0.81) → 1 incident.

## 4. Dataset and visual difficulty

These metrics are measured on the analysed frames and images. The worker height "at model input" is `h × 320 / long side`, which is what the PPE detector actually sees. Sharpness is the variance of the Laplacian: of the whole frame at 320 px, and of each worker crop scaled to 160 px height.

| Source | Inputs | Resolution | Workers | Median worker height (px): source / **at 320 input** | Workers < 60 px at input | **Decided rate** (status not Unknown) helmet / vest | PPE conf median | Brightness L* / contrast | Worker-crop sharpness |
|---|---|---|---|---|---|---|---|---|---|
| V1 8964295 | 17 frames | 3840×2160 | 34 | 1879 / **157** | 0% | 0.94 / 1.00 | 0.74 | 65 / 25 | 1174 |
| V2 WhatsApp 01_36_37 | 16 | 3840×2160 | 32 | 1703 / **142** | 0% | 1.00 / 0.63 | 0.69 | 60 / 20 | 551 |
| V3 WhatsApp 01_20_24 | 152 | 1920×1080 | 139 | 606 / **101** | 2% | 0.85 / 0.77 | 0.66 | 43 / 15 | 666 |
| V5 5434223 | 49 | 1920×1080 | 99 | 857 / **143** | 1% | 0.03 / 0.83 | 0.72 | 42 / 20 | 691 |
| V4 15282762 | 26 | 3840×2160 | 608 | 619 / **52** | 78% | 0.04 / 0.02 | 0.40 | 47 / 21 | 2833 |
| V6 WhatsApp 01_31_05 | 33 | 1920×1080 | 193 | 81 / **14** | 100% | 0.00 / 0.00 | 0.39 | 47 / 22 | 287 |
| **All test images** | 17 | 256×256 – 1672×941 | 84 | 162 / **53** | **54%** | **0.17 / 0.29** | 0.47 | 49 / 25 | 614 |

**Per test image**, as the decided rate over both PPE types, with worker height at the model input:

| Group | Image (height at input, decided rate) |
|---|---|
| Large workers | `7777images` (218 px, 1.00), `8888images` (212 px, 0.50), `10000images` (186 px, 1.00), `9999images` (183 px, 0.50), `construction` (161 px, 0.75), `scene_03` (136 px, 0.75), `1100images` (133 px, 0.33), `1222images` (125 px, 0.33), `scene_02` (117 px, 0.30) |
| Small or crowded workers | `11111images` (46 px, 17 workers, 0.03), `scene_04` (54 px, 18 workers, 0.11), `scene_05` (28 px, 0.11), `333images` (33 px, 0.00), `2222images` (50 px, 0.20), `5555images` (84 px in a 256×256 thumbnail, 0.10) |

**Same-size comparison.** Here is the decided rate by worker height at the model input, for images vs video frames:

| Height at 320 input | Images: workers, helmet / vest decided | Video frames: workers, helmet / vest decided |
|---|---|---|
| < 30 px | 10, 0.00 / 0.00 | 208, 0.00 / 0.00 |
| 30–60 px | 35, 0.06 / 0.09 | 464, 0.00 / 0.00 |
| 60–100 px | 14, 0.00 / 0.50 | 170, 0.37 / 0.25 |
| 100–150 px | 14, 0.36 / 0.36 | 189, 0.58 / 0.77 |
| ≥ 150 px | 11, 0.64 / 0.82 | 74, 0.49 / 0.92 |

Below about 60 px, neither source gets decisions. Above about 100 px, both do. The image bins are small (10–35 workers), and the video "workers" are repeated observations of a few people across correlated frames. The remaining gap in the 60–150 px bins is therefore not statistically meaningful. It is consistent with the content differences below.

**Visual inspection** (I viewed the images and the decoded video frames):

- **Videos V1, V2, V3, V5:** mostly 1–2 workers standing, facing the camera, at medium-to-close range. The light is even, the helmets and vests are fully visible, and there is no occlusion. These are easy conditions.
- **V4 and V6:** many distant workers. V6's workers are 9–14 px tall at the model input. These behave exactly like the hard images.
- **The test images are harder on several axes at once:**
  - Small web thumbnails (256–692 px wide) with heavy JPEG compression and stock-photo **watermarks** (e.g. "gettyimages" across the frame in `7777images`).
  - Crowded scenes (17–18 workers).
  - Crouching and overlapping workers.
  - **Orange** high-vis vests (`scene_02`, `construction`).
  - Close-ups where the body is cut off by the frame edge.
- **Motion blur is not the explanation.** The video worker crops are *sharper* on average (median 1,815 vs 614), and the easy videos were not blurred.
- **Lighting is not the explanation.** Brightness and contrast are similar: the video median L* is 44 vs 49 for images, and the easy videos are not brighter than the hard ones.

**Conclusion:** the apparent advantage of video is fully explained by **easier inputs**, mainly bigger workers at the model input and cleaner scenes, together with **temporal aggregation and presentation** (section 5). A video with distant workers (V4, V6) shows the same weakness as the hard images.

## 5. Root-cause hypotheses, ranked by evidence

| # | Hypothesis | Evidence | Verdict |
|---|---|---|---|
| 1 | **Input difficulty: worker size at the 320 px PPE input**, plus crowded, occluded or watermarked thumbnails in the image set | The easy videos have workers at 101–157 px (median) with decided rates of 0.43–0.97. The images have 53 px (54% under 60 px) and a decided rate of 0.23. In the same size bins, both sources behave alike. The distant-worker videos V4 and V6 behave like the hard images (decided 0.03 and 0.00). | **Strongly supported. Main cause.** |
| 2 | **Temporal aggregation and presentation** | A violation needs to be confident in only one of many frames. In V2 the vest is Unknown on 37.5% of frames, yet the violation is reported. The video job page lists only incidents (confidence ≥ 0.5, de-duplicated, one per episode); Unknown workers are never shown there. The image page shows every Unknown worker. The Annotated Video repeats the last result between samples, which looks continuous. | **Strongly supported by the code and by measurement.** This changes what the user *sees*, not what the model detects. |
| 3 | **Instability for small workers near the thresholds** | Re-encoding a frame as JPEG q95 flipped statuses on up to 10 of 26 frames (V4) and 10 of 33 (V6), but on 0 frames in large-worker V1. | **Supported.** It makes single images of small workers look erratic. Over many frames, the video smooths this out. |
| 4 | Different source pixels (web JPEG vs H.264 frames) | Small effect in the sensitivity test (confidence change ≤ 0.12, ≤ 3 frames with detection changes per video). | Minor contributor at most. |
| 5 | **A difference in the inference paths** (weights, thresholds, NMS, image size, letterbox, colour, normalisation, classes, association, per-frame rules) | 293 + 17 + 343 inputs, **0 differences**. It is the same pipeline object, with identical predictor arguments and identical weight hashes. | **Ruled out.** |
| 6 | EXIF or rotation handling | No orientation tags in the test images, and no rotation metadata in the videos. | Ruled out for the current test data. It could matter for future phone photos: `IMREAD_COLOR` applies EXIF orientation, which is correct behaviour. |

## 6. Evaluation against ground truth

**Labelled data.**
- Labels exist only for still images: `dataset/processed/PPE/test`, 343 images, YOLO labels.
- No labelled video frames exist.
- The 17 `test_images/` files are unlabelled, and I did not create labels.

**Method.**
- Each labelled test image was run through **A** (the image path) and **B** (the production video loop on the identical decoded pixels).
- PPE detections (production conf 0.25, imgsz 320) were matched per class to the labels, greedy by confidence at IoU ≥ 0.5.
- This used my own matcher; `model.val()` was not used.

**Results.** PPE detections were identical on 343 / 343 images, and associations were identical on 343 / 343.

| Class | A (image path): TP / FP / FN | A: precision / recall / F1 | B (video path): precision / recall / F1 |
|---|---|---|---|
| Helmet | 305 / 303 / 86 | 0.502 / 0.780 / 0.611 | 0.502 / 0.780 / 0.611 |
| NoHelmet | 119 / 91 / 43 | 0.567 / 0.735 / 0.640 | 0.567 / 0.735 / 0.640 |
| Vest | 166 / 85 / 29 | 0.661 / 0.851 / 0.744 | 0.661 / 0.851 / 0.744 |
| NoVest | 99 / 178 / 37 | 0.357 / 0.728 / 0.479 | 0.357 / 0.728 / 0.479 |

These numbers equal the saved M6.1 evaluation of `best.pt` at 320 on test_full (`runs/M6/m6_1_eval_20261204_001933/summary.csv`, P@0.25 and R@0.25). That independently confirms the matcher.

The **video comparison in sections 3 and 4 is diagnostic, not an accuracy benchmark.** "Decided rate" and confidence are not correctness. A decided status can still be wrong; I did not label video frames and claim no accuracy for them.

## 7. Do both paths truly use identical inference behaviour?

**Yes.** For the same pixels, the image path and the video path produce exactly the same raw candidates, accepted and rejected detections, classes, confidences, boxes, associations and Helmet / Vest statuses. They use the same weights (verified by hash), the same settings and the same pipeline object. There are two intended differences, and neither touches detection:

1. Video analyses many frames (2 FPS) and image analyses one.
2. Video incidents are de-duplicated per episode across frames, while each image is judged alone.

## 8. Recommended next steps (not implemented; each needs your approval)

1. **Build a fair comparison set.**
   - Pick 20–40 video frames and a matching set of images with similar worker sizes, and have them **labelled by a person** (not invented).
   - That turns this diagnostic into a real accuracy comparison and gives a labelled small-worker set.
2. **Target the real weakness: small workers.**
   - **Run the PPE detector on each worker crop** (person box plus a margin), instead of only on the whole frame at 320 px. A 50 px worker would then be seen at full detail. This is the change most likely to help both images and distant-worker videos. It must be evaluated on labelled data before any adoption, since it changes inference behaviour.
   - Alternatives already measured in M6.1: `best_416.pt` at imgsz 416 gives +0.025 mAP50, which is modest; the retraining work in M6.4 is the other route.
3. **Make the dashboard comparison fair (UI only).**
   - On the image page, flag workers too small to assess: for example, below about 60 px at the model input, or below about 19% of the image's long side.
   - On the video page, show a per-frame summary of statuses (e.g. "vest Unknown on 6 of 16 frames"), so video results are not judged only by their confident incidents.
4. **Testing guidance for now.** To compare the two paths fairly, use images in which workers fill about **30% or more of the image's long side** (≈ 100 px at the model input), or extract frames from the same video. Avoid thumbnails and watermarked stock images.

## 9. Reproducibility and integrity

**Scripts** (session scratchpad, `scratchpad/imgvid/`; temporary, not in the project):
- `experiment.py`: the same-frame experiment, writing `experiment.json`
- `difficulty.py`: input difficulty, writing `difficulty.json`
- `bins.py`: the size-bin table
- `gt_compare.py`: the ground-truth comparison, writing `gt_compare.json`
- `inventory.py` and `probe.py`: the inventory and the codec, EXIF and rotation probes

**Inputs (read only):**
- `test_images/`
- `dataset/processed/PPE/test`
- the stored uploads and `results.json` of the test jobs `41a9fdcc`, `319a72f3`, `563d7d20` and `ff9dbb51` under `runs/test_env/uploads`
- two earlier uploads under `runs/uploads` (`30f53f4e`, `0199ef07`)

**Integrity.**
- No source, test, weight, dataset, label, YAML, database or service was changed. No service was restarted, and nothing was persisted. The experiment processes ran with `SAFETY_DB_URL` unset and stopped when finished.
- The real `safety_monitor` checksums, counts and statuses are identical to the last snapshot.
- `best.pt` (`949868ad…`) and `yolov8n.pt` (`f59b3d83…`) are unchanged.
- **Not mine:** the test database gained new uploads after my previous report (for example source 9, `15282762_3840_2160_30fps.mp4`, job `ff9dbb51…`). They were used here read-only.
