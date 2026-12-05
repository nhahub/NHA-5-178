"""Paired bootstrap over images (test split): differences vs A for worker-level correct rate, wrong rate,
violation recall, and mean AP50 / per-class F1 at the operating point. AP uses the stored detections >= 0.01
(the same truncation for every method). 2,000 resamples, seed 20261205. Read-only.
Usage: python -B -I bootstrap.py <eval.json> <out.json>"""
import json, sys
import numpy as np
data = json.load(open(sys.argv[1], encoding="utf-8"))
recs = data["records"]
METHODS = ["A", "C0", "C10", "C25", "R10", "H10"]
CLASSES = ["Helmet", "NoHelmet", "NoVest", "Vest"]


def iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0])); iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy; u = (a[2]-a[0])*(a[3]-a[1]) + (b[2]-b[0])*(b[3]-b[1]) - inter
    return inter / u if u > 0 else 0.0


def flags(dets, gts):
    used, out = set(), []
    for d in sorted(dets, key=lambda x: -x["s"]):
        best, bi = 0.5, None
        for i, g in enumerate(gts):
            if i not in used and iou(d["b"], g["box"]) >= best:
                best, bi = iou(d["b"], g["box"]), i
        if bi is not None:
            used.add(bi)
        out.append((d["s"], bi is not None))
    return out


per = []   # per image: {method: {class: (flags, n_gt)}, worker: {method: (correct, wrong, items, miss_found, gt_miss)}}
for r in recs:
    item = {"det": {}, "w": {}}
    for m in METHODS:
        item["det"][m] = {c: (flags([d for d in r["dets"][m] if d["c"] == c], [g for g in r["gts"] if g["class_name"] == c]),
                              sum(g["class_name"] == c for g in r["gts"])) for c in CLASSES}
        cor = wr = it = mf = gm = 0
        for gs, ms in zip(r["gt_status"], r["worker"][m]):
            for g, s in zip(gs, ms):
                if g == "UNKNOWN":
                    continue
                it += 1; cor += s == g; wr += s not in ("UNKNOWN", g); gm += g == "MISSING"; mf += g == "MISSING" and s == "MISSING"
        item["w"][m] = (cor, wr, it, mf, gm)
    per.append(item)


def ap(fl, n):
    if n == 0:
        return np.nan
    if not fl:
        return 0.0
    fl = sorted(fl, key=lambda x: -x[0]); tp = np.cumsum([f[1] for f in fl]); fp = np.cumsum([not f[1] for f in fl])
    mrec = np.concatenate(([0.0], tp / n, [1.0])); mpre = np.concatenate(([1.0], tp / (tp + fp), [0.0]))
    mpre = np.flip(np.maximum.accumulate(np.flip(mpre))); x = np.linspace(0, 1, 101)
    return float(np.trapezoid(np.interp(x, mrec, mpre), x))


def stats(idx, m):
    out = {}
    aps, f1s = [], []
    for c in CLASSES:
        fl = [f for i in idx for f in per[i]["det"][m][c][0]]; n = sum(per[i]["det"][m][c][1] for i in idx)
        aps.append(ap(fl, n))
        op = [f for f in fl if f[0] >= 0.25]; tp = sum(f[1] for f in op); fp = len(op) - tp
        p = tp / (tp + fp) if tp + fp else 0; rc = tp / n if n else 0
        f1s.append(2 * p * rc / (p + rc) if p + rc else 0)
        out[f"F1_{c}"] = f1s[-1]
    out["mAP50"] = float(np.nanmean(aps)); out["meanF1"] = float(np.mean(f1s))
    w = np.sum([per[i]["w"][m] for i in idx], axis=0)
    out["worker_correct_rate"] = w[0] / w[2]; out["worker_wrong_rate"] = w[1] / w[2]; out["violation_recall"] = w[3] / w[4]
    return out


rng = np.random.default_rng(20261205)
n = len(per)
full = {m: stats(range(n), m) for m in METHODS}
samples = {m: [] for m in METHODS if m != "A"}
for _ in range(2000):
    idx = rng.integers(0, n, n)
    a = stats(idx, "A")
    for m in samples:
        s = stats(idx, m)
        samples[m].append({k: s[k] - a[k] for k in s})
res = {}
for m, sm in samples.items():
    res[m] = {k: {"diff": round(full[m][k] - full["A"][k], 4),
                  "ci95": [round(float(np.percentile([x[k] for x in sm], 2.5)), 4), round(float(np.percentile([x[k] for x in sm], 97.5)), 4)]}
              for k in sm[0]}
out = {"point": {m: {k: round(v, 4) for k, v in s.items()} for m, s in full.items()}, "diff_vs_A": res}
json.dump(out, open(sys.argv[2], "w", encoding="utf-8"), indent=1)
for m, d in res.items():
    print(m, " | ".join(f"{k} {v['diff']:+.3f} [{v['ci95'][0]:+.3f},{v['ci95'][1]:+.3f}]" for k, v in d.items()))
