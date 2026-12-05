# M6.2: isolated CUDA training environment (`.venv-gpu`)

**Date:** 2026-12-04 · **Status:** **PASS.** CUDA works on the RTX 5060, and Ultralytics GPU inference matches CPU inference. · **The production `.venv` is unchanged.**

## 1. What was set up
| Item | Value |
|---|---|
| Location | `AI-Construction-Safety-Monitor/.venv-gpu/` (3.5 GB), a separate venv |
| Base interpreter | the same CPython **3.14.4** that created the production `.venv` (`…\Python\pythoncore-3.14-64\python.exe`) |
| PyTorch | **2.14.1+cu130**, the same version as production (`2.14.1+cpu`) but the CUDA 13.0 build |
| torchvision | **0.29.1+cu130** (production: `0.29.1+cpu`) |
| Ultralytics | **8.4.202**, the same as production |
| Every other package | pinned to the **exact production versions** with a constraints file generated from the production `pip freeze` (`gpu_constraints.txt`) |
| Left out on purpose | the web, API and database packages (FastAPI, Starlette, uvicorn, Pydantic, SQLAlchemy, PyMySQL, python-multipart and their helpers). Training doesn't need them |
| pi-heif / PyYAML | absent, as in production |
| `pip check` | "No broken requirements found." |

**Why cu130:** the RTX 5060 is a Blackwell GPU (compute capability **12.0**), which needs a CUDA 12.8 or newer build. The driver (621.24) supports CUDA up to 13.5. `2.14.1+cu130` is the newest build of the **same** torch version as production, and it includes `sm_120` kernels.

**Commands (logged in `install_log.txt`, exit 0):**
```
<base python 3.14.4> -m venv .venv-gpu
.venv-gpu\Scripts\python -m pip install torch==2.14.1+cu130 torchvision==0.29.1+cu130 ^
    --index-url https://download.pytorch.org/whl/cu130 --extra-index-url https://pypi.org/simple -c gpu_constraints.txt
.venv-gpu\Scripts\python -m pip install ultralytics==8.4.202 -c gpu_constraints.txt
```
**No errors or warnings during installation.**

## 2. CUDA verification (`verification.json`)
| Check | Result |
|---|---|
| `torch.cuda.is_available()` | **True** |
| `torch.version.cuda` / cuDNN | **13.0** / 9.24 (92400) |
| Device | **NVIDIA GeForce RTX 5060 Laptop GPU**, 1 device, compute capability 12.0, 7.93 GB, 26 SMs |
| Kernel architectures in the build | sm_75, 80, 86, 90, 100, **120**. The GPU's architecture is supported natively, with no JIT fallback |
| FP32 matmul 2048×2048, GPU against CPU | max relative error 2.2e-6 ✅ |
| Conv2d (8×3×320×320), GPU against CPU | max absolute error 8.6e-6 ✅ |
| FP16 autocast (mixed precision for training) | output float16, all finite ✅ |

## 3. Ultralytics smoke test (production checkpoint, read-only)
- **Setup:** `best.pt` was run on 20 test-clean images at production settings (imgsz 320, confidence 0.25), with `device=0` and `device=cpu` **in the same environment**.

| Check | Result |
|---|---|
| Outputs on | `cuda:0` ✅ |
| Detections, CPU / GPU | 92 / 92 |
| Matched (same class, IoU > 0.9) | **92 / 92**, none unmatched ✅ |
| Lowest matched IoU / largest confidence difference | 0.9984 / 0.00094. These are normal floating-point differences ✅ |
| Peak GPU memory | 91 MB |
| Time per image, CPU / GPU | 0.016 s / 0.013 s |
| `best.pt` SHA256 after | unchanged ✅ |

The speed is similar on both devices because yolov8n at 320 on single images is too small a load to benefit from a GPU. The GPU's value is in **training** (larger models, larger image sizes, more epochs), not in production inference.

## 4. Isolation and integrity
| Check | Result |
|---|---|
| Production `.venv`: file fingerprint (20,362 files: path, size, mtime) | **identical** before and after |
| Production `.venv`: `pip freeze` | **identical** before and after (`torch==2.14.1+cpu` still) |
| `best.pt` / `best_416.pt` SHA256 | unchanged (`949868ad…3f23` / `40ec20e9…4e63`) |
| Both Roboflow ZIPs | SHA256 unchanged |
| New files anywhere in the project outside `.venv-gpu/` and `runs/M6/` | **none** |
| Ultralytics user settings (`%APPDATA%\Ultralytics\settings.json`) | not modified (last written 2026-12-02) |
| Backend :8000 / Vite :5173 | still running (HTTP 200); not restarted |
| Databases, dataset, labels, production configuration | not touched |

