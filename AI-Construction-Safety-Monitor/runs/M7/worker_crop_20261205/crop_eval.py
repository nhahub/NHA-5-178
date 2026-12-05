"""M7 worker-crop PPE detection: isolated experiment (no production code, data, model or database is changed).

Loads the production pipeline read-only (pipeline.ppe_pipeline.build_pipeline: best.pt, yolov8n.pt, production
settings) and imports production functions unchanged (PersonDetector.detect, associate_ppe). Runs on the labelled
dataset split and writes only into this folder.

Methods (all use the SAME person detections, PPE model, PPE imgsz 320 and the production association):
  A    current production: PPE model on the full image (pipeline.detect_ppe settings).
  C0   full-person crop, padding 0 %           -> PPE model on each crop -> boxes mapped back
  C10  full-person crop, padding 10 %
  C25  full-person crop, padding 25 %
  R10  region crops, padding 10 %: head crop (top 45 % of the person box) keeps only Helmet/NoHelmet,
       torso crop (15-90 %) keeps only Vest/NoVest
  H10  hybrid: A + C10 merged
Crop detections from different workers are merged with class-wise NMS at IoU 0.7 (the model's own NMS IoU).
Every model call is single-image (as production), conf 0.001 for AP; operating-point metrics use conf >= 0.25.

Usage: python -B -I crop_eval.py <project> <split: valid|test> <out.json> [limit]
"""
import json
import math
import os
import sys
import time
from pathlib import Path

import cv2
import numpy as np

project = Path(sys.argv[1]).resolve()
SPLIT, OUT = sys.argv[2], Path(sys.argv[3])
LIMIT = int(sys.argv[4]) if len(sys.argv) > 4 else None
os.environ["YOLO_AUTOINSTALL"] = "false"
sys.path.insert(0, str(project / "src"))
from monitoring.association import associate_ppe  # noqa: E402
from pipeline.ppe_pipeline import PPE_CLASS_NAMES, build_pipeline  # noqa: E402

NAMES = list(PPE_CLASS_NAMES.values())          # Helmet, NoHelmet, NoVest, Vest
HELMET, VEST = {"Helmet", "NoHelmet"}, {"Vest", "NoVest"}
LOW_CONF, OP_CONF, NMS_IOU = 0.001, 0.25, 0.7
IOUS = np.linspace(0.5, 0.95, 10)
HEIGHT_BINS = [(0, 40), (40, 60), (60, 100), (100, 1e9)]

pipe = build_pipeline()          # production weights + settings, loaded read-only
S = pipe.settings
assoc_kw = dict(min_confidence=S.association_min_confidence, min_overlap=S.association_min_overlap,
                ambiguity_margin=S.association_ambiguity_margin)


def ppe_predict(image, conf):
    """The production PPE call (PPEPipeline.detect_ppe) with a configurable confidence floor."""
    r = pipe.ppe_model.predict(source=image, imgsz=S.ppe_imgsz, conf=conf, device=S.device, verbose=False, save=False)[0]
    return [{"class_name": PPE_CLASS_NAMES[int(b.cls[0])], "confidence": float(b.conf[0]),
             "box": [float(x) for x in b.xyxy[0].tolist()]} for b in r.boxes]


def iou_one(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0])); iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / u if u > 0 else 0.0


def nms(dets, thr=NMS_IOU):
    """Class-wise greedy NMS (keeps the higher-confidence box); keeps the 'owner' of the kept box."""
    out = []
    for cls in NAMES:
        d = sorted([x for x in dets if x["class_name"] == cls], key=lambda x: -x["confidence"])
        kept = []
        for x in d:
            if all(iou_one(x["box"], k["box"]) < thr for k in kept):
                kept.append(x)
        out += kept
    return sorted(out, key=lambda x: -x["confidence"])


