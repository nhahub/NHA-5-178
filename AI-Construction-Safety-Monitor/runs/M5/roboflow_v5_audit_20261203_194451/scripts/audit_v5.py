"""Roboflow PPE v5 dataset audit, with cross-version comparison against v9 (read-only on all project data; no model inference).

python -B -I audit_v5.py <project_dir> <audit_dir>
Reads  <audit_dir>/extracted (isolated v5 extraction),
       runs/M5/roboflow_v9_audit_20261203_191208/extracted (v9, read-only) and dataset/processed/PPE (read-only).
Writes only new files in <audit_dir>: audit_results.json, contact_sheets/*.jpg, *.csv.
Checks and thresholds in sections 1-5 are copied from the v9 audit (scripts/audit_v9.py) so numbers are comparable;
class-ID-based (not name-based) because v5 spells 'no vest' where v9 spells 'no-vest'.
"""
import ast, hashlib, json, random, re, sys, time
from collections import Counter, defaultdict
from pathlib import Path

import cv2
import numpy as np

PROJECT, AUD = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
EX = AUD / "extracted"
V9 = PROJECT / "runs/M5/roboflow_v9_audit_20261203_191208/extracted"
OLD = PROJECT / "dataset/processed/PPE"
SEED = 20261203
SPLITS = ["train", "valid", "test"]
OUTJ = AUD / "audit_results.json"
SHEETS = AUD / "contact_sheets"
for p in (OUTJ, SHEETS):
    assert not p.exists(), f"refusing to overwrite {p}"
HEAD, TORSO, PERSON = (0, 1), (2, 4), 3          # identical ID layout in v5 and v9 (checked below)


def read_yaml(path):  # PyYAML is not installed; flat "key: value", one nested section, list literal
    cfg, sect = {}, None
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        k, _, v = line.strip().partition(":")
        v = v.strip()
        if not line.startswith((" ", "\t")):
            sect = k if not v else None
            cfg[k] = ast.literal_eval(v) if v.startswith("[") else (int(v) if v.isdigit() else (v if v else {}))
        elif sect:
            cfg[sect][k] = int(v) if v.isdigit() else v
    return cfg


cfg, cfg9 = read_yaml(EX / "data.yaml"), read_yaml(V9 / "data.yaml")
assert cfg["nc"] == len(cfg["names"]) == 5, cfg
NAMES = {i: n for i, n in enumerate(cfg["names"])}
NAMES9 = {i: n for i, n in enumerate(cfg9["names"])}
NC = cfg["nc"]
assert [n.replace("-", " ") for n in cfg9["names"]] == cfg["names"], (cfg["names"], cfg9["names"])  # same IDs, spelling differs
COLORS = [(40, 160, 40), (40, 40, 220), (0, 120, 255), (200, 80, 200), (200, 150, 0), (120, 120, 120)]
STEM = re.compile(r"^(.*?)_(jpg|jpeg|png)\.rf\.", re.I)
RFH = re.compile(r"\.rf\.([0-9a-f]+)$", re.I)
t0 = time.time()


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def hashes(img):
    g = img if img.ndim == 2 else cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    d = cv2.dct(cv2.resize(g, (32, 32), interpolation=cv2.INTER_AREA).astype(np.float32))[:8, :8].flatten()
    s = cv2.resize(g, (9, 8), interpolation=cv2.INTER_AREA)
    pk = lambda bits: np.packbits(bits).view(np.uint64)[0]
    return pk(d > np.median(d[1:])), pk((s[:, 1:] > s[:, :-1]).flatten())


def quality(img):
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    b, gg, r = cv2.split(img)
    gray_img = bool(np.abs(b.astype(np.int16) - gg).max() < 8 and np.abs(gg.astype(np.int16) - r).max() < 8)
    return {"lapvar": float(cv2.Laplacian(g, cv2.CV_64F).var()), "bright": float(g.mean()), "contrast": float(g.std()),
            "black_frac": float((img.max(axis=2) < 10).mean()), "gray": gray_img}


POP = np.array([bin(i).count("1") for i in range(256)], np.uint8)


def ham(a, b):
    """Hamming distance matrix between uint64 arrays a (n) and b (m)."""
    x = np.bitwise_xor(a[:, None], b[None, :]).view(np.uint8).reshape(len(a), len(b), 8)
    return POP[x].sum(axis=2, dtype=np.uint16)


def iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0])); iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    return inter / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter + 1e-12)


def inside_frac(small, big):
    ix = max(0.0, min(small[2], big[2]) - max(small[0], big[0])); iy = max(0.0, min(small[3], big[3]) - max(small[1], big[1]))
    return ix * iy / max((small[2] - small[0]) * (small[3] - small[1]), 1e-12)


def family(src):
    return re.sub(r"\d+", "#", src)[:24]


