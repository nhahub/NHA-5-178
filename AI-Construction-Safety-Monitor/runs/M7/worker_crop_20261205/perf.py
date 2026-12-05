"""Inference cost of one method, in its own process (READ-ONLY; CPU, as production).

A   = production PPEPipeline.analyze (person detection + full-image PPE + association)
C10 = person detection + PPE on each 10 %-padded worker crop + merge + the same association
R10 = person detection + head and torso crops (10 % padding) + merge + the same association
All at the production operating point (conf 0.25). Wall time per image, per worker, process CPU time,
peak working set (psutil peak_wset, Windows) before and after the run.
Usage: python -B -I perf.py <project> <method> <split> <out.json>
"""
import json
import os
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import psutil

project = Path(sys.argv[1]).resolve()
METHOD, SPLIT, OUT = sys.argv[2], sys.argv[3], Path(sys.argv[4])
os.environ["YOLO_AUTOINSTALL"] = "false"
sys.path.insert(0, str(project / "src"))
import torch  # noqa: E402
from monitoring.association import associate_ppe  # noqa: E402
from pipeline.ppe_pipeline import PPE_CLASS_NAMES, build_pipeline  # noqa: E402

proc = psutil.Process()
pipe = build_pipeline()
S = pipe.settings
kw = dict(min_confidence=S.association_min_confidence, min_overlap=S.association_min_overlap,
          ambiguity_margin=S.association_ambiguity_margin)
HELMET, VEST = {"Helmet", "NoHelmet"}, {"Vest", "NoVest"}
NAMES = list(PPE_CLASS_NAMES.values())


def ppe_predict(image, conf):   # = PPEPipeline.detect_ppe with a configurable floor (same as crop_eval.py)
    r = pipe.ppe_model.predict(source=image, imgsz=S.ppe_imgsz, conf=conf, device=S.device, verbose=False, save=False)[0]
    return [{"class_name": PPE_CLASS_NAMES[int(b.cls[0])], "confidence": float(b.conf[0]),
             "box": [float(x) for x in b.xyxy[0].tolist()]} for b in r.boxes]


def iou_one(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0])); iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / u if u > 0 else 0.0


def nms(dets, thr=0.7):
    out = []
    for cls in NAMES:
        kept = []
        for x in sorted([x for x in dets if x["class_name"] == cls], key=lambda x: -x["confidence"]):
            if all(iou_one(x["box"], k["box"]) < thr for k in kept):
                kept.append(x)
        out += kept
    return out


def padded(box, pad, W, H, y_from=0.0, y_to=1.0):
    import math
    x1, y1, x2, y2 = box
    h, w = y2 - y1, x2 - x1
    sy1, sy2 = y1 + y_from * h, y1 + y_to * h
    return (math.floor(max(0, x1 - pad * w)), math.floor(max(0, sy1 - pad * (sy2 - sy1))),
            math.ceil(min(W, x2 + pad * w)), math.ceil(min(H, sy2 + pad * (sy2 - sy1))))


def crop_op(img, people, pad, regions=None):
    H, W = img.shape[:2]
    dets = []
    for p in people:
        for y_from, y_to, keep in ([(0.0, 1.0, None)] if regions is None else regions):
            x1, y1, x2, y2 = padded(p["box"], pad, W, H, y_from, y_to)
            if x2 - x1 < 2 or y2 - y1 < 2:
                continue
            for d in ppe_predict(img[y1:y2, x1:x2], 0.25):
                if keep is None or d["class_name"] in keep:
                    b = d["box"]
                    dets.append({"class_name": d["class_name"], "confidence": d["confidence"],
                                 "box": [b[0] + x1, b[1] + y1, b[2] + x1, b[3] + y1]})
    return [{k: d[k] for k in ("class_name", "confidence", "box")} for d in nms(dets)]


def run(img):
    if METHOD == "A":
        a = pipe.analyze(img)
        return len(a["person_detections"])
    people = pipe.person_detector.detect(img)
    if METHOD == "C10":
        dets = crop_op(img, people, 0.10)
    else:
        dets = crop_op(img, people, 0.10, [(0.0, 0.45, HELMET), (0.15, 0.90, VEST)])
    associate_ppe(people, dets, **kw)
    return len(people)


images = sorted((project / "dataset/processed/PPE" / SPLIT / "images").iterdir())
for p in images[:5]:   # warm-up
    run(cv2.imread(str(p)))
mem_before = proc.memory_info()
cpu0 = proc.cpu_times()
rows = []
wall0 = time.perf_counter()
for p in images:
    img = cv2.imread(str(p))
    t0 = time.perf_counter()
    n = run(img)
    rows.append((time.perf_counter() - t0, n))
wall = time.perf_counter() - wall0
cpu1 = proc.cpu_times()
mem_after = proc.memory_info()
t = np.array([r[0] for r in rows]); w = np.array([r[1] for r in rows])
bins = {"0": w == 0, "1": w == 1, "2-3": (w >= 2) & (w <= 3), "4-7": (w >= 4) & (w <= 7), "8+": w >= 8}
out = {"method": METHOD, "split": SPLIT, "images": len(rows), "torch_threads": torch.get_num_threads(),
       "device": S.device, "cuda_available": torch.cuda.is_available(),
       "ms_per_image_mean": round(float(t.mean()) * 1000, 1), "ms_per_image_median": round(float(np.median(t)) * 1000, 1),
       "ms_per_image_p95": round(float(np.percentile(t, 95)) * 1000, 1),
       "ms_per_worker": round(float(t.sum() / max(1, w.sum())) * 1000, 1), "workers": int(w.sum()),
       "ms_by_worker_count": {k: {"images": int(m.sum()), "ms_mean": round(float(t[m].mean()) * 1000, 1) if m.any() else None}
                              for k, m in bins.items()},
       "cpu_utilisation_cores": round(((cpu1.user - cpu0.user) + (cpu1.system - cpu0.system)) / wall, 2),
       "peak_working_set_mib_after_warmup": round(mem_before.peak_wset / 2**20, 1),
       "peak_working_set_mib_end": round(mem_after.peak_wset / 2**20, 1)}
OUT.write_text(json.dumps(out, indent=1), encoding="utf-8")
print(json.dumps(out))