def padded(box, pad, W, H, y_from=0.0, y_to=1.0):
    """Crop rectangle (ints) for a vertical slice of the person box plus padding, clipped to the image."""
    x1, y1, x2, y2 = box
    h, w = y2 - y1, x2 - x1
    sy1, sy2 = y1 + y_from * h, y1 + y_to * h
    cx1, cx2 = math.floor(max(0, x1 - pad * w)), math.ceil(min(W, x2 + pad * w))
    cy1, cy2 = math.floor(max(0, sy1 - pad * (sy2 - sy1))), math.ceil(min(H, sy2 + pad * (sy2 - sy1)))
    return cx1, cy1, cx2, cy2


def crop_detect(img, people, pad, regions=None):
    """PPE model on each worker crop; boxes mapped back to full-image coordinates (+ crop offset), then merged."""
    H, W = img.shape[:2]
    dets, n_calls = [], 0
    for p in people:
        parts = [(0.0, 1.0, None)] if regions is None else regions
        for y_from, y_to, keep in parts:
            x1, y1, x2, y2 = padded(p["box"], pad, W, H, y_from, y_to)
            if x2 - x1 < 2 or y2 - y1 < 2:
                continue
            crop = img[y1:y2, x1:x2]
            n_calls += 1
            for d in ppe_predict(crop, LOW_CONF):
                if keep is not None and d["class_name"] not in keep:
                    continue
                b = d["box"]
                dets.append({"class_name": d["class_name"], "confidence": d["confidence"],
                             "box": [b[0] + x1, b[1] + y1, b[2] + x1, b[3] + y1], "owner": p["person_id"]})
    return nms(dets), n_calls


def load_gt(img_path, W, H):
    lab = img_path.parent.parent / "labels" / (img_path.stem + ".txt")
    gts = []
    if lab.exists():
        for line in lab.read_text().split("\n"):
            parts = line.split()
            if len(parts) == 5:
                c, cx, cy, bw, bh = int(parts[0]), *map(float, parts[1:])
                gts.append({"class_name": PPE_CLASS_NAMES[c],
                            "box": [(cx - bw / 2) * W, (cy - bh / 2) * H, (cx + bw / 2) * W, (cy + bh / 2) * H]})
    return gts


# ------------------------------------------------------------------ run
images = sorted((project / "dataset/processed/PPE" / SPLIT / "images").iterdir())[:LIMIT]
METHODS = ["A", "C0", "C10", "C25", "R10", "H10"]
REGIONS = [(0.0, 0.45, HELMET), (0.15, 0.90, VEST)]
records, consistency = [], {"checked": 0, "A_low_filtered_equals_production": 0, "identity_crop_equals_A": 0}
for n, path in enumerate(images):
    img = cv2.imread(str(path))
    H, W = img.shape[:2]
    gts = load_gt(path, W, H)
    t = {}
    t0 = time.perf_counter(); people = pipe.person_detector.detect(img); t["person"] = time.perf_counter() - t0
    t0 = time.perf_counter(); a_low = ppe_predict(img, LOW_CONF); t["A"] = time.perf_counter() - t0
    dets = {"A": a_low}
    calls = {"A": 1}
    for name, pad, regions in (("C0", 0.0, None), ("C10", 0.10, None), ("C25", 0.25, None), ("R10", 0.10, REGIONS)):
        t0 = time.perf_counter(); dets[name], calls[name] = crop_detect(img, people, pad, regions); t[name] = time.perf_counter() - t0
    dets["H10"] = nms([dict(d, owner=None) for d in a_low] + dets["C10"])
    t["H10"] = t["A"] + t["C10"]
    calls["H10"] = 1 + calls["C10"]
    if n < 25:  # consistency checks on the first images
        consistency["checked"] += 1
        prod = pipe.detect_ppe(img)
        filt = [{k: d[k] for k in ("class_name", "confidence", "box")} for d in a_low if d["confidence"] >= OP_CONF]
        consistency["A_low_filtered_equals_production"] += sorted(map(json.dumps, filt)) == sorted(map(json.dumps, prod))
        ident, _ = crop_detect(img, [{"person_id": 0, "box": [0, 0, W, H]}], 0.0)   # a crop that is the whole image
        consistency["identity_crop_equals_A"] += (sorted((d["class_name"], round(d["confidence"], 5), tuple(round(v, 3) for v in d["box"])) for d in ident)
                                                  == sorted((d["class_name"], round(d["confidence"], 5), tuple(round(v, 3) for v in d["box"])) for d in a_low))
    # worker-level: production association on each method's operating-point detections; derived GT statuses
    gt_assoc = associate_ppe(people, [dict(g, confidence=1.0) for g in gts], **assoc_kw) if people else []
    worker = {}
    for m in METHODS:
        op = [{k: d[k] for k in ("class_name", "confidence", "box")} for d in dets[m] if d["confidence"] >= OP_CONF]
        worker[m] = [(r["helmet_status"], r["vest_status"]) for r in associate_ppe(people, op, **assoc_kw)] if people else []
    records.append({
        "image": path.name, "W": W, "H": H, "gts": gts,
        "people": [{"person_id": p["person_id"], "box": p["box"], "confidence": p["confidence"],
                    "h_at_full_input": (p["box"][3] - p["box"][1]) * S.ppe_imgsz / max(W, H),
                    "h_px": p["box"][3] - p["box"][1]} for p in people],
        "gt_status": [(r["helmet_status"], r["vest_status"]) for r in gt_assoc],
        "worker": worker, "times": t, "calls": calls,
        "dets": {m: [{"c": d["class_name"], "s": round(d["confidence"], 5), "b": [round(v, 2) for v in d["box"]],
                      "o": d.get("owner")} for d in dets[m] if d["confidence"] >= 0.01] for m in METHODS},
        "dets_low": {m: [(d["class_name"], d["confidence"], d["box"]) for d in dets[m]] for m in METHODS},
    })
    if n % 50 == 0:
        print(SPLIT, n, len(images), flush=True)