# ------------------------------------------------------------------ 1. pairing, decoding, label validation
def load(root, problems, with_quality=True):
    recs = []
    for sp in SPLITS:
        imgs = {p.stem: p for p in (root / sp / "images").iterdir() if p.is_file()}
        labs = {p.stem: p for p in (root / sp / "labels").iterdir() if p.is_file()}
        for s in sorted(set(labs) - set(imgs)):
            problems["orphan_label"].append(f"{sp}/{s}")
        for s in sorted(set(imgs) - set(labs)):
            problems["image_without_label_file"].append(f"{sp}/{s}")
        for stem, ip in sorted(imgs.items()):
            raw = ip.read_bytes()
            img = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
            if img is None:
                problems["undecodable_image"].append(f"{sp}/{ip.name}"); continue
            H, W = img.shape[:2]
            ph, dh = hashes(img)
            boxes, nfields = [], Counter()
            lp = labs.get(stem)
            text = lp.read_text(encoding="utf-8", errors="replace") if lp else ""
            for ln, line in enumerate(text.splitlines(), 1):
                f = line.split()
                if not f:
                    continue
                nfields[len(f)] += 1
                where = f"{sp}/{stem}.txt:{ln}"
                try:
                    c = int(f[0]); vals = list(map(float, f[1:]))
                except ValueError:
                    problems["unparseable_row"].append(where); continue
                if float(f[0]) != c or not 0 <= c < NC:
                    problems["invalid_class_id"].append(where); continue
                if len(vals) == 4:
                    x, y, w, h = vals
                elif len(vals) >= 6 and len(vals) % 2 == 0:
                    xs, ys = vals[0::2], vals[1::2]
                    x, y, w, h = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, max(xs) - min(xs), max(ys) - min(ys)
                    problems["polygon_row"].append(where)
                else:
                    problems["wrong_field_count"].append(where); continue
                if not all(np.isfinite(vals)):
                    problems["non_finite"].append(where); continue
                if any(v < -1e-6 or v > 1 + 1e-6 for v in (x, y, w, h)):
                    problems["coord_out_of_0_1"].append(where)
                if w <= 0 or h <= 0:
                    problems["zero_or_negative_size"].append(where); continue
                x1, y1, x2, y2 = (x - w / 2) * W, (y - h / 2) * H, (x + w / 2) * W, (y + h / 2) * H
                if x1 < -1 or y1 < -1 or x2 > W + 1 or y2 > H + 1:
                    problems["box_extends_outside_image_gt_1px"].append(where)
                if (x2 - x1) < 3 or (y2 - y1) < 3:
                    problems["tiny_box_lt_3px"].append(where)
                boxes.append([c, max(0, x1), max(0, y1), min(W, x2), min(H, y2)])
            for i in range(len(boxes)):
                for j in range(i + 1, len(boxes)):
                    a, b = boxes[i], boxes[j]
                    v = iou(a[1:], b[1:])
                    if a[0] == b[0] and v > 0.9:
                        problems["duplicate_box_same_class_iou_gt_0.9"].append(f"{sp}/{stem}")
                    if v > 0.6 and {a[0], b[0]} in ({0, 1}, {2, 4}):
                        problems["contradictory_overlap_iou_gt_0.6"].append(f"{sp}/{stem}: {sorted({a[0], b[0]})}")
            m = STEM.match(ip.name); rh = RFH.search(stem)
            r = {"split": sp, "name": ip.name, "stem": stem, "src": m.group(1) if m else stem, "rf": rh.group(1) if rh else None,
                 "sha": hashlib.sha256(raw).hexdigest(), "bytes": len(raw), "w": W, "h": H, "ph": ph, "dh": dh, "boxes": boxes,
                 "fields": dict(nfields), "empty": not boxes}
            if with_quality:
                r.update(quality(img))
            recs.append(r)
    return recs


problems, problems9 = defaultdict(list), defaultdict(list)
recs = load(EX, problems)
print(f"v5 decoded {len(recs)} images in {time.time() - t0:.0f}s", flush=True)
recs9 = load(V9, problems9)
print(f"v9 decoded {len(recs9)} images in {time.time() - t0:.0f}s", flush=True)


# ------------------------------------------------------------------ 2. statistics (same definitions as v9 audit)
def split_stats(R_all, names):
    out = {}
    for sp in SPLITS + ["ALL"]:
        R = [r for r in R_all if sp == "ALL" or r["split"] == sp]
        inst = Counter(names[b[0]] for r in R for b in r["boxes"])
        imgw = Counter(n for r in R for n in {names[b[0]] for b in r["boxes"]})
        sizes = Counter(f"{r['w']}x{r['h']}" for r in R)
        combo = Counter(("head" if any(b[0] in HEAD for b in r["boxes"]) else "") + ("+torso" if any(b[0] in TORSO for b in r["boxes"]) else "")
                        + ("+person" if any(b[0] == PERSON for b in r["boxes"]) else "") for r in R)
        out[sp] = {"images": len(R), "background_images_no_boxes": sum(r["empty"] for r in R), "instances": dict(inst),
                   "label_rows": sum(len(r["boxes"]) for r in R),
                   "images_containing_class": dict(imgw), "boxes_per_image_mean": round(sum(len(r["boxes"]) for r in R) / max(len(R), 1), 2),
                   "boxes_per_image_max": max((len(r["boxes"]) for r in R), default=0),
                   "top_image_sizes": dict(sizes.most_common(6)), "distinct_image_sizes": len(sizes),
                   "label_scope_combinations": dict(combo)}
    return out


