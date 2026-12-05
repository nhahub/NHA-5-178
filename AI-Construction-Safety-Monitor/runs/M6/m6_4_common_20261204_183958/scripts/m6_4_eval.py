"""M6.4 evaluation of the A/B/C checkpoints on the frozen test_clean_v2 (327 images), against the best.pt@320 baseline.

.venv-gpu/Scripts/python -B -I m6_4_eval.py <project_dir> <common_dir> <run_A> <run_B> <run_C>  -> <common_dir>/eval/* (must not exist)

Harness: scripts/m5_eval_copy.py (byte-identical, sha256 c1bb0c2e...), CPU inference, M6.1 NMS settings.
- Each option is represented by its weights/best.pt, which Ultralytics selected on valid_v2 (fitness); test_clean_v2 plays no
  part in any selection. New models are scored at imgsz 640 (their training size).
- Per-class thresholds (max-F1) are selected on valid_v2 and applied unchanged to test_clean_v2 (reference only).
- Paired image-level bootstrap (2,000 resamples, seed 20261204): the same resampled image indices for every model.
- Confusion matrix on test_clean_v2: production-style predictions at conf > 0.25, greedy one-to-one matching at IoU > 0.45
  regardless of class (rows = predicted, cols = true; 'background' = missed / spurious).
- Sanity: best.pt@320 must reproduce 0.6141 (M6.3 baseline, production .venv) before anything else is reported.
"""
import csv, json, sys, time
from pathlib import Path

import numpy as np
import torch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import m5_eval_copy as M  # noqa: E402
from ultralytics.utils.metrics import ap_per_class, box_iou  # noqa: E402

PROJECT, COMMON = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
RUNS = dict(zip("ABC", sys.argv[3:6]))
OUT = COMMON / "eval"
assert not OUT.exists()
assert M.sha256(HERE / "m5_eval_copy.py") == "c1bb0c2e253120ff8ebbdd268e4f5053b94f678a61749868509b40ce187e4e39"
DST = PROJECT / "dataset/derived/ppe_m6_v1"
PROD = (PROJECT / "../runs/detect/runs/PPE/balanced_30_epochs/weights/best.pt").resolve()
assert M.sha256(PROD) == "949868ad6938a30ac1b380c25e0ceb6eebb17ece9fbf0a00953b453143503f23"
MODELS = {"baseline best.pt@320": (PROD, 320), "reference best.pt@640": (PROD, 640)}
for k, r in RUNS.items():
    MODELS[f"{k}@640"] = (PROJECT / "runs/M6" / r / "weights/best.pt", 640)
BASE = "baseline best.pt@320"
CLASSES = list(M.NAMES.values())
SWEEP = [round(0.05 + 0.01 * i, 2) for i in range(76)]
watch = [DST / "valid", DST / "test_clean_v2", PROD] + [p for p, _ in MODELS.values()]
before = M.tree_manifest(watch)
t0 = time.time()
vfiles, tfiles = M.load_split(DST / "valid"), M.load_split(DST / "test_clean_v2")
assert (len(vfiles), len(tfiles)) == (326, 327)


def fbeta(p, r, b=1):
    return (1 + b * b) * p * r / (b * b * p + r) if p + r else 0.0


def best_t(records):
    out = {}
    for c in CLASSES:
        out[c] = max((round(fbeta(x["precision"], x["recall"]), 6), x["recall"], -t, t)
                     for t in SWEEP for x in [M.threshold_counts(records, t)[c]])[3]
    return out


def apply(records, th):
    res, T, F, N = {}, 0, 0, 0
    for c in CLASSES:
        x = M.threshold_counts(records, th[c])[c]
        res[c] = {"threshold": th[c], "tp": int(x["tp"]), "fp": int(x["fp"]), "fn": int(x["fn"]),
                  "precision": round(x["precision"], 4), "recall": round(x["recall"], 4), "f1": round(x["f1"], 4)}
        T += x["tp"]; F += x["fp"]; N += x["fn"]
    P, R = (T / (T + F) if T + F else 0.0), (T / (T + N) if T + N else 0.0)
    res["ALL(micro)"] = {"tp": int(T), "fp": int(F), "fn": int(N), "precision": round(P, 4), "recall": round(R, 4), "f1": round(fbeta(P, R), 4)}
    return res


