"""M6.1: image-size and per-class confidence-threshold evaluation of best.pt and best_416.pt (offline, read-only).

python -B -I m6_1_eval.py <project_dir> <out_dir>
Reuses the validated M5 Phase 1 harness (scripts/m5_eval_copy.py, byte-identical copy, SHA256 c1bb0c2e...) for
inference (one forward pass, validator-style and production-style NMS from the same tensor), Ultralytics matching and
101-point AP. Only the module-level IMGSZ is changed per run. CPU only, production .venv, no labels.cache touched.

Threshold protocol (no test-set tuning):
  * per-class thresholds are SELECTED on the valid split (production-style NMS, class-aware match at IoU 0.50, conf > t);
  * they are then APPLIED unchanged to test-clean and compared with the uniform production threshold 0.25;
  * the test-clean "oracle" optimum is reported only as an optimistic upper bound.
Writes only new files inside <out_dir>.
"""
import csv, hashlib, json, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import m5_eval_copy as M  # noqa: E402

PROJECT, OUT = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
assert (PROJECT / "runs") in OUT.parents
DS = PROJECT / "dataset/processed/PPE"
MODELS = {"best.pt": (PROJECT / "../runs/detect/runs/PPE/balanced_30_epochs/weights/best.pt").resolve(),
          "best_416.pt": PROJECT / "best_416.pt"}
EXPECTED = {"best.pt": "949868ad6938a30ac1b380c25e0ceb6eebb17ece9fbf0a00953b453143503f23",
            "best_416.pt": "40ec20e979774f34d9efc4bbbe64321b569f5776a304f3e16bf4a9403ebc4e63"}
SIZES = [320, 416, 640]
SWEEP = [round(0.05 + 0.01 * i, 2) for i in range(76)]          # 0.05 .. 0.80
CLASSES = list(M.NAMES.values())
for f in ("metrics.json", "summary.csv", "threshold_sweep.csv", "per_class_thresholds.csv"):
    assert not (OUT / f).exists(), f"refusing to overwrite {f}"
assert M.sha256(HERE / "m5_eval_copy.py") == "c1bb0c2e253120ff8ebbdd268e4f5053b94f678a61749868509b40ce187e4e39"

sha_before = {k: M.sha256(p) for k, p in MODELS.items()}
assert sha_before == EXPECTED, sha_before
watch = [DS / "test", DS / "valid", DS / "train", DS / "train_balanced", DS / "data.yaml", DS / "data_balanced.yaml", *MODELS.values()]
manifest_before = M.tree_manifest(watch)

valid_files = M.load_split(DS / "valid")
test_files = M.load_split(DS / "test")
clean_names = {p.name for p in test_files if M.stem_of(p.name) not in M.LEAKED}
assert len(test_files) == 343 and len(clean_names) == 334, (len(test_files), len(clean_names))


def fbeta(p, r, b):
    return (1 + b * b) * p * r / (b * b * p + r) if p + r else 0.0


def sweep(records):
    """{class: [(t, tp, fp, fn, P, R, F1, F2)]} at each threshold in SWEEP."""
    out = {c: [] for c in CLASSES}
    for t in SWEEP:
        rows = M.threshold_counts(records, t)
        for c in CLASSES:
            x = rows[c]
            out[c].append((t, x["tp"], x["fp"], x["fn"], x["precision"], x["recall"], x["f1"], fbeta(x["precision"], x["recall"], 2)))
    return out


def best_t(sw, col):            # col 6 = F1, 7 = F2; ties -> higher recall, then lower threshold
    return {c: max(sw[c], key=lambda z: (round(z[col], 6), z[5], -z[0]))[0] for c in CLASSES}


def apply_thresholds(records, th):
    """Per-class thresholds applied to the production-style predictions (conf > t_c), IoU 0.50 class-aware."""
    res = {}
    for c_id, c in M.NAMES.items():
        r = M.threshold_counts(records, th[c])[c]
        res[c] = {k: (round(v, 4) if isinstance(v, float) else int(v)) for k, v in r.items()}
        res[c]["threshold"] = th[c]
    tp = sum(res[c]["tp"] for c in CLASSES); fp = sum(res[c]["fp"] for c in CLASSES); fn = sum(res[c]["fn"] for c in CLASSES)
    P = tp / (tp + fp) if tp + fp else 0.0; R = tp / (tp + fn) if tp + fn else 0.0
    res["ALL(micro)"] = {"tp": tp, "fp": fp, "fn": fn, "precision": round(P, 4), "recall": round(R, 4), "f1": round(fbeta(P, R, 1), 4)}
    return res