def geometry(R_all, names):
    geom = {}
    for c, n in names.items():
        B = [(r, b) for r in R_all for b in r["boxes"] if b[0] == c]
        if not B:
            continue
        ar = np.array([(b[4] - b[2]) / max(b[3] - b[1], 1e-6) for _, b in B])
        area = np.array([(b[3] - b[1]) * (b[4] - b[2]) / (r["w"] * r["h"]) for r, b in B])
        px = np.array([max(b[3] - b[1], b[4] - b[2]) for _, b in B])
        geom[n] = {"n": len(B), "h_over_w_median": round(float(np.median(ar)), 2), "h_over_w_iqr": [round(float(np.percentile(ar, q)), 2) for q in (25, 75)],
                   "area_pct_median": round(float(np.median(area)) * 100, 3), "small_lt_1pct": int((area < 0.01).sum()),
                   "long_side_px_p5_median": [round(float(np.percentile(px, 5)), 1), round(float(np.median(px)), 1)]}
    return geom


def quality_summary(R):
    q = {}
    for k in ("lapvar", "bright", "contrast", "black_frac", "bytes"):
        a = np.array([r[k] for r in R], float)
        q[k] = {"p5": round(float(np.percentile(a, 5)), 3), "median": round(float(np.median(a)), 3), "p95": round(float(np.percentile(a, 95)), 3)}
    q["blurry_lapvar_lt_50"] = sum(r["lapvar"] < 50 for r in R)
    q["dark_mean_lt_50"] = sum(r["bright"] < 50 for r in R)
    q["overexposed_mean_gt_200"] = sum(r["bright"] > 200 for r in R)
    q["grayscale"] = sum(r["gray"] for r in R)
    q["black_area_gt_10pct"] = sum(r["black_frac"] > 0.10 for r in R)
    return q


stats, stats9 = split_stats(recs, NAMES), split_stats(recs9, NAMES9)
geom, geom9 = geometry(recs, NAMES), geometry(recs9, NAMES9)
qual, qual9 = quality_summary(recs), quality_summary(recs9)


# ------------------------------------------------------------------ 3. person-based completeness heuristics (automated suspicion only)
def person_heur(R_all, names):
    susp = {"person_without_head_label": [], "person_without_torso_label": [], "head_label_outside_any_person": [],
            "torso_label_outside_any_person": []}
    ratio, n_person = [], 0
    for r in R_all:
        persons = [b for b in r["boxes"] if b[0] == PERSON]
        heads = [b for b in r["boxes"] if b[0] in HEAD]
        torsos = [b for b in r["boxes"] if b[0] in TORSO]
        for p in persons:
            n_person += 1
            pw, ph_ = p[3] - p[1], p[4] - p[2]
            top = [p[0], p[1], p[2], p[3], p[2] + 0.4 * ph_]
            mid = [p[0], p[1], p[2] + 0.15 * ph_, p[3], p[2] + 0.8 * ph_]
            if not any(inside_frac(h[1:], top[1:]) >= 0.5 for h in heads):
                susp["person_without_head_label"].append((r["split"], r["name"], [round(v, 1) for v in p[1:]], round(pw * ph_ / (r["w"] * r["h"]) * 100, 3)))
            if not any(inside_frac(t[1:], mid[1:]) >= 0.5 for t in torsos):
                susp["person_without_torso_label"].append((r["split"], r["name"], [round(v, 1) for v in p[1:]], round(pw * ph_ / (r["w"] * r["h"]) * 100, 3)))
            for h in heads:
                if inside_frac(h[1:], p[1:]) >= 0.8:
                    ratio.append((h[3] - h[1]) / max(pw, 1e-6))
        if persons:
            for h in heads:
                if not any(inside_frac(h[1:], p[1:]) >= 0.5 for p in persons):
                    susp["head_label_outside_any_person"].append((r["split"], r["name"], names[h[0]], [round(v, 1) for v in h[1:]]))
            for t in torsos:
                if not any(inside_frac(t[1:], p[1:]) >= 0.5 for p in persons):
                    susp["torso_label_outside_any_person"].append((r["split"], r["name"], names[t[0]], [round(v, 1) for v in t[1:]]))
    summary = {"person_boxes": n_person, "images_with_person": sum(any(b[0] == PERSON for b in r["boxes"]) for r in R_all),
               "images_with_ppe_labels_but_no_person": sum(any(b[0] != PERSON for b in r["boxes"]) and not any(b[0] == PERSON for b in r["boxes"]) for r in R_all),
               **{k: len(v) for k, v in susp.items()},
               **{k + "_person_ge_1pct": sum(1 for x in v if x[3] >= 1.0) for k, v in susp.items() if k.startswith("person_")},
               "head_box_width_over_person_width_median": round(float(np.median(ratio)), 3) if ratio else None}
    return susp, summary


