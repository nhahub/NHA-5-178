"""M5 Phase 2 review-sample selection (deterministic, read-only). Prints pools, quotas and the selection.

Usage: python -I select_sample.py <project_dir> [--json OUT.json]
Reads: runs/M5/baseline_eval_20261203_174822/{predictions_raw.json,dataset_audit.json}, test images (pixels for quality stats).
Writes: nothing unless --json is given (Stage B only).
"""
import json, random, sys
from collections import Counter, defaultdict
from pathlib import Path
import cv2
import numpy as np

SEED = 20261203
NAMES = {0: "Helmet", 1: "NoHelmet", 2: "NoVest", 3: "Vest"}
HEAD, TORSO, NEG = {0, 1}, {2, 3}, {1, 2}
HI, OP, LOW = 0.50, 0.25, 0.10          # high-confidence, operating point (reference only), lowest displayed confidence

project = Path(sys.argv[1]).resolve()
P1 = project / "runs/M5/baseline_eval_20261203_174822"
imgs = json.loads((P1 / "predictions_raw.json").read_text())["images"]
leaked = set(json.loads((P1 / "dataset_audit.json").read_text())["confirmed_leakage"]["test_frames_excluded_from_test_clean"])
clean = [im for im in imgs if im["image"] not in leaked]


def iou(a, b):
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0])); iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    return inter / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter + 1e-9)


def greedy(preds, gts, thr):
    """Class-aware greedy matching at IoU>=0.5 on preds with conf>thr (descending conf), as in Phase 1."""
    P = sorted([p for p in preds if p[1] > thr], key=lambda p: -p[1])
    claimed, out = set(), []
    for p in P:
        best, bi = 0.0, None
        for k, g in enumerate(gts):
            if k in claimed or g[0] != p[0]:
                continue
            v = iou(p[2:], g[1:])
            if v > best:
                best, bi = v, k
        if bi is not None and best >= 0.5:
            claimed.add(bi); out.append((p, bi))
        else:
            out.append((p, None))
    return out, claimed


rows = []
for im in clean:
    gts, preds = im["gt"], im["prod"]
    W, H = im["w"], im["h"]
    cs = Counter(g[0] for g in gts)
    scope = ("both" if (cs[0] + cs[1]) and (cs[2] + cs[3]) else "head_only" if cs[0] + cs[1] else "torso_only" if cs[2] + cs[3] else "none")
    m25, claimed25 = greedy(preds, gts, OP)
    m10, claimed10 = greedy(preds, gts, LOW)
    f = set()
    for p, k in m25:
        if k is None and p[0] in NEG and p[1] >= HI:
            f.add("S1_novest_fp_high" if p[0] == 2 else "S2_nohelmet_fp_high")
        if k is None and p[0] in NEG and OP < p[1] < HI:
            f.add("S3_neg_fp_mid")
        if k is None and p[0] in {0, 3} and p[1] >= HI:
            f.add("S7_pos_fp_high")
        if k is None and any(iou(p[2:], g[1:]) >= 0.5 and g[0] != p[0] for g in gts):
            f.add("S6_wrong_class")
    # low-confidence negative-class predictions in (0.10, 0.25] that are not duplicates of a matched >0.25 box
    for p in preds:
        if p[0] in NEG and LOW < p[1] <= OP and not any(iou(p[2:], q[2:]) > 0.5 for q, _ in m25 if q[0] == p[0]):
            f.add("S4_neg_low_conf")
    for k, g in enumerate(gts):
        if k not in claimed25 and g[0] in NEG:
            f.add("S5_neg_fn")
    small = [g for g in gts if (g[3] - g[1]) * (g[4] - g[2]) / (W * H) < 0.01]
    small_fn = [k for k, g in enumerate(gts) if k not in claimed25 and (g[3] - g[1]) * (g[4] - g[2]) / (W * H) < 0.01]
    if small_fn or len(small) >= 5:
        f.add("S8_small_objects")
    heads = [g for g in gts if g[0] in HEAD]
    overlap = any(iou(a[1:], b[1:]) > 0.05 for i, a in enumerate(gts) for b in gts[i + 1:] if (a[0] in HEAD) == (b[0] in HEAD))
    npred_heads = sum(1 for p in preds if p[0] in HEAD and p[1] > OP)
    if overlap or max(len(heads), npred_heads) >= 6:
        f.add("S9_crowded_occluded_proxy")
    allmatched = len(claimed25) == len(gts) and len(gts) > 0 and all(k is not None for p, k in m25)
    if allmatched and len({g[0] for g in gts}) >= 2:
        f.add("S11_agreement_control")
    img = cv2.imdecode(np.fromfile(str(project / "dataset/processed/PPE/test/images" / im["image"]), np.uint8), cv2.IMREAD_GRAYSCALE)
    rows.append({"image": im["image"], "scope": scope, "flags": f, "luma": float(img.mean()),
                 "sharp": float(cv2.Laplacian(img, cv2.CV_64F).var()), "minside": min(W, H),
                 "classes": dict(cs), "n_gt": len(gts), "n_pred_gt010": sum(1 for p in preds if p[1] > LOW)})