results, sweep_rows, summary_rows, thr_rows = {}, [], [], []
t_all = time.time()
for mname, mpath in MODELS.items():
    for sz in SIZES:
        M.IMGSZ = sz
        key = f"{mname}@{sz}"
        print(f"=== {key}", flush=True)
        vrec, vsec = M.run_inference(mpath, DS / "valid", valid_files, log_every=1000)
        trec, tsec = M.run_inference(mpath, DS / "test", test_files, log_every=1000)
        crec = [r for r in trec if r["name"] in clean_names]
        sets = {"valid": vrec, "test_full": trec, "test_clean": crec}
        ent = {"imgsz": sz, "weights": mname, "cpu_seconds_per_image": round((vsec + tsec) / (len(vrec) + len(trec)), 4), "sets": {}}
        for sname, recs in sets.items():
            ent["sets"][sname] = {"map_validator_nms": M.map_metrics(recs, "val"), "map_production_nms": M.map_metrics(recs, "prod"),
                                  "at_0.25": M.threshold_counts(recs, 0.25)}
        sv, sc = sweep(vrec), sweep(crec)
        th_f1, th_f2 = best_t(sv, 6), best_t(sv, 7)
        oracle_f1 = best_t(sc, 6)
        ent["thresholds_selected_on_valid"] = {"max_f1": th_f1, "max_f2": th_f2}
        ent["test_clean_uniform_0.25"] = apply_thresholds(crec, {c: 0.25 for c in CLASSES})
        ent["test_clean_valid_f1_thresholds"] = apply_thresholds(crec, th_f1)
        ent["test_clean_valid_f2_thresholds"] = apply_thresholds(crec, th_f2)
        ent["test_clean_oracle_f1_thresholds_OPTIMISTIC"] = apply_thresholds(crec, oracle_f1)
        results[key] = ent
        for sname, sw in (("valid", sv), ("test_clean", sc)):
            for c in CLASSES:
                for t, tp, fp, fn, P, R, F1, F2 in sw[c]:
                    sweep_rows.append([mname, sz, sname, c, t, tp, fp, fn, round(P, 4), round(R, 4), round(F1, 4), round(F2, 4)])
        for sname in sets:
            a = ent["sets"][sname]["map_validator_nms"]
            row = {"weights": mname, "imgsz": sz, "set": sname, "images": a["aggregate"]["images"], "instances": a["aggregate"]["instances"],
                   "mAP50": round(a["aggregate"]["map50"], 4), "mAP50_95": round(a["aggregate"]["map50_95"], 4),
                   "mAP50_prodNMS": round(ent["sets"][sname]["map_production_nms"]["aggregate"]["map50"], 4)}
            for c in CLASSES:
                pc = a["per_class"].get(c, {})
                row[f"AP50_{c}"] = round(pc.get("ap50", float("nan")), 4)
                z = ent["sets"][sname]["at_0.25"][c]
                row[f"P@0.25_{c}"] = round(z["precision"], 4); row[f"R@0.25_{c}"] = round(z["recall"], 4)
            row["cpu_s_per_img"] = ent["cpu_seconds_per_image"]
            summary_rows.append(row)
        for variant, th in (("uniform_0.25", None), ("valid_f1", th_f1), ("valid_f2", th_f2), ("oracle_f1_OPTIMISTIC", oracle_f1)):
            r = ent["test_clean_" + {"uniform_0.25": "uniform_0.25", "valid_f1": "valid_f1_thresholds", "valid_f2": "valid_f2_thresholds",
                                     "oracle_f1_OPTIMISTIC": "oracle_f1_thresholds_OPTIMISTIC"}[variant]]
            for c in CLASSES + ["ALL(micro)"]:
                x = r[c]
                thr_rows.append([mname, sz, variant, c, x.get("threshold", ""), x["tp"], x["fp"], x["fn"], x["precision"], x["recall"], x["f1"]])
        print(f"  valid mAP50 {ent['sets']['valid']['map_validator_nms']['aggregate']['map50']:.4f}  "
              f"test-clean mAP50 {ent['sets']['test_clean']['map_validator_nms']['aggregate']['map50']:.4f}  "
              f"mAP50-95 {ent['sets']['test_clean']['map_validator_nms']['aggregate']['map50_95']:.4f}  "
              f"{ent['cpu_seconds_per_image']}s/img  thr_f1 {th_f1}", flush=True)

sha_after = {k: M.sha256(p) for k, p in MODELS.items()}
manifest_after = M.tree_manifest(watch)
meta = {"harness": "scripts/m5_eval_copy.py (byte-identical copy of M5 Phase 1 m5_eval.py, sha256 c1bb0c2e...)",
        "device": "cpu (production .venv)", "nms_conf": M.NMS_CONF, "nms_iou": M.NMS_IOU, "max_det": M.MAX_DET,
        "threshold_sweep": [SWEEP[0], SWEEP[-1], 0.01], "threshold_match_iou": 0.5,
        "test_clean_excluded_frames": sorted(p.name for p in test_files if p.name not in clean_names),
        "checkpoint_sha256_before": sha_before, "checkpoint_sha256_after": sha_after,
        "read_only_manifest_before": manifest_before, "read_only_manifest_after": manifest_after,
        "manifest_identical": manifest_before == manifest_after and sha_before == sha_after,
        "total_seconds": round(time.time() - t_all, 1)}
(OUT / "metrics.json").write_text(json.dumps({"meta": meta, "results": results}, indent=1), encoding="utf-8")
with open(OUT / "summary.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(summary_rows[0].keys())); w.writeheader(); w.writerows(summary_rows)
with open(OUT / "threshold_sweep.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f); w.writerow(["weights", "imgsz", "set", "class", "threshold", "tp", "fp", "fn", "precision", "recall", "f1", "f2"]); w.writerows(sweep_rows)
with open(OUT / "per_class_thresholds.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f); w.writerow(["weights", "imgsz", "variant", "class", "threshold", "tp", "fp", "fn", "precision", "recall", "f1"]); w.writerows(thr_rows)
print(json.dumps(meta, indent=1))