susp, pers = person_heur(recs, NAMES)
susp9, pers9 = person_heur(recs9, NAMES9)

# ------------------------------------------------------------------ 4. duplicates and leakage inside a version (same thresholds as v9 audit)
CH = 400


def near_scan(A, B, same):
    PA = np.array([r["ph"] for r in A], np.uint64); DA = np.array([r["dh"] for r in A], np.uint64)
    PB = np.array([r["ph"] for r in B], np.uint64); DB = np.array([r["dh"] for r in B], np.uint64)
    pairs = []
    for i0 in range(0, len(A), CH):
        P = ham(PA[i0:i0 + CH], PB); D = ham(DA[i0:i0 + CH], DB)
        ii, jj = np.where((P <= 8) & (D <= 12))
        for a, b in zip(ii + i0, jj):
            if not same or a < b:
                pairs.append((int(a), int(b), int(P[a - i0, b]), int(D[a - i0, b])))
    return pairs


def internal_dups(R):
    by_sha = defaultdict(list)
    for r in R:
        by_sha[r["sha"]].append(f"{r['split']}/{r['name']}")
    exact_groups = [v for v in by_sha.values() if len(v) > 1]
    exact_cross = [v for v in exact_groups if len({x.split("/")[0] for x in v}) > 1]
    src_split = defaultdict(set)
    for r in R:
        src_split[r["src"]].add(r["split"])
    src_cross = {s: sorted(v) for s, v in src_split.items() if len(v) > 1}
    src_multi = Counter(r["src"] for r in R)
    near = near_scan(R, R, True)
    parent = list(range(len(R)))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]; x = parent[x]
        return x
    for a, b, _, _ in near:
        parent[find(a)] = find(b)
    groups = defaultdict(list)
    for i in range(len(R)):
        groups[find(i)].append(i)
    groups = [g for g in groups.values() if len(g) > 1]
    cross = [g for g in groups if len({R[i]["split"] for i in g}) > 1]
    leak = Counter()
    for g in cross:
        sps = {R[i]["split"] for i in g}
        for sp in ("valid", "test"):
            if sp in sps and "train" in sps:
                leak[f"{sp}_images_with_near_dup_in_train"] += sum(R[i]["split"] == sp for i in g)
        if {"valid", "test"} <= sps:
            leak["test_images_with_near_dup_in_valid"] += sum(R[i]["split"] == "test" for i in g)
    video = [r for r in R if "-mp4-frame" in r["src"].lower() or "_mp4-" in r["src"].lower()]
    vclip = defaultdict(set)
    for r in video:
        vclip[re.split(r"-mp4-frame|_mp4-", r["src"], flags=re.I)[0]].add(r["split"])
    return {"exact_sha_groups": len(exact_groups), "exact_sha_cross_split_groups": len(exact_cross), "exact_examples": exact_groups[:20],
            "roboflow_source_stems_in_multiple_splits": len(src_cross), "source_stem_examples": dict(list(src_cross.items())[:20]),
            "source_stems_with_multiple_images": sum(1 for v in src_multi.values() if v > 1),
            "near_dup_pairs_phash8_dhash12": len(near), "near_dup_pairs_strict_phash4_dhash6": sum(1 for _, _, p, d in near if p <= 4 and d <= 6),
            "near_dup_groups": len(groups), "near_dup_groups_cross_split": len(cross), "leakage_counts": dict(leak),
            "images_in_near_dup_groups": sum(len(g) for g in groups),
            "redundant_images_beyond_first_in_group": sum(len(g) - 1 for g in groups),
            "video_frame_images": len(video), "video_frames_by_split": dict(Counter(r["split"] for r in video)),
            "video_clips": len(vclip), "video_clips_spanning_splits": sum(len(v) > 1 for v in vclip.values()),
            "cross_split_group_examples": [[f"{R[i]['split']}/{R[i]['name']}" for i in g] for g in cross[:30]]}, cross


dups, cross_groups = internal_dups(recs)
print(f"v5 internal dup scan done {time.time() - t0:.0f}s", flush=True)
dups9, _ = internal_dups(recs9)
print(f"v9 internal dup scan done {time.time() - t0:.0f}s", flush=True)

# ------------------------------------------------------------------ 5. overlap with our current project dataset
old = []
for sp in SPLITS:
    for p in sorted((OLD / sp / "images").iterdir()):
        img = cv2.imdecode(np.fromfile(str(p), np.uint8), cv2.IMREAD_COLOR)
        a, b = hashes(img)
        old.append({"split": sp, "name": p.name, "sha": sha(p), "ph": a, "dh": b, "w": img.shape[1], "h": img.shape[0]})
