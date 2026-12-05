"""M6.2 GPU environment verification. Run ONLY with .venv-gpu:  .venv-gpu/Scripts/python.exe -B -I verify_gpu.py <project> <out_json>
1. torch / CUDA / cuDNN / device facts.  2. Numerical kernels on GPU vs CPU (matmul, conv2d, fp16 autocast).
3. Ultralytics smoke test: best.pt (read-only) on 20 test-clean images, device=0 vs device=cpu in the SAME env,
   production settings (imgsz 320, conf 0.25); compares detections and times both.  Writes only <out_json>.
"""
import hashlib, json, os, platform, sys, time
from pathlib import Path

os.environ["YOLO_AUTOINSTALL"] = "false"
PROJECT, OUT = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
assert not OUT.exists()
res = {"python": sys.version, "executable": sys.executable, "platform": platform.platform()}
assert ".venv-gpu" in sys.executable, "must run inside .venv-gpu"

import numpy as np  # noqa: E402
import torch  # noqa: E402
import torchvision  # noqa: E402

res["torch"] = torch.__version__; res["torchvision"] = torchvision.__version__
res["cuda_available"] = torch.cuda.is_available()
res["torch_cuda_version"] = torch.version.cuda
res["cudnn_version"] = torch.backends.cudnn.version()
res["arch_list"] = torch.cuda.get_arch_list() if res["cuda_available"] else []
if res["cuda_available"]:
    p = torch.cuda.get_device_properties(0)
    res["device"] = {"count": torch.cuda.device_count(), "name": p.name, "capability": f"{p.major}.{p.minor}",
                     "total_memory_gb": round(p.total_memory / 2**30, 2), "multiprocessors": p.multi_processor_count}
    res["sm_supported_by_build"] = f"sm_{p.major}{p.minor}" in res["arch_list"]
print(json.dumps(res, indent=1), flush=True)
assert res["cuda_available"], "CUDA not available"

# ---- 2. kernels
torch.manual_seed(0)
k = {}
a, b = torch.randn(2048, 2048), torch.randn(2048, 2048)
ref = a @ b
g = (a.cuda() @ b.cuda()).cpu()
k["matmul_fp32_max_rel_err"] = float(((g - ref).abs().max() / ref.abs().max()))
x, w = torch.randn(8, 3, 320, 320), torch.randn(16, 3, 3, 3)
ref = torch.nn.functional.conv2d(x, w, padding=1)
g = torch.nn.functional.conv2d(x.cuda(), w.cuda(), padding=1).cpu()
k["conv2d_max_abs_err"] = float((g - ref).abs().max())
with torch.autocast("cuda", dtype=torch.float16):
    h = (a.cuda() @ b.cuda())
k["autocast_fp16_dtype"] = str(h.dtype); k["autocast_fp16_finite"] = bool(torch.isfinite(h).all())
torch.cuda.synchronize(); t = time.time()
for _ in range(20):
    (a.cuda() @ b.cuda())
torch.cuda.synchronize(); k["matmul_2048_x20_gpu_s"] = round(time.time() - t, 3)
t = time.time()
for _ in range(5):
    a @ b
k["matmul_2048_x5_cpu_s"] = round(time.time() - t, 3)
k["passed"] = k["matmul_fp32_max_rel_err"] < 1e-3 and k["conv2d_max_abs_err"] < 1e-3 and k["autocast_fp16_finite"]
res["kernels"] = k
print(json.dumps(k, indent=1), flush=True)

# ---- 3. Ultralytics smoke test with the production checkpoint (read-only)
import cv2  # noqa: E402
import ultralytics  # noqa: E402
from ultralytics import YOLO  # noqa: E402
from torchvision.ops import box_iou  # noqa: E402

W = (PROJECT / "../runs/detect/runs/PPE/balanced_30_epochs/weights/best.pt").resolve()
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
sha_before = sha(W)
assert sha_before == "949868ad6938a30ac1b380c25e0ceb6eebb17ece9fbf0a00953b453143503f23"
LEAKED = {"00679", "00699", "00702", "00706", "00717", "00719", "00721", "00731", "00738"}
files = [p for p in sorted((PROJECT / "dataset/processed/PPE/test/images").iterdir()) if p.name.split("_")[0] not in LEAKED][:20]
imgs = [cv2.imdecode(np.fromfile(str(p), np.uint8), cv2.IMREAD_COLOR) for p in files]
s = {"ultralytics": ultralytics.__version__, "weights": "best.pt (read-only)", "images": len(imgs), "imgsz": 320, "conf": 0.25}
out = {}
for dev in ("cpu", 0):
    model = YOLO(str(W))
    model.predict(imgs[0], imgsz=320, conf=0.25, device=dev, verbose=False)        # warm-up
    if dev == 0:
        torch.cuda.synchronize()
    t = time.time()
    preds = [model.predict(im, imgsz=320, conf=0.25, device=dev, verbose=False)[0] for im in imgs]
    if dev == 0:
        torch.cuda.synchronize()
    out[str(dev)] = {"seconds_per_image": round((time.time() - t) / len(imgs), 4),
                     "device_used": str(preds[0].boxes.data.device) if len(preds[0].boxes) else str(next(model.model.parameters()).device),
                     "boxes": [p.boxes.data.cpu() for p in preds]}
n_cpu = sum(len(b) for b in out["cpu"]["boxes"]); n_gpu = sum(len(b) for b in out["0"]["boxes"])
same_cls_matched, max_conf_diff, min_iou, unmatched = 0, 0.0, 1.0, 0
for bc, bg in zip(out["cpu"]["boxes"], out["0"]["boxes"]):
    if len(bc) == 0 or len(bg) == 0:
        unmatched += abs(len(bc) - len(bg)); continue
    iou = box_iou(bc[:, :4], bg[:, :4])
    for i in range(len(bc)):
        j = int(iou[i].argmax())
        if iou[i, j] > 0.9 and bc[i, 5] == bg[j, 5]:
            same_cls_matched += 1; min_iou = min(min_iou, float(iou[i, j])); max_conf_diff = max(max_conf_diff, float((bc[i, 4] - bg[j, 4]).abs()))
        else:
            unmatched += 1
    unmatched += max(0, len(bg) - len(bc))
s.update({"cpu_seconds_per_image": out["cpu"]["seconds_per_image"], "gpu_seconds_per_image": out["0"]["seconds_per_image"],
          "gpu_device_of_outputs": out["0"]["device_used"],
          "detections_cpu": n_cpu, "detections_gpu": n_gpu, "matched_same_class_iou_gt_0.9": same_cls_matched,
          "unmatched": unmatched, "min_iou_matched": round(min_iou, 4), "max_conf_diff_matched": round(max_conf_diff, 5),
          "peak_gpu_memory_mb": round(torch.cuda.max_memory_allocated() / 2**20, 1)})
s["passed"] = n_cpu == n_gpu and unmatched == 0 and max_conf_diff < 0.01 and "cuda" in s["gpu_device_of_outputs"]
s["best_pt_sha256_unchanged"] = sha(W) == sha_before
res["ultralytics_smoke_test"] = s
print(json.dumps(s, indent=1), flush=True)
res["ALL_PASSED"] = bool(k["passed"] and s["passed"] and s["best_pt_sha256_unchanged"] and res.get("sm_supported_by_build"))
OUT.write_text(json.dumps(res, indent=1), encoding="utf-8")
print("ALL_PASSED", res["ALL_PASSED"])