def per_image(records):
    out = []
    for r in records:
        p = M.sort_desc(r["val"])
        out.append((M.match(p["boxes"], p["cls"], r["gt_boxes"], r["gt_cls"]), p["conf"], p["cls"], r["gt_cls"]))
    return out


def ap_by_class(items, idx):
    tp = np.concatenate([items[i][0] for i in idx]).reshape(-1, 10); conf = np.concatenate([items[i][1] for i in idx])
    pc = np.concatenate([items[i][2] for i in idx]); tc = np.concatenate([items[i][3] for i in idx])
    o = ap_per_class(tp, conf, pc, tc, names=M.NAMES)
    ap, uc = o[5], o[6]
    full = np.full((4, 2), np.nan)
    for j, c in enumerate(uc):
        full[int(c)] = (ap[j, 0], ap[j].mean())
    return np.array([ap[:, 0].mean(), ap.mean()]), full


def confusion(records, t=0.25, iou_t=0.45):
    cm = np.zeros((5, 5), int)          # rows pred (0-3, 4=background), cols true
    for r in records:
        p = r["prod"]; keep = p["conf"] > t
        pb, pcl = p["boxes"][keep], p["cls"][keep].astype(int); gb, gcl = r["gt_boxes"], r["gt_cls"].astype(int)
        used_p, used_g = set(), set()
        if len(pb) and len(gb):
            iou = box_iou(torch.as_tensor(gb), torch.as_tensor(pb)).numpy()
            for gi, pi in sorted(zip(*np.where(iou > iou_t)), key=lambda x: -iou[x[0], x[1]]):
                if gi in used_g or pi in used_p:
                    continue
                used_g.add(gi); used_p.add(pi); cm[pcl[pi], gcl[gi]] += 1
        for gi in range(len(gcl)):
            if gi not in used_g:
                cm[4, gcl[gi]] += 1
        for pi in range(len(pcl)):
            if pi not in used_p:
                cm[pcl[pi], 4] += 1
    return cm


res, items, rows = {"models": {}}, {}, []
for name, (w, sz) in MODELS.items():
    M.IMGSZ = sz
    v, _ = M.run_inference(w, DST / "valid", vfiles, log_every=10000)
    t, sec = M.run_inference(w, DST / "test_clean_v2", tfiles, log_every=10000)
    th = best_t(v)
    ent = {"weights": str(w), "weights_sha256": M.sha256(w), "imgsz": sz, "cpu_s_per_img": round(sec / len(tfiles), 4)}
    for sname, recs in (("valid_v2", v), ("test_clean_v2", t)):
        ent[sname] = {"map": M.map_metrics(recs, "val"),
                      "at_0.25": {c: {k: (round(x, 4) if isinstance(x, float) else int(x)) for k, x in d.items()}
                                  for c, d in M.threshold_counts(recs, 0.25).items()}}
    ent["thresholds_valid_v2_max_f1"] = th
    ent["test_clean_v2_valid_thresholds"] = apply(t, th)
    ent["test_clean_v2_confusion_conf0.25_iou0.45"] = confusion(t).tolist()
    res["models"][name] = ent
    items[name] = per_image(t)
    a = ent["test_clean_v2"]["map"]
    row = {"model": name, "valid_v2_mAP50": round(ent["valid_v2"]["map"]["aggregate"]["map50"], 4),
           "valid_v2_mAP50_95": round(ent["valid_v2"]["map"]["aggregate"]["map50_95"], 4),
           "test_mAP50": round(a["aggregate"]["map50"], 4), "test_mAP50_95": round(a["aggregate"]["map50_95"], 4)}
    for c in CLASSES:
        pc = a["per_class"].get(c, {})
        row[f"AP50_{c}"] = round(pc.get("ap50", float("nan")), 4); row[f"AP50_95_{c}"] = round(pc.get("ap50_95", float("nan")), 4)
        row[f"P@0.25_{c}"] = ent["test_clean_v2"]["at_0.25"][c]["precision"]; row[f"R@0.25_{c}"] = ent["test_clean_v2"]["at_0.25"][c]["recall"]
    row["cpu_s_per_img"] = ent["cpu_s_per_img"]
    rows.append(row)
    print(name, {k: row[k] for k in ("valid_v2_mAP50", "test_mAP50", "test_mAP50_95")}, flush=True)
    if name == BASE:
        assert round(a["aggregate"]["map50"], 4) == 0.6141 and round(a["aggregate"]["map50_95"], 4) == 0.4240, "baseline not reproduced"
        res["sanity_baseline_reproduced"] = True