old_sha = {o["sha"]: (o["split"], o["name"]) for o in old}


def overlap_old(R, tag):
    cross_exact = [(f"{r['split']}/{r['name']}", old_sha[r["sha"]]) for r in R if r["sha"] in old_sha]
    pairs = near_scan(R, old, False)
    on = [(R[a]["split"], R[a]["name"], old[b]["split"], old[b]["name"], p, d) for a, b, p, d in pairs]
    old_stems = {(STEM.match(o["name"]).group(1) if STEM.match(o["name"]) else Path(o["name"]).stem): o["split"] for o in old}
    stem_ov = Counter((r["split"], old_stems[r["src"]]) for r in R if r["src"] in old_stems)
    # aspect ratio of the native originals behind near-duplicate pairs (our dataset keeps native aspect)
    ar = [old[b]["w"] / old[b]["h"] for a, b, p, d in pairs if p <= 4 and d <= 6]
    return {"exact_sha_matches": len(cross_exact), "exact_examples": cross_exact[:20], "near_dup_pairs": len(on),
            "near_dup_by_split_pair": dict(Counter(f"{tag}_{a}->old_{c}" for a, _, c, *_ in on)),
            f"{tag}_images_with_near_dup_in_old": len({(a, b) for a, b, *_ in on}),
            "old_test_images_matched": len({d for _, _, c, d, *_ in on if c == "test"}),
            "old_valid_images_matched": len({d for _, _, c, d, *_ in on if c == "valid"}),
            "near_dup_examples": on[:30],
            "roboflow_stem_matches_by_split_pair": {f"{tag}_{a}->old_{b}": n for (a, b), n in stem_ov.items()},
            "native_aspect_of_matched_originals_strict": {"n": len(ar), "square_0.95_1.05": sum(0.95 <= x <= 1.05 for x in ar),
                                                          "w_over_h_median": round(float(np.median(ar)), 3) if ar else None,
                                                          "w_over_h_p5_p95": [round(float(np.percentile(ar, q)), 3) for q in (5, 95)] if ar else None}}, on


ov_old, old_near = overlap_old(recs, "v5")
ov_old9, _ = overlap_old(recs9, "v9")
print(f"old-dataset comparison done {time.time() - t0:.0f}s", flush=True)

# ------------------------------------------------------------------ 6. cross-version comparison v5 <-> v9
sha9 = defaultdict(list)
for j, r in enumerate(recs9):
    sha9[r["sha"]].append(j)
rf9 = defaultdict(list)
for j, r in enumerate(recs9):
    rf9[r["rf"]].append(j)
name9 = {r["name"]: j for j, r in enumerate(recs9)}
src9 = defaultdict(list)
for j, r in enumerate(recs9):
    src9[r["src"]].append(j)
vv = near_scan(recs, recs9, False)
best = {}
for a, b, p, d in vv:
    if a not in best or (p + d) < best[a][1] + best[a][2]:
        best[a] = (b, p, d)
match = {}               # v5 index -> (v9 index, how)
for i, r in enumerate(recs):
    if r["sha"] in sha9:
        match[i] = (sha9[r["sha"]][0], "exact_sha")
    elif r["name"] in name9:
        match[i] = (name9[r["name"]], "same_filename")
    elif i in best and best[i][1] <= 4 and best[i][2] <= 6:
        match[i] = (best[i][0], "near_strict")
    elif i in best:
        match[i] = (best[i][0], "near_loose")
matched9 = Counter(j for j, _ in match.values())
v9_unmatched = [j for j in range(len(recs9)) if j not in matched9]


def label_diff(r5, r9):
    """Compare two label sets on images of the same size in normalised coordinates; greedy IoU>=0.5 match, class-agnostic first."""
    A = [b for b in r5["boxes"]]; B = [b for b in r9["boxes"]]
    sx, sy = r9["w"] / r5["w"], r9["h"] / r5["h"]
    A = [[c, x1 * sx, y1 * sy, x2 * sx, y2 * sy] for c, x1, y1, x2, y2 in A]
    used, same, cls_change, ious = set(), 0, Counter(), []
    for a in sorted(A, key=lambda z: -(z[3] - z[1]) * (z[4] - z[2])):
        cand = [(iou(a[1:], b[1:]), j) for j, b in enumerate(B) if j not in used]
        cand = [c for c in cand if c[0] >= 0.5]
        if not cand:
            continue
        v, j = max(cand)
        used.add(j); ious.append(v)
        if B[j][0] == a[0]:
            same += 1
        else:
            cls_change[f"{NAMES[a[0]]}->{NAMES9[B[j][0]]}"] += 1
    matched_a = same + sum(cls_change.values())
    return {"n5": len(A), "n9": len(B), "matched": matched_a, "same_class": same, "class_changed": dict(cls_change),
            "only_in_v5": len(A) - matched_a, "only_in_v9": len(B) - matched_a, "iou_mean": float(np.mean(ious)) if ious else None}


