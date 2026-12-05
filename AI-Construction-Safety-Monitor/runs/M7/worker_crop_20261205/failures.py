"""Failure analysis of worker-crop detection vs the current full-image detection (READ-ONLY).

Reads eval_<split>.json (from crop_eval.py), compares method B (default C10) with A at the production operating
point (conf >= 0.25, IoU >= 0.5 matching, same matcher as crop_eval.py) and draws example panels into examples/.
Usage: python -B -I failures.py <project> <eval.json> <method B> <out.json>
"""
import json
import sys
from collections import Counter
from pathlib import Path

import cv2
import numpy as np

project = Path(sys.argv[1]).resolve()
data = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
B, OUT = sys.argv[3], Path(sys.argv[4])
EX = OUT.parent / "examples"
EX.mkdir(exist_ok=True)
sys.path.insert(0, str(project / "src"))
from monitoring.association import associate_ppe, region_for_person, overlap_fraction, PPE_TYPES  # noqa: E402

KW = dict(min_confidence=0.5, min_overlap=0.6, ambiguity_margin=0.15)
SPLIT = data["summary"]["split"]
COLORS = {"Helmet": (61, 128, 21), "NoHelmet": (38, 38, 220), "Vest": (110, 118, 15), "NoVest": (12, 65, 194)}


def iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0])); iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy; u = (a[2]-a[0])*(a[3]-a[1]) + (b[2]-b[0])*(b[3]-b[1]) - inter
    return inter / u if u > 0 else 0.0


def match(dets, gts):
    """returns (det -> gt index or None), same greedy rule as crop_eval.py, per class."""
    res = {}
    for cls in PPE_TYPES:
        g = [(i, x) for i, x in enumerate(gts) if x["class_name"] == cls]
        used = set()
        for j, d in sorted([(j, d) for j, d in enumerate(dets) if d["c"] == cls], key=lambda x: -x[1]["s"]):
            best, bi = 0.5, None
            for i, x in g:
                if i in used:
                    continue
                v = iou(d["b"], x["box"])
                if v >= best:
                    best, bi = v, i
            if bi is not None:
                used.add(bi)
            res[j] = bi
    return res


def edge_touch(box, crop, tol=2):
    return box[0] <= crop[0] + tol or box[1] <= crop[1] + tol or box[2] >= crop[2] - tol or box[3] >= crop[3] - tol


stats = Counter()
loc_iou = {"A": [], B: []}
examples = {"B_only_tp": [], "B_only_fp": [], "A_only_tp": [], "cross_worker": []}
worker_groups = {g: {m: Counter() for m in ("A", B)} for g in ("border", "overlapping", "isolated_inside")}
for r in data["records"]:
    gts, people = r["gts"], r["people"]
    W, H = r["W"], r["H"]
    a = [d for d in r["dets"]["A"] if d["s"] >= 0.25]
    b = [d for d in r["dets"][B] if d["s"] >= 0.25]
    ma, mb = match(a, gts), match(b, gts)
    ga = {v for v in ma.values() if v is not None}
    gb = {v for v in mb.values() if v is not None}
    # GT-level outcomes
    for i, g in enumerate(gts):
        inside = any(p["box"][0] <= (g["box"][0]+g["box"][2])/2 <= p["box"][2] and p["box"][1] <= (g["box"][1]+g["box"][3])/2 <= p["box"][3] for p in people)
        if i in gb and i not in ga:
            stats["gt_found_only_by_B"] += 1
            examples["B_only_tp"].append((r["image"], g["class_name"]))
        elif i in ga and i not in gb:
            stats["gt_found_only_by_A"] += 1
            stats["gt_found_only_by_A_" + ("inside_a_person" if inside else "outside_every_person")] += 1
            examples["A_only_tp"].append((r["image"], g["class_name"], inside))
        elif i in ga and i in gb:
            stats["gt_found_by_both"] += 1
            da = next(a[j]["b"] for j, v in ma.items() if v == i); db = next(b[j]["b"] for j, v in mb.items() if v == i)
            loc_iou["A"].append(iou(da, g["box"])); loc_iou[B].append(iou(db, g["box"]))
            stats["both_box_iou_A_vs_B_sum"] += iou(da, db)
        else:
            stats["gt_missed_by_both"] += 1
    # false positives of B
    for j, d in enumerate(b):
        if mb[j] is not None:
            continue
        shared = any(x["c"] == d["c"] and iou(x["b"], d["b"]) >= 0.5 for k, x in enumerate(a) if ma[k] is None)
        stats["B_fp_shared_with_A" if shared else "B_fp_only_B"] += 1
        if not shared:
            examples["B_only_fp"].append((r["image"], d["c"], d["s"]))
            # where do B-only false positives come from?
            owner = next((p for p in people if p["person_id"] == d["o"]), None)
            if owner is not None:
                ob = owner["box"]
                pw, ph = 0.1 * (ob[2]-ob[0]), 0.1 * (ob[3]-ob[1])
                crop = [max(0, ob[0]-pw), max(0, ob[1]-ph), min(W, ob[2]+pw), min(H, ob[3]+ph)]
                stats["B_only_fp_touching_crop_edge"] += edge_touch(d["b"], crop)
                kind = PPE_TYPES[d["c"]][0]
                if overlap_fraction(d["b"], region_for_person(ob, kind)) < 0.6:
                    stats["B_only_fp_outside_owner_region"] += 1
    for j, d in enumerate(a):
        if ma[j] is None:
            stats["A_fp"] += 1
    stats["B_fp_total"] += sum(1 for j in range(len(b)) if mb[j] is None)
    # cross-worker: a crop detection that the production association gives to a different worker
    if people:
        recs = associate_ppe([{"person_id": p["person_id"], "box": p["box"], "confidence": p["confidence"]} for p in people],
                             [{"class_name": d["c"], "confidence": d["s"], "box": d["b"]} for d in b], **KW)
        for rec in recs:
            for e in rec["associated_ppe"]:
                d = b[e["detection_id"] - 1]
                stats["B_associated"] += 1
                if d["o"] is not None and d["o"] != rec["person_id"]:
                    stats["B_associated_to_other_worker_than_crop_owner"] += 1
                    examples["cross_worker"].append((r["image"], d["c"], d["o"], rec["person_id"], mb[e["detection_id"] - 1] is not None))
    # partial / overlapping workers: worker-level outcome vs derived GT
    for k, p in enumerate(people):
        bx = p["box"]
        border = bx[0] <= 2 or bx[1] <= 2 or bx[2] >= W - 2 or bx[3] >= H - 2
        overl = any(iou(bx, q["box"]) > 0.1 for q in people if q is not p)
        group = "border" if border else ("overlapping" if overl else "isolated_inside")
        for m in ("A", B):
            for g, s in zip(r["gt_status"][k], r["worker"][m][k]):
                if g == "UNKNOWN":
                    continue
                c = worker_groups[group][m]
                c["items"] += 1; c["correct"] += s == g; c["wrong"] += s not in ("UNKNOWN", g); c["unknown"] += s == "UNKNOWN"