# paired bootstrap
n = len(tfiles)
rng = np.random.default_rng(20261204)
samples = [rng.integers(0, n, n) for _ in range(2000)]
boot = {k: [ap_by_class(items[k], s) for s in samples] for k in items}
full = {k: ap_by_class(items[k], range(n)) for k in items}


def delta(a, b):
    agg = np.array([x[0] for x in boot[a]]) - np.array([x[0] for x in boot[b]])
    pcl = np.array([x[1] for x in boot[a]]) - np.array([x[1] for x in boot[b]])
    out = {}
    for j, m in enumerate(("mAP50", "mAP50_95")):
        d = agg[:, j]
        out[m] = {"delta": round(float(full[a][0][j] - full[b][0][j]), 4),
                  "ci95": [round(float(np.percentile(d, q)), 4) for q in (2.5, 97.5)], "P_gt_0": round(float((d > 0).mean()), 3)}
    for ci, c in enumerate(CLASSES):
        for j, m in enumerate(("AP50", "AP50_95")):
            d = pcl[:, ci, j]; d = d[~np.isnan(d)]
            out[f"{m}_{c}"] = {"delta": round(float(full[a][1][ci, j] - full[b][1][ci, j]), 4),
                               "ci95": [round(float(np.percentile(d, q)), 4) for q in (2.5, 97.5)], "P_gt_0": round(float((d > 0).mean()), 3)}
    return out


res["bootstrap"] = {"resamples": 2000, "seed": 20261204, "images": n, "vs_baseline": {k: delta(k, BASE) for k in items if k != BASE},
                    "pairwise": {f"{a} - {b}": delta(a, b) for a, b in (("B@640", "A@640"), ("C@640", "A@640"), ("C@640", "B@640"),
                                                                         ("A@640", "reference best.pt@640"))}}
after = M.tree_manifest(watch)
res["read_only_manifest"] = {"before": before, "after": after, "identical": before == after}
res["seconds"] = round(time.time() - t0, 1)
OUT.mkdir()
(OUT / "m6_4_eval_metrics.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
with open(OUT / "m6_4_comparison.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
with open(OUT / "m6_4_confusion_matrices_test_clean_v2.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f); w.writerow(["model", "predicted \\ true"] + CLASSES + ["background(spurious)"])
    for k, e in res["models"].items():
        for i, rr in enumerate(e["test_clean_v2_confusion_conf0.25_iou0.45"]):
            w.writerow([k, (CLASSES + ["background(missed)"])[i]] + rr)
print(json.dumps({k: {m: v[m] for m in ("mAP50", "mAP50_95", "AP50_NoHelmet", "AP50_NoVest")} for k, v in res["bootstrap"]["vs_baseline"].items()}, indent=1))
print(json.dumps({k: {m: v[m] for m in ("mAP50", "mAP50_95")} for k, v in res["bootstrap"]["pairwise"].items()}, indent=1))
print("manifest identical", res["read_only_manifest"]["identical"], "seconds", res["seconds"])
