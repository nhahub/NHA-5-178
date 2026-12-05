"""M6.3 baseline re-scoring: best.pt @ imgsz 320 on the derived test_clean_v2 (and valid_v2), M6.1 harness unchanged.

python -B -I m6_3_baseline.py <project_dir> <build_dir>   -> writes <build_dir>/baseline/* only (must not exist)
Harness: scripts/m5_eval_copy.py, byte-identical copy (sha256 c1bb0c2e...), CPU, production .venv, no labels.cache.
Protocol as M6.1: mAP with validator-style NMS; thresholds selected on valid_v2 (production-style NMS, IoU 0.50,
conf > t, sweep 0.05..0.80), then applied unchanged to test_clean_v2. Bootstrap: 2,000 image-level resamples, seed 20261204.
Sanity check: the original 334-image test-clean (read-only, dataset/processed/PPE/test) is re-scored and must reproduce
M6.1 (mAP50 0.6202); the 7 removed mirrored-twin images are also scored on their own.
"""
import csv, json, sys, time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import m5_eval_copy as M  # noqa: E402
from ultralytics.utils.metrics import ap_per_class  # noqa: E402

PROJECT, OUT = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve() / "baseline"
assert not OUT.exists()
assert M.sha256(HERE / "m5_eval_copy.py") == "c1bb0c2e253120ff8ebbdd268e4f5053b94f678a61749868509b40ce187e4e39"
DS, DST = PROJECT / "dataset/processed/PPE", PROJECT / "dataset/derived/ppe_m6_v1"
W = (PROJECT / "../runs/detect/runs/PPE/balanced_30_epochs/weights/best.pt").resolve()
assert M.sha256(W) == "949868ad6938a30ac1b380c25e0ceb6eebb17ece9fbf0a00953b453143503f23"
M.IMGSZ = 320
CLASSES = list(M.NAMES.values())
SWEEP = [round(0.05 + 0.01 * i, 2) for i in range(76)]
MIRRORED7 = {"helmet_jacket_00857", "helmet_jacket_01370", "helmet_jacket_01491", "helmet_jacket_01893",
             "helmet_jacket_01978", "helmet_jacket_08579", "helmet_jacket_09016"}
watch = [DST, DS / "test", DS / "valid", W]
before = M.tree_manifest(watch)
t0 = time.time()

v2_files = M.load_split(DST / "valid"); t2_files = M.load_split(DST / "test_clean_v2")
old_test = M.load_split(DS / "test")
old_clean = [p for p in old_test if M.stem_of(p.name) not in M.LEAKED]
removed7 = [p for p in old_clean if M.stem_of(p.name) in MIRRORED7]
assert (len(v2_files), len(t2_files), len(old_clean), len(removed7)) == (326, 327, 334, 7)
assert {p.name for p in t2_files} == {p.name for p in old_clean} - {p.name for p in removed7}

recs = {}
recs["valid_v2"], _ = M.run_inference(W, DST / "valid", v2_files, log_every=10000)
recs["test_clean_v2"], sec = M.run_inference(W, DST / "test_clean_v2", t2_files, log_every=10000)
recs["test_clean_334_original"], _ = M.run_inference(W, DS / "test", old_clean, log_every=10000)
recs["removed_7_mirrored"] = [r for r in recs["test_clean_334_original"] if r["stem"] in MIRRORED7]


def fbeta(p, r, b):
    return (1 + b * b) * p * r / (b * b * p + r) if p + r else 0.0


def best_t(records, beta):
    out = {}
    for c in CLASSES:
        rows = []
        for t in SWEEP:
            x = M.threshold_counts(records, t)[c]
            rows.append((round(fbeta(x["precision"], x["recall"], beta), 6), x["recall"], -t, t))
        out[c] = max(rows)[3]
    return out