stats = dict(stats)
stats["both_box_iou_A_vs_B_mean"] = round(stats.pop("both_box_iou_A_vs_B_sum", 0) / max(1, stats.get("gt_found_by_both", 0)), 4)
out = {"split": SPLIT, "B": B, "counts": stats,
       "localisation_iou_with_gt_when_both_find_it": {m: round(float(np.mean(v)), 4) for m, v in loc_iou.items()},
       "worker_groups": {g: {m: dict(c) | {"correct_rate": round(c["correct"] / c["items"], 4) if c["items"] else None,
                                           "wrong_rate": round(c["wrong"] / c["items"], 4) if c["items"] else None}
                             for m, c in v.items()} for g, v in worker_groups.items()},
       "classes": {k: dict(Counter(x[1] for x in v)) for k, v in examples.items()}}


# ------------------------------------------------------------------ example panels
def panel(rec, method, title):
    img = cv2.imread(str(project / "dataset/processed/PPE" / SPLIT / "images" / rec["image"]))
    scale = 640 / max(img.shape[:2])
    img = cv2.resize(img, (round(img.shape[1] * scale), round(img.shape[0] * scale)))
    S = lambda b: tuple(int(round(v * scale)) for v in b)  # noqa: E731
    dets = [d for d in rec["dets"][method] if d["s"] >= 0.25]
    m = match(dets, rec["gts"])
    for p in rec["people"]:
        x1, y1, x2, y2 = S(p["box"]); cv2.rectangle(img, (x1, y1), (x2, y2), (235, 99, 37), 1)
    for g in rec["gts"]:
        x1, y1, x2, y2 = S(g["box"]); cv2.rectangle(img, (x1, y1), (x2, y2), (255, 255, 255), 3)
    for j, d in enumerate(dets):
        x1, y1, x2, y2 = S(d["b"]); col = COLORS[d["c"]]
        cv2.rectangle(img, (x1, y1), (x2, y2), col, 2)
        txt = f"{d['c']} {d['s']:.2f}{'' if m[j] is not None else ' FP'}"
        cv2.putText(img, txt, (x1, max(12, y1 - 3)), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (0, 0, 0), 3)
        cv2.putText(img, txt, (x1, max(12, y1 - 3)), cv2.FONT_HERSHEY_SIMPLEX, 0.42, col if m[j] is not None else (0, 0, 255), 1)
    cv2.rectangle(img, (0, 0), (img.shape[1], 22), (30, 30, 30), -1)
    cv2.putText(img, title, (5, 16), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
    return img


by_name = {r["image"]: r for r in data["records"]}
chosen = []
for kind, n in (("B_only_tp", 3), ("B_only_fp", 3), ("A_only_tp", 2), ("cross_worker", 2)):
    counts = Counter(x[0] for x in examples[kind])
    for name, _ in counts.most_common():
        if name not in [c[1] for c in chosen]:
            chosen.append((kind, name))
            if sum(1 for c in chosen if c[0] == kind) >= n:
                break
files = []
for i, (kind, name) in enumerate(chosen):
    r = by_name[name]
    left, right = panel(r, "A", "A: full image (current)"), panel(r, B, f"{B}: worker crops")
    h = max(left.shape[0], right.shape[0])
    pad = lambda im: cv2.copyMakeBorder(im, 0, h - im.shape[0], 0, 0, cv2.BORDER_CONSTANT, value=(255, 255, 255))  # noqa: E731
    f = EX / f"{i+1:02d}_{kind}_{Path(name).stem[:20]}.png"
    cv2.imwrite(str(f), np.hstack([pad(left), np.full((h, 6, 3), 255, np.uint8), pad(right)]))
    files.append({"file": f.name, "kind": kind, "image": name})
out["example_files"] = files
OUT.write_text(json.dumps(out, indent=1), encoding="utf-8")
print(json.dumps(out, indent=1))
