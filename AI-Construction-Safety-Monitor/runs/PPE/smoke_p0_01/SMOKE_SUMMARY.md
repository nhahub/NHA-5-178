# P0 smoke-test gate — 2026-12-02

Environment: `.venv` created with Python **3.14.4** (Windows 11, CPU only).
The original evaluation environment was Python 3.10.0; 3.10 is not installed here, and the user approved Option A (Python 3.14.4).
Results below show behaviour on 3.14.4 matching the saved references. They do not prove identical behaviour on 3.10, or on GPU.

Key packages: torch 2.14.1+cpu, torchvision 0.29.1+cpu, ultralytics 8.4.202, opencv-python 5.0.0.93, numpy 2.5.4, fastapi 0.165.0, uvicorn 0.55.0, python-multipart 0.0.34, httpx 0.29.0.
The full list is in `requirements.lock.txt` (project root, `pip freeze --all`). The `+cpu` builds must be reinstalled with `--extra-index-url https://download.pytorch.org/whl/cpu`.
`pip check`: no broken requirements (`pip_check.log`). Install output: `install.log`.

| Step | Result | Evidence |
|---|---|---|
| S0 unit tests | PASS: 35 run, 0 skipped, OK | `s0_unittests.log` |
| S1 model load + SHA | PASS: both models load; best.pt SHA-256 949868ad…3f23 matches; class map Helmet/NoHelmet/NoVest/Vest; canonical settings | `s1_model_load.log` |
| S2 video + rules | PASS: 206 frames decoded and 17 sampled, as in `sample_01`; same frame indices; 68 PPE detections; same classes and statuses in every frame; confidence diff ≤ 1e-6; 1 vest incident at frame 0 (NoVest 0.6171), as in `safety_rules_demo_01` | `s2_video.log`, `s2_comparison.txt`, `runs/PPE/step5_video/smoke_p0_01/`, `runs/PPE/step5_video/rules_smoke_p0_01/` |
| S3 image demo | PASS: construction.jpg has 4 people and 8 PPE boxes; scene_04.jpg has 18 people and 13 PPE boxes; statuses and classes identical to `demo_20261118_01`; box diff ≤ 0.0002 px. New: 2 incidents, all `unverified_model_output` (the old demo had no rules) | `s3_demo.log`, `s3_comparison.txt`, `runs/PPE/step4_person_association/smoke_p0_01/` |
| S4 API | PASS: `/health` 200 (cold, 1.66 s); predict on construction.jpg 200, with associations, PPE detections and incidents identical to S3; wrong type 400, undecodable 400, empty 400, 10 MiB+1 413; 4 concurrent predicts all 200 with identical results; `/health` 200 during load (max 35 ms); no tracebacks in the server log | `s4_client.log`, `s4_api_results.json`, `s4_predict_construction.json`, `s4_server.log` |
| Weights unchanged | PASS: before and after SHA-256 identical for all 4 checkpoint files | `weights_sha256_before.txt`, `weights_sha256_after.txt` |

Limitations:
- Python version differs from the evaluation environment (3.14.4 vs 3.10.0).
- The concurrency test was light: 4 requests completed in 0.83 s, with only 2 health polls during load. It does not test queue limits or high load.
- First ultralytics import created `%APPDATA%\Ultralytics\settings.json` (outside the project).
- These results show the refactor preserves behaviour. They say nothing about detection accuracy; incidents remain unverified model outputs.