def apply(records, th):
    res, T, F, N = {}, 0, 0, 0
    for c in CLASSES:
        x = M.threshold_counts(records, th[c])[c]
        res[c] = {"threshold": th[c], "tp": x["tp"], "fp": x["fp"], "fn": x["fn"], "precision": round(x["precision"], 4),
                  "recall": round(x["recall"], 4), "f1": round(x["f1"], 4)}
        T += x["tp"]; F += x["fp"]; N += x["fn"]
    P, R = (T / (T + F) if T + F else 0.0), (T / (T + N) if T + N else 0.0)
    res["ALL(micro)"] = {"tp": T, "fp": F, "fn": N, "precision": round(P, 4), "recall": round(R, 4), "f1": round(fbeta(P, R, 1), 4)}
    return res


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


res = {"weights": "best.pt (949868ad...3f23)", "imgsz": 320, "device": "cpu", "sets": {}}
for k, r in recs.items():
    res["sets"][k] = {"map_validator_nms": M.map_metrics(r, "val"), "map_production_nms": M.map_metrics(r, "prod")["aggregate"],
                      "at_0.25": {c: {kk: (round(vv, 4) if isinstance(vv, float) else int(vv)) for kk, vv in v.items()}
                                  for c, v in M.threshold_counts(r, 0.25).items()}}
th_f1, th_f2 = best_t(recs["valid_v2"], 1), best_t(recs["valid_v2"], 2)
res["thresholds_selected_on_valid_v2"] = {"max_f1": th_f1, "max_f2": th_f2}
res["test_clean_v2_uniform_0.25"] = apply(recs["test_clean_v2"], {c: 0.25 for c in CLASSES})
res["test_clean_v2_valid_v2_f1_thresholds"] = apply(recs["test_clean_v2"], th_f1)
res["test_clean_v2_valid_v2_f2_thresholds"] = apply(recs["test_clean_v2"], th_f2)

items = per_image(recs["test_clean_v2"]); n = len(items)
rng = np.random.default_rng(20261204)
bs = np.array([mAP(items, rng.integers(0, n, n)) for _ in range(2000)])
res["bootstrap_test_clean_v2"] = {"resamples": 2000, "seed": 20261204, "images": n,
                                  "mAP50_ci95": [round(float(np.percentile(bs[:, 0], q)), 4) for q in (2.5, 97.5)],
                                  "mAP50_95_ci95": [round(float(np.percentile(bs[:, 1], q)), 4) for q in (2.5, 97.5)]}
old = res["sets"]["test_clean_334_original"]["map_validator_nms"]["aggregate"]["map50"]
res["sanity_reproduces_m6_1_test_clean"] = {"map50": round(old, 4), "m6_1_value": 0.6202, "identical": round(old, 4) == 0.6202}
res["cpu_seconds_per_image_test_clean_v2"] = round(sec / len(t2_files), 4)
after = M.tree_manifest(watch)
res["read_only_manifest"] = {"before": before, "after": after, "identical": before == after}
res["seconds"] = round(time.time() - t0, 1)
OUT.mkdir()
(OUT / "baseline_metrics.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
rows = []
for k in recs:
    a = res["sets"][k]["map_validator_nms"]
    row = {"set": k, "images": a["aggregate"]["images"], "instances": a["aggregate"]["instances"],
           "mAP50": round(a["aggregate"]["map50"], 4), "mAP50_95": round(a["aggregate"]["map50_95"], 4)}
    for c in CLASSES:
        row[f"AP50_{c}"] = round(a["per_class"].get(c, {}).get("ap50", float("nan")), 4)
        row[f"P@0.25_{c}"] = res["sets"][k]["at_0.25"][c]["precision"]; row[f"R@0.25_{c}"] = res["sets"][k]["at_0.25"][c]["recall"]
    rows.append(row)
with open(OUT / "baseline_summary.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
for r in rows:
    print(r, flush=True)
print(json.dumps({k: res[k] for k in ("thresholds_selected_on_valid_v2", "bootstrap_test_clean_v2", "sanity_reproduces_m6_1_test_clean",
                                      "read_only_manifest", "seconds")}, indent=1))
print("uniform0.25", res["test_clean_v2_uniform_0.25"]["ALL(micro)"], "validF1", res["test_clean_v2_valid_v2_f1_thresholds"]["ALL(micro)"],
      "validF2", res["test_clean_v2_valid_v2_f2_thresholds"]["ALL(micro)"])