cmp_rows, agg = [], Counter()
cls_changes = Counter()
for i, (j, how) in match.items():
    if how == "near_loose":
        continue
    d = label_diff(recs[i], recs9[j])
    identical = d["only_in_v5"] == 0 and d["only_in_v9"] == 0 and not d["class_changed"]
    agg["pairs_compared"] += 1; agg["identical_label_sets"] += identical
    agg["boxes_v5"] += d["n5"]; agg["boxes_v9"] += d["n9"]; agg["boxes_matched_same_class"] += d["same_class"]
    agg["boxes_class_changed"] += sum(d["class_changed"].values())
    agg["boxes_only_in_v5_removed_in_v9"] += d["only_in_v5"]; agg["boxes_only_in_v9_added_in_v9"] += d["only_in_v9"]
    agg["pairs_v9_more_boxes"] += d["n9"] > d["n5"]; agg["pairs_v9_fewer_boxes"] += d["n9"] < d["n5"]
    cls_changes.update(d["class_changed"])
    cmp_rows.append((i, j, how, d, identical))
# per-class boxes removed/added on matched pairs
cls_delta = Counter()
for i, j, how, d, ident in cmp_rows:
    for c in range(NC):
        cls_delta[f"{NAMES[c]}_v5"] += sum(b[0] == c for b in recs[i]["boxes"])
        cls_delta[f"{NAMES[c]}_v9"] += sum(b[0] == c for b in recs9[j]["boxes"])
v5_only = [i for i in range(len(recs)) if i not in match]
v5_only_strict = [i for i in range(len(recs)) if i not in match or match[i][1] == "near_loose"]
split_move = Counter(f"v5_{recs[i]['split']}->v9_{recs9[j]['split']}" for i, (j, how) in match.items() if how != "near_loose")
fam5 = Counter(family(r["src"]) for r in recs)
fam9 = Counter(family(r["src"]) for r in recs9)
fam_v5only = Counter(family(recs[i]["src"]) for i in v5_only_strict)
v5only_stats = split_stats([recs[i] for i in v5_only_strict], NAMES)["ALL"]
cross = {"matches_by_method": dict(Counter(h for _, h in match.values())),
         "v5_images_matched_to_v9_exact_or_name_or_strict": sum(h != "near_loose" for _, h in match.values()),
         "v5_images_only_loose_or_no_match": len(v5_only_strict), "v5_images_no_match_at_all": len(v5_only),
         "v9_images_with_no_v5_counterpart": len(v9_unmatched),
         "v9_unmatched_examples": [f"{recs9[j]['split']}/{recs9[j]['name']}" for j in v9_unmatched[:20]],
         "v9_images_matched_by_several_v5": sum(1 for c in matched9.values() if c > 1),
         "same_roboflow_source_stem_v5_v9": sum(1 for r in recs if r["src"] in src9),
         "split_assignment_of_matched_pairs": dict(split_move),
         "label_comparison_on_matched_pairs": dict(agg), "class_changes_v5_to_v9": dict(cls_changes),
         "per_class_boxes_on_matched_pairs": dict(cls_delta),
         "v5_only_images_stats": v5only_stats,
         "v5_only_top_families": dict(fam_v5only.most_common(25)),
         "top_families_v5": dict(fam5.most_common(30)), "top_families_v9": dict(fam9.most_common(30))}
print(f"cross-version comparison done {time.time() - t0:.0f}s", flush=True)

# ------------------------------------------------------------------ 7. contact sheets
SHEETS.mkdir()
rng = random.Random(SEED)


def draw(img, boxes, names, s=1.0, thick=2):
    for c, x1, y1, x2, y2 in boxes:
        cv2.rectangle(img, (int(x1 * s), int(y1 * s)), (int(x2 * s), int(y2 * s)), COLORS[c], thick)
        cv2.putText(img, names[c], (int(x1 * s), max(10, int(y1 * s) - 3)), cv2.FONT_HERSHEY_SIMPLEX, 0.4, COLORS[c], 1, cv2.LINE_AA)
    return img