### Final integrity scan (background task `bz1lyqin4`, completed with exit 0; not repeated)
Output, verbatim:
```
20362 a1419e091f8c610fc610068dcdaaf4985296de1092f47597d611f6d206f6a0b7
PROD_VENV_IDENTICAL
PROD_FREEZE_IDENTICAL
949868ad…3f23 *best.pt          40ec20e9…4e63 *best_416.pt
--- new files elsewhere above (empty = none)
dataset/roboflow_ppe_v5/PPE.v5i.yolov8.zip
dataset/roboflow_ppe_v9/PPE.v9i.yolov8.zip
--- dataset files changed since M6 start (empty = none)
Arial.ttf  settings.json        (listing of %APPDATA%\Ultralytics)
3.5G .venv-gpu    backend 200    vite 200
```
**How to read it:**
- **Unexpected files outside `.venv-gpu/` and `runs/M6/`: none.** The first check looked for any project file newer than the start of M6.2 (`prod_venv_fingerprint_before.txt`, 00:34). It printed nothing before its "(empty = none)" marker.
- **The dataset check lists the two Roboflow ZIPs, but neither was modified:**
  - **Why they appear:** that check compared against `m5_eval_copy.py`. It was copied with `cp -p`, so it kept the Phase 1 timestamp (2026-12-03 17:46), and the ZIPs arrived later that day (v9 at 19:05, v5 at 19:33).
  - **The hashes match the audits:** v5 `029b5b12…05f` and v9 `7585ceae…e44`, the same values recorded in the V5 and V9 dataset audits.
  - **No dataset image, label or YAML file** was modified since 2026-12-03 17:46, before M6 started.
- **The M6.1 read-only manifest** (8,180 files: dataset splits, YAMLs and both checkpoints) is also identical before and after (`metrics.json`, `manifest_identical: true`).
- **`%APPDATA%\Ultralytics`:** both files predate M6. `Arial.ttf` is from 2026-12-03 17:47 (disclosed in M5 Phase 1) and `settings.json` from 2026-12-02.
- **Services:** the backend on :8000 and Vite on :5173 answered HTTP 200 during the scan and again when this report was finalised. They weren't restarted.

## 5. Remaining issues (none of them block the setup)
1. **`.venv-gpu/` is not covered by `.gitignore`,** which lists `.venv/` and `venv/` only. Adding the repository to git would commit 3.5 GB. I didn't change `.gitignore`, because you asked for no configuration changes. I suggest adding one line, `.venv-gpu/`, with your approval.
2. **The Ultralytics AMP self-check (training only)** downloads a small reference model from GitHub at the start of GPU training. This is the first point where the environment would fetch something from the internet during training. For M6.4 I'd propose one of two options:
   - keep the download inside the training run folder
   - set `amp=True` and skip the self-check, now that §2 has verified FP16 autocast on this GPU

   This is your decision when you approve M6.4.
3. **Training itself hasn't been run yet,** as instructed. The first real test of the full training loop (dataloader workers on Windows, batch size within 8 GB, laptop thermals) will be the first epoch of M6.4.
4. **Disk:** `.venv-gpu` uses 3.5 GB; 469 GB is free.
5. **Laptop GPU:** long training runs should be done on mains power with adequate cooling. The GPU was idle at 40 °C and 8 W during the checks.

### Limitations of this verification
- **Inference only.** No training step, backward pass at model scale, multi-worker dataloader or long-run stability was tested (training wasn't allowed). The FP16 check covers autocast on a matmul, not a full mixed-precision training step.
- **The smoke test is small:** 20 images, one model (`best.pt`) and one image size (320). It proves the GPU path gives the same detections as the CPU. It isn't an accuracy evaluation; M6.1 is the accuracy reference.
- **The timings are indicative, not benchmarks:**
  - single images, a warm-up of one image
  - the backend was running at the same time
  - the GPU matmul timing includes host-to-device copies
- **How the production `.venv` fingerprint was built:**
  - It covers path, size and modification time for every file. Package contents are confirmed separately by the identical `pip freeze`.
  - `__pycache__` is excluded, because the running backend may legitimately write bytecode there.
- **The Ultralytics settings folder is shared:** both environments use the same `%APPDATA%\Ultralytics` folder. It wasn't modified here, but training in M6.4 may write to it, as it does from the production environment.
- **The driver is outside our control:** NVIDIA driver 621.24 is a system component. A future driver update could change behaviour; re-run `scripts/verify_gpu.py` after any update.

## Files (`runs/M6/m6_2_gpu_setup_20261204_003359/`)
- **Reports and checks:**
  - `M6_2_REPORT.md`: this report
  - `scripts/verify_gpu.py`
  - `verification.json` and `verification_log.txt`
- **Installation record:** `install_log.txt`, `gpu_constraints.txt` and `gpu_venv_freeze.txt`
- **Production `.venv` evidence:**
  - `prod_venv_freeze_before.txt` and `prod_venv_freeze_after.txt`
  - `prod_venv_fingerprint_before.txt` and `prod_venv_fingerprint_after.txt`