# ------------------------------------------------------------------ metrics
def match(dets, gts, thr):
    """Greedy by confidence: each detection takes the unmatched same-class GT with the highest IoU >= thr."""
    used, flags = set(), []
    for d in sorted(dets, key=lambda x: -x[1]):
        best, bi = thr, None
        for i, g in enumerate(gts):
            if i in used:
                continue
            v = iou_one(d[2], g["box"])
            if v >= best:
                best, bi = v, i
        if bi is not None:
            used.add(bi)
        flags.append((d[1], bi is not None, bi))
    return flags


def ap_from(scores_tp, n_gt):
    """Ultralytics-style AP: precision envelope, 101-point interpolation, trapezoid integration."""
    if n_gt == 0:
        return float("nan")
    if not scores_tp:
        return 0.0
    arr = sorted(scores_tp, key=lambda x: -x[0])
    tp = np.cumsum([x[1] for x in arr]); fp = np.cumsum([not x[1] for x in arr])
    recall = tp / n_gt; precision = tp / (tp + fp)
    mrec = np.concatenate(([0.0], recall, [1.0])); mpre = np.concatenate(([1.0], precision, [0.0]))
    mpre = np.flip(np.maximum.accumulate(np.flip(mpre)))
    x = np.linspace(0, 1, 101)
    return float(np.trapezoid(np.interp(x, mrec, mpre), x))


def detection_metrics(method):
    out = {}
    for cls in NAMES:
        n_gt = sum(1 for r in records for g in r["gts"] if g["class_name"] == cls)
        aps = []
        for thr in IOUS:
            st = []
            for r in records:
                g = [x for x in r["gts"] if x["class_name"] == cls]
                d = [x for x in r["dets_low"][method] if x[0] == cls]
                st += [(s, ok) for s, ok, _ in match(d, g, thr)]
            aps.append(ap_from(st, n_gt))
        tp = fp = 0
        for r in records:
            g = [x for x in r["gts"] if x["class_name"] == cls]
            d = [x for x in r["dets_low"][method] if x[0] == cls and x[1] >= OP_CONF]
            f = match(d, g, 0.5)
            tp += sum(ok for _, ok, _ in f); fp += sum(not ok for _, ok, _ in f)
        fn = n_gt - tp
        p = tp / (tp + fp) if tp + fp else 0.0; rc = tp / n_gt if n_gt else 0.0
        out[cls] = {"gt": n_gt, "tp": tp, "fp": fp, "fn": fn, "precision": round(p, 4), "recall": round(rc, 4),
                    "f1": round(2 * p * rc / (p + rc), 4) if p + rc else 0.0,
                    "AP50": round(aps[0], 4), "AP50_95": round(float(np.mean(aps)), 4)}
    out["mean"] = {k: round(float(np.mean([out[c][k] for c in NAMES])), 4) for k in ("precision", "recall", "f1", "AP50", "AP50_95")}
    return out