def tile(r, size=300, focus=None, root=EX, names=NAMES, tag=""):
    img = cv2.imread(str(root / r["split"] / "images" / r["name"]))
    if focus is not None:
        c, x1, y1, x2, y2 = focus
        bw, bh = x2 - x1, y2 - y1
        X1, Y1 = int(max(0, x1 - bw)), int(max(0, y1 - bh))
        X2, Y2 = int(min(r["w"], x2 + bw)), int(min(r["h"], y2 + bh))
        img = img[Y1:Y2, X1:X2].copy()
        draw(img, [[b[0], b[1] - X1, b[2] - Y1, b[3] - X1, b[4] - Y1] for b in r["boxes"]], names, 1.0, 1)
        cv2.rectangle(img, (int(x1 - X1), int(y1 - Y1)), (int(x2 - X1), int(y2 - Y1)), (0, 255, 255), 2)
    else:
        draw(img, r["boxes"], names, 1.0, max(1, int(max(r["w"], r["h"]) / 500)))
    s = size / max(img.shape[:2])
    img = cv2.resize(img, (max(1, int(img.shape[1] * s)), max(1, int(img.shape[0] * s))), interpolation=cv2.INTER_AREA)
    can = np.full((size + 16, size, 3), 30, np.uint8); can[:img.shape[0], :img.shape[1]] = img
    cv2.putText(can, f"{tag}{r['split']}/{r['name'][:36]}", (2, size + 12), cv2.FONT_HERSHEY_SIMPLEX, 0.33, (255, 255, 255), 1)
    return can


def sheet(tiles, cols, path, title):
    while len(tiles) % cols:
        tiles.append(np.zeros_like(tiles[0]))
    grid = np.vstack([np.hstack(tiles[i:i + cols]) for i in range(0, len(tiles), cols)])
    head = np.full((28, grid.shape[1], 3), 245, np.uint8)
    cv2.putText(head, title, (6, 19), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (20, 20, 20), 1, cv2.LINE_AA)
    x = grid.shape[1] - 560
    for c, n in NAMES.items():
        cv2.rectangle(head, (x, 7), (x + 18, 21), COLORS[c], 2); cv2.putText(head, n, (x + 22, 19), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (20, 20, 20), 1); x += 110
    out = SHEETS / path
    assert not out.exists()
    cv2.imwrite(str(out), np.vstack([head, grid]), [cv2.IMWRITE_JPEG_QUALITY, 88])
    return out.name


made = []
for sp in SPLITS:
    pick = rng.sample([r for r in recs if r["split"] == sp], 16)
    made.append(sheet([tile(r) for r in pick], 4, f"random_{sp}.jpg", f"v5 random {sp} images (seed {SEED}), all annotations"))
for c, n in NAMES.items():
    items = [(r, b) for r in recs for b in r["boxes"] if b[0] == c]
    pick = rng.sample(items, min(20, len(items)))
    made.append(sheet([tile(r, 220, b) for r, b in pick], 5, f"class_{c}_{n.replace(' ', '_')}.jpg", f"v5 class {c} '{n}': 20 random instances (yellow = sampled box)"))
by_name = {(r["split"], r["name"]): r for r in recs}
for key in ("person_without_head_label", "person_without_torso_label"):
    L = [x for x in susp[key] if x[3] >= 1.0]
    pick = rng.sample(L, min(20, len(L)))
    if pick:
        made.append(sheet([tile(by_name[(s, n)], 220, [PERSON, *b]) for s, n, b, _ in pick], 5, f"suspect_{key}.jpg",
                          f"AUTOMATED SUSPICION ONLY - v5 {key} (person >=1% of image), 20 random"))
if cross_groups:
    tl = []
    for g in rng.sample(cross_groups, min(8, len(cross_groups))):
        for i in sorted(g, key=lambda k: recs[k]["split"])[:2]:
            tl.append(tile(recs[i], 240))
    made.append(sheet(tl, 4, "near_duplicates_cross_split.jpg", "v5 cross-split near-duplicate pairs (pHash<=8 & dHash<=12), 8 random groups"))
if old_near:
    tl = []
    for s, n, os_, on, p, d in rng.sample(old_near, min(8, len(old_near))):
        tl.append(tile(by_name[(s, n)], 240))
        o = cv2.imdecode(np.fromfile(str(OLD / os_ / "images" / on), np.uint8), cv2.IMREAD_COLOR); sc = 240 / max(o.shape[:2]); o = cv2.resize(o, None, fx=sc, fy=sc)
        can = np.full((256, 240, 3), 30, np.uint8); can[:o.shape[0], :o.shape[1]] = o
        cv2.putText(can, f"OLD {os_}/{on[:30]}", (2, 252), cv2.FONT_HERSHEY_SIMPLEX, 0.33, (0, 255, 255), 1); tl.append(can)
    made.append(sheet(tl, 4, "overlap_with_old_dataset.jpg", "v5 image (left) vs near-duplicate in OUR CURRENT dataset (right), 8 random pairs"))
# cross-version: v5-only images, pairs whose labels differ, v9-only images
L = [recs[i] for i in v5_only_strict]
if L:
    made.append(sheet([tile(r) for r in rng.sample(L, min(20, len(L)))], 4, "v5_only_images.jpg",
                      "v5 images with NO exact/name/strict counterpart in v9 (removed or changed in v9), 20 random"))
