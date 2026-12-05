"""M6.1 add-on: paired image-level bootstrap of test-clean mAP differences against the baseline best.pt@320.

python -B -I m6_1_bootstrap.py <project_dir> <out_dir>   -> writes <out_dir>/bootstrap.json only (must not exist).
Same harness/inference as m6_1_eval.py; matching is computed once per image, resamples reuse it (2,000 resamples, seed 20261204).
"""
import json, sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import m5_eval_copy as M  # noqa: E402
from ultralytics.utils.metrics import ap_per_class  # noqa: E402

PROJECT, OUT = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
assert not (OUT / "bootstrap.json").exists()
DS = PROJECT / "dataset/processed/PPE"
W = {"best.pt": (PROJECT / "../runs/detect/runs/PPE/balanced_30_epochs/weights/best.pt").resolve(), "best_416.pt": PROJECT / "best_416.pt"}
CONFIGS = [("best.pt", 320), ("best.pt", 416), ("best_416.pt", 416), ("best_416.pt", 640), ("best.pt", 640), ("best_416.pt", 320)]
files = [p for p in M.load_split(DS / "test") if M.stem_of(p.name) not in M.LEAKED]
assert len(files) == 334


def per_image(records):
    out = []
    for r in records:
        p = M.sort_desc(r["val"])
        out.append((M.match(p["boxes"], p["cls"], r["gt_boxes"], r["gt_cls"]), p["conf"], p["cls"], r["gt_cls"]))
    return out


def mAP(items, idx):
    tp = np.concatenate([items[i][0] for i in idx]).reshape(-1, 10); conf = np.concatenate([items[i][1] for i in idx])
    pc = np.concatenate([items[i][2] for i in idx]); tc = np.concatenate([items[i][3] for i in idx])
    ap = ap_per_class(tp, conf, pc, tc, names=M.NAMES)[5]
    return float(ap[:, 0].mean()), float(ap.mean())


items = {}
for w, sz in CONFIGS:
    M.IMGSZ = sz
    recs, _ = M.run_inference(W[w], DS / "test", files, log_every=10000)
    items[f"{w}@{sz}"] = per_image(recs)
    print("done", w, sz, mAP(items[f"{w}@{sz}"], range(len(files))), flush=True)
rng = np.random.default_rng(20261204)
B, n = 2000, len(files)
samples = [rng.integers(0, n, n) for _ in range(B)]
base = "best.pt@320"
bm = np.array([mAP(items[base], s) for s in samples])
res = {"resamples": B, "images": n, "baseline": base, "configs": {}}
for k in items:
    full = mAP(items[k], range(n))
    m = np.array([mAP(items[k], s) for s in samples])
    d50, d95 = m[:, 0] - bm[:, 0], m[:, 1] - bm[:, 1]
    res["configs"][k] = {"mAP50": round(full[0], 4), "mAP50_95": round(full[1], 4),
                         "mAP50_95ci": [round(float(np.percentile(m[:, 0], q)), 4) for q in (2.5, 97.5)],
                         "delta_mAP50_vs_baseline": round(full[0] - mAP(items[base], range(n))[0], 4),
                         "delta_mAP50_95ci": [round(float(np.percentile(d50, q)), 4) for q in (2.5, 97.5)],
                         "P_delta_mAP50_gt_0": round(float((d50 > 0).mean()), 3),
                         "delta_mAP50_95_95ci": [round(float(np.percentile(d95, q)), 4) for q in (2.5, 97.5)],
                         "P_delta_mAP50_95_gt_0": round(float((d95 > 0).mean()), 3)}
    print(k, res["configs"][k], flush=True)
(OUT / "bootstrap.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