def worker_metrics(method):
    """Per worker x PPE type against the derived GT status. UNKNOWN is never counted as correct."""
    rows = {}
    for lo, hi in HEIGHT_BINS + [(0, 1e9)]:
        key = "all" if (lo, hi) == (0, 1e9) else (f"{lo}-{int(hi)}" if hi < 1e9 else f">{lo}")
        c = {"workers": 0, "items": 0, "items_with_gt": 0, "decided": 0, "unknown": 0, "correct": 0, "wrong": 0,
             "gt_missing": 0, "missing_found": 0, "false_missing": 0, "decided_no_gt": 0}
        for r in records:
            for p, gs, ms in zip(r["people"], r["gt_status"], r["worker"][method]):
                if not lo <= p["h_at_full_input"] < hi:
                    continue
                c["workers"] += 1
                for g, m in zip(gs, ms):
                    c["items"] += 1
                    c["decided"] += m != "UNKNOWN"; c["unknown"] += m == "UNKNOWN"
                    if g == "UNKNOWN":
                        c["decided_no_gt"] += m != "UNKNOWN"
                        continue
                    c["items_with_gt"] += 1
                    c["correct"] += m == g; c["wrong"] += m not in ("UNKNOWN", g)
                    c["gt_missing"] += g == "MISSING"; c["missing_found"] += (g == "MISSING" and m == "MISSING")
                    c["false_missing"] += (g == "PRESENT" and m == "MISSING")
        g = c["items_with_gt"]
        c["correct_rate"] = round(c["correct"] / g, 4) if g else None
        c["wrong_rate"] = round(c["wrong"] / g, 4) if g else None
        c["accuracy_when_decided"] = round(c["correct"] / (c["correct"] + c["wrong"]), 4) if c["correct"] + c["wrong"] else None
        rows[key] = c
    return rows


gt_total = sum(len(r["gts"]) for r in records)
covered = 0
for r in records:   # GT PPE boxes whose centre lies inside some (10 %-padded) person box: the crop methods' ceiling
    for g in r["gts"]:
        cx, cy = (g["box"][0] + g["box"][2]) / 2, (g["box"][1] + g["box"][3]) / 2
        covered += any(padded(p["box"], 0.10, r["W"], r["H"])[0] <= cx <= padded(p["box"], 0.10, r["W"], r["H"])[2]
                       and padded(p["box"], 0.10, r["W"], r["H"])[1] <= cy <= padded(p["box"], 0.10, r["W"], r["H"])[3]
                       for p in r["people"])
summary = {
    "split": SPLIT, "images": len(records), "gt_boxes": gt_total,
    "images_without_people": sum(not r["people"] for r in records), "people": sum(len(r["people"]) for r in records),
    "gt_boxes_inside_a_detected_person_10pct": covered,
    "consistency": consistency,
    "detection": {m: detection_metrics(m) for m in METHODS},
    "worker": {m: worker_metrics(m) for m in METHODS},
    "time_s_mean": {k: round(float(np.mean([r["times"][k] for r in records])), 4) for k in ["person"] + METHODS},
    "model_calls_total": {m: int(sum(r["calls"][m] for r in records)) for m in METHODS},
}
for r in records:
    del r["dets_low"]
OUT.write_text(json.dumps({"summary": summary, "records": records}), encoding="utf-8")
print(json.dumps(summary, indent=1))