diff = [(i, j) for i, j, how, d, ident in cmp_rows if not ident]
if diff:
    tl = []
    for i, j in rng.sample(diff, min(8, len(diff))):
        tl.append(tile(recs[i], 240, tag="V5 "))
        tl.append(tile(recs9[j], 240, root=V9, names=NAMES9, tag="V9 "))
    made.append(sheet(tl, 4, "v5_vs_v9_label_differences.jpg", "Same image, labels differ: V5 (left) vs V9 (right), 8 random pairs"))
if v9_unmatched:
    made.append(sheet([tile(recs9[j], 240, root=V9, names=NAMES9, tag="V9 ") for j in rng.sample(v9_unmatched, min(12, len(v9_unmatched)))], 4,
                      "v9_only_images.jpg", "v9 images with no v5 counterpart, 12 random"))
dark = sorted(recs, key=lambda r: -r["black_frac"])[:20]
made.append(sheet([tile(r, 220) for r in dark], 5, "highest_black_area.jpg", "v5 images with the largest near-black area (collage / cut-out heuristic), top 20"))
blur = sorted(recs, key=lambda r: r["lapvar"])[:20]
made.append(sheet([tile(r, 220) for r in blur], 5, "lowest_sharpness.jpg", "v5 images with the lowest Laplacian variance (blur heuristic), bottom 20"))

# ------------------------------------------------------------------ 8. save
res = {"archive": "dataset/roboflow_ppe_v5/PPE.v5i.yolov8.zip", "data_yaml": cfg, "names": NAMES, "names_v9": NAMES9, "seconds": round(time.time() - t0, 1),
       "problems_counts": {k: len(v) for k, v in problems.items()}, "problems_examples": {k: v[:25] for k, v in problems.items()},
       "problems_counts_v9_recomputed": {k: len(v) for k, v in problems9.items()},
       "label_row_field_counts": dict(Counter(k for r in recs for k in r["fields"] for _ in range(r["fields"][k]))),
       "split_stats": stats, "split_stats_v9_recomputed": stats9, "box_geometry": geom, "box_geometry_v9_recomputed": geom9,
       "image_quality": qual, "image_quality_v9": qual9,
       "person_heuristics": pers, "person_heuristics_v9_recomputed": pers9,
       "duplicates": dups, "duplicates_v9_recomputed": dups9,
       "overlap_with_current_project_dataset": ov_old, "overlap_with_current_project_dataset_v9_recomputed": ov_old9,
       "cross_version_v5_v9": cross, "contact_sheets": made}
OUTJ.write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
for k in ("person_without_head_label", "person_without_torso_label"):
    p = AUD / f"suspect_{k}.csv"
    assert not p.exists()
    p.write_text("split,image,person_box_xyxy_px,person_area_pct\n" + "".join(f"{s},{n},\"{b}\",{a}\n" for s, n, b, a in susp[k]), encoding="utf-8")
p = AUD / "v5_to_v9_image_matches.csv"
assert not p.exists()
rows = ["v5_split,v5_image,match_method,v9_split,v9_image,v5_boxes,v9_boxes,same_class,class_changed,only_in_v5,only_in_v9,identical"]
cmp_by_i = {i: (d, ident) for i, j, how, d, ident in cmp_rows}
for i, r in enumerate(recs):
    if i in match:
        j, how = match[i]
        d, ident = cmp_by_i.get(i, (None, None))
        rows.append(",".join(map(str, [r["split"], r["name"], how, recs9[j]["split"], recs9[j]["name"],
                                        *(([d["n5"], d["n9"], d["same_class"], sum(d["class_changed"].values()), d["only_in_v5"], d["only_in_v9"], ident]) if d else [""] * 7)])))
    else:
        rows.append(",".join([r["split"], r["name"], "none", "", ""] + [""] * 7))
p.write_text("\n".join(rows) + "\n", encoding="utf-8")
print(json.dumps({k: res[k] for k in ("problems_counts", "problems_counts_v9_recomputed", "label_row_field_counts", "image_quality", "image_quality_v9",
                                     "person_heuristics", "person_heuristics_v9_recomputed")}, indent=1, default=str))
print(json.dumps({"dups": {k: v for k, v in dups.items() if "examples" not in k}, "dups9": {k: v for k, v in dups9.items() if "examples" not in k}}, indent=1, default=str))
print(json.dumps({k: v for k, v in ov_old.items() if "examples" not in k}, indent=1, default=str))
print(json.dumps({k: v for k, v in ov_old9.items() if "examples" not in k}, indent=1, default=str))
print(json.dumps(cross, indent=1, default=str))
print(json.dumps({"v5": stats["ALL"], "v9": stats9["ALL"]}, indent=1))
print(json.dumps({sp: {k: stats[sp][k] for k in ("images", "label_rows", "instances", "boxes_per_image_mean", "boxes_per_image_max", "label_scope_combinations")} for sp in SPLITS}, indent=1))
print(json.dumps({"geom": geom, "geom9": geom9}, indent=1))
print("sheets", made)
print("done", round(time.time() - t0, 1), "s")