lum = np.percentile([r["luma"] for r in rows], 10); shp = np.percentile([r["sharp"] for r in rows], 10)
for r in rows:
    if r["luma"] <= lum or r["sharp"] <= shp or r["minside"] < 300:
        r["flags"].add("S10_difficult_quality")

QUOTA = [  # (stratum, quota, optional scope split)
    ("S1_novest_fp_high", 12, {"head_only": 6, "other": 6}),
    ("S2_nohelmet_fp_high", 10, None),
    ("S5_neg_fn", 10, None),
    ("S3_neg_fp_mid", 8, None),
    ("S4_neg_low_conf", 8, None),
    ("S6_wrong_class", 6, None),
    ("S7_pos_fp_high", 6, None),
    ("S8_small_objects", 5, None),
    ("S9_crowded_occluded_proxy", 5, None),
    ("S10_difficult_quality", 5, None),
    ("S11_agreement_control", 5, None),
]
N_RANDOM = 20

pools = {s: sorted(r["image"] for r in rows if s in r["flags"]) for s, _, _ in QUOTA}
rng = random.Random(SEED)
by = {r["image"]: r for r in rows}
selected = {}
# 1) simple random sample first, independent of all flags (unbiased prevalence estimate)
for n in rng.sample(sorted(by), N_RANDOM):
    selected[n] = "S0_random"
# 2) targeted strata, rarest pool first, sampling uniformly at random within the pool (not top-confidence)
order = sorted(QUOTA, key=lambda q: len(pools[q[0]]))
shortfall = {}
for s, q, split in order:
    avail = [n for n in pools[s] if n not in selected]
    if split:
        picked = []
        for sc, k in split.items():
            sub = [n for n in avail if (by[n]["scope"] == sc if sc != "other" else by[n]["scope"] != "head_only")]
            picked += rng.sample(sub, min(k, len(sub)))
    else:
        picked = rng.sample(avail, min(q, len(avail)))
    if len(picked) < q:
        shortfall[s] = q - len(picked)
    for n in picked:
        selected[n] = s

# 3) pilot: 20 images drawn from the selection, stratified (seeded)
PILOT = {"S0_random": 5, "S1_novest_fp_high": 3, "S2_nohelmet_fp_high": 2, "S5_neg_fn": 2, "S3_neg_fp_mid": 1, "S4_neg_low_conf": 1,
         "S6_wrong_class": 1, "S7_pos_fp_high": 1, "S8_small_objects": 1, "S9_crowded_occluded_proxy": 1,
         "S10_difficult_quality": 1, "S11_agreement_control": 1}
prng = random.Random(SEED + 1)
pilot = []
for s, k in PILOT.items():
    if s.startswith("_"):
        continue
    cands = sorted(n for n, st in selected.items() if st == s)
    pilot += prng.sample(cands, min(k, len(cands)))
# scope fill: guarantee at least 2 images of each annotation scope in the pilot
for sc in ("head_only", "torso_only", "both"):
    while sum(by[n]["scope"] == sc for n in pilot) < 2:
        cands = sorted(n for n in selected if n not in pilot and by[n]["scope"] == sc)
        pilot.append(prng.choice(cands))

if __name__ == "__main__":
    print(f"test-clean images: {len(rows)} | scope: {dict(Counter(r['scope'] for r in rows))}")
    print("pool sizes:", {s: len(p) for s, p in pools.items()})
    print("selected:", len(selected), "| by primary stratum:", dict(Counter(selected.values())), "| shortfall:", shortfall)
    sel = [by[n] for n in selected]
    print("selected scope:", dict(Counter(r["scope"] for r in sel)))
    gtc = Counter(); [gtc.update({NAMES[int(k)]: v for k, v in r["classes"].items()}) for r in sel]
    print("GT instances in selected images:", dict(gtc), "| total GT", sum(r["n_gt"] for r in sel), "| preds>0.10", sum(r["n_pred_gt010"] for r in sel))
    allf = Counter(f for r in sel for f in r["flags"])
    print("images in selection carrying each flag (incl. secondary):", dict(sorted(allf.items())))
    print("pilot:", len(pilot), "| strata:", dict(Counter(selected[n] for n in pilot)), "| scope:", dict(Counter(by[n]["scope"] for n in pilot)))
    pg = Counter(); [pg.update({NAMES[int(k)]: v for k, v in by[n]["classes"].items()}) for n in pilot]
    print("pilot GT instances:", dict(pg), "| pilot preds>0.10:", sum(by[n]["n_pred_gt010"] for n in pilot))
    print("pilot images:", sorted(pilot))
    if "--json" in sys.argv:
        out = Path(sys.argv[sys.argv.index("--json") + 1])
        assert not out.exists()
        out.write_text(json.dumps({"seed": SEED, "selected": selected, "pilot": sorted(pilot),
                                   "rows": {n: {**by[n], "flags": sorted(by[n]["flags"])} for n in by}}, indent=1))
