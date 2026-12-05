"""Roboflow PPE v9 dataset audit (read-only on all project data; no model inference).

python -B -I audit_v9.py <project_dir> <audit_dir>
Reads  <audit_dir>/extracted (the isolated extraction) and, for cross-dataset overlap only, dataset/processed/PPE.
Writes only new files in <audit_dir>: audit_results.json, contact_sheets/*.jpg, suspicion lists.
"""
import hashlib, json, random, re, sys, time
from collections import Counter, defaultdict
from pathlib import Path

import cv2
import numpy as np

PROJECT, AUD = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
EX = AUD / "extracted"
OLD = PROJECT / "dataset/processed/PPE"
SEED = 20261203
SPLITS = ["train", "valid", "test"]
OUTJ = AUD / "audit_results.json"
SHEETS = AUD / "contact_sheets"
for p in (OUTJ, SHEETS):
    assert not p.exists(), f"refusing to overwrite {p}"

import ast  # noqa: E402  (PyYAML is not installed; data.yaml here is flat "key: value" plus a list literal)
cfg, _sect = {}, None
for _line in (EX / "data.yaml").read_text(encoding="utf-8").splitlines():
    if not _line.strip():
        continue
    _k, _, _v = _line.strip().partition(":")
    _v = _v.strip()
    if not _line.startswith((" ", "\t")):
        _sect = _k if not _v else None
        cfg[_k] = ast.literal_eval(_v) if _v.startswith("[") else (int(_v) if _v.isdigit() else (_v if _v else {}))
    elif _sect:
        cfg[_sect][_k] = int(_v) if _v.isdigit() else _v
assert cfg["nc"] == len(cfg["names"]), cfg
NAMES = {i: n for i, n in enumerate(cfg["names"])}
NC = cfg["nc"]
COLORS = [(40, 160, 40), (40, 40, 220), (0, 120, 255), (200, 80, 200), (200, 150, 0), (120, 120, 120)]
STEM = re.compile(r"^(.*?)_(jpg|jpeg|png)\.rf\.", re.I)
t0 = time.time()


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def hashes(img):
    g = img if img.ndim == 2 else cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    d = cv2.dct(cv2.resize(g, (32, 32), interpolation=cv2.INTER_AREA).astype(np.float32))[:8, :8].flatten()
    s = cv2.resize(g, (9, 8), interpolation=cv2.INTER_AREA)
    pk = lambda bits: np.packbits(bits).view(np.uint64)[0]
    return pk(d > np.median(d[1:])), pk((s[:, 1:] > s[:, :-1]).flatten())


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


# ------------------------------------------------------------------ 1. pairing, decoding, label validation
recs, problems = [], defaultdict(list)
for sp in SPLITS:
    imgs = {p.stem: p for p in (EX / sp / "images").iterdir() if p.is_file()}
    labs = {p.stem: p for p in (EX / sp / "labels").iterdir() if p.is_file()}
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
            elif len(vals) >= 6 and len(vals) % 2 == 0:          # polygon row -> its bounding box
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
                pair = {NAMES[a[0]], NAMES[b[0]]}
                if v > 0.6 and pair in ({"helmet", "no helmet"}, {"vest", "no-vest"}):
                    problems["contradictory_overlap_iou_gt_0.6"].append(f"{sp}/{stem}: {sorted(pair)}")
        recs.append({"split": sp, "name": ip.name, "stem": stem, "src": STEM.match(ip.name).group(1) if STEM.match(ip.name) else stem,
                     "sha": hashlib.sha256(raw).hexdigest(), "w": W, "h": H, "ph": ph, "dh": dh, "boxes": boxes,
                     "fields": dict(nfields), "empty": not boxes})
print(f"decoded {len(recs)} images in {time.time() - t0:.0f}s", flush=True)

# ------------------------------------------------------------------ 2. statistics
stats = {}
for sp in SPLITS + ["ALL"]:
    R = [r for r in recs if sp == "ALL" or r["split"] == sp]
    inst = Counter(NAMES[b[0]] for r in R for b in r["boxes"])
    imgw = Counter(n for r in R for n in {NAMES[b[0]] for b in r["boxes"]})
    sizes = Counter(f"{r['w']}x{r['h']}" for r in R)
    combo = Counter(("head" if any(b[0] in (0, 1) for b in r["boxes"]) else "") + ("+torso" if any(b[0] in (2, 4) for b in r["boxes"]) else "")
                    + ("+person" if any(b[0] == 3 for b in r["boxes"]) else "") for r in R)
    stats[sp] = {"images": len(R), "background_images_no_boxes": sum(r["empty"] for r in R), "instances": dict(inst),
                 "images_containing_class": dict(imgw), "boxes_per_image_mean": round(sum(len(r["boxes"]) for r in R) / max(len(R), 1), 2),
                 "boxes_per_image_max": max((len(r["boxes"]) for r in R), default=0),
                 "top_image_sizes": dict(sizes.most_common(6)), "distinct_image_sizes": len(sizes),
                 "label_scope_combinations": dict(combo)}
geom = {}
for c, n in NAMES.items():
    B = [(r, b) for r in recs for b in r["boxes"] if b[0] == c]
    if not B:
        continue
    ar = np.array([(b[4] - b[2]) / max(b[3] - b[1], 1e-6) for _, b in B])
    area = np.array([(b[3] - b[1]) * (b[4] - b[2]) / (r["w"] * r["h"]) for r, b in B])
    px = np.array([max(b[3] - b[1], b[4] - b[2]) for _, b in B])
    geom[n] = {"n": len(B), "h_over_w_median": round(float(np.median(ar)), 2), "h_over_w_iqr": [round(float(np.percentile(ar, q)), 2) for q in (25, 75)],
               "area_pct_median": round(float(np.median(area)) * 100, 3), "small_lt_1pct": int((area < 0.01).sum()),
               "long_side_px_p5_median": [round(float(np.percentile(px, 5)), 1), round(float(np.median(px)), 1)]}

# ------------------------------------------------------------------ 3. person-based completeness heuristics (automated suspicion only)
susp = {"person_without_head_label": [], "person_without_torso_label": [], "head_label_outside_any_person": [],
        "torso_label_outside_any_person": []}
helmet_head_ratio = []
n_person = 0
for r in recs:
    persons = [b for b in r["boxes"] if b[0] == 3]
    heads = [b for b in r["boxes"] if b[0] in (0, 1)]
    torsos = [b for b in r["boxes"] if b[0] in (2, 4)]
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
                helmet_head_ratio.append((h[3] - h[1]) / max(pw, 1e-6))
    if persons:
        for h in heads:
            if not any(inside_frac(h[1:], p[1:]) >= 0.5 for p in persons):
                susp["head_label_outside_any_person"].append((r["split"], r["name"], NAMES[h[0]], [round(v, 1) for v in h[1:]]))
        for t in torsos:
            if not any(inside_frac(t[1:], p[1:]) >= 0.5 for p in persons):
                susp["torso_label_outside_any_person"].append((r["split"], r["name"], NAMES[t[0]], [round(v, 1) for v in t[1:]]))
images_with_person = sum(any(b[0] == 3 for b in r["boxes"]) for r in recs)
images_with_ppe_no_person = sum(any(b[0] != 3 for b in r["boxes"]) and not any(b[0] == 3 for b in r["boxes"]) for r in recs)

# ------------------------------------------------------------------ 4. duplicates and leakage
by_sha = defaultdict(list)
for r in recs:
    by_sha[r["sha"]].append(f"{r['split']}/{r['name']}")
exact_groups = [v for v in by_sha.values() if len(v) > 1]
exact_cross = [v for v in exact_groups if len({x.split("/")[0] for x in v}) > 1]
src_split = defaultdict(set)
for r in recs:
    src_split[r["src"]].add(r["split"])
src_cross = {s: sorted(v) for s, v in src_split.items() if len(v) > 1}
src_multi = Counter(r["src"] for r in recs)
PH = np.array([r["ph"] for r in recs], np.uint64); DH = np.array([r["dh"] for r in recs], np.uint64)
split_arr = np.array([r["split"] for r in recs])
near_pairs = []
CH = 400
for i0 in range(0, len(recs), CH):
    P = ham(PH[i0:i0 + CH], PH); D = ham(DH[i0:i0 + CH], DH)
    ii, jj = np.where((P <= 8) & (D <= 12))
    for a, b in zip(ii + i0, jj):
        if a < b:
            near_pairs.append((int(a), int(b), int(P[a - i0, b]), int(D[a - i0, b])))
print(f"near-duplicate scan done {time.time() - t0:.0f}s, pairs {len(near_pairs)}", flush=True)
parent = list(range(len(recs)))
def find(x):
    while parent[x] != x:
        parent[x] = parent[parent[x]]; x = parent[x]
    return x
for a, b, _, _ in near_pairs:
    parent[find(a)] = find(b)
groups = defaultdict(list)
for i in range(len(recs)):
    groups[find(i)].append(i)
groups = [g for g in groups.values() if len(g) > 1]
cross_groups = [g for g in groups if len({recs[i]["split"] for i in g}) > 1]
leak = Counter()
for g in cross_groups:
    sps = {recs[i]["split"] for i in g}
    for sp in ("valid", "test"):
        if sp in sps and "train" in sps:
            leak[f"{sp}_images_with_near_dup_in_train"] += sum(recs[i]["split"] == sp for i in g)
    if {"valid", "test"} <= sps:
        leak["test_images_with_near_dup_in_valid"] += sum(recs[i]["split"] == "test" for i in g)
strict = [(a, b) for a, b, p, d in near_pairs if p <= 4 and d <= 6]
# overlap with the existing (old) project dataset
old = []
for sp in ("train", "valid", "test"):
    for p in sorted((OLD / sp / "images").iterdir()):
        img = cv2.imdecode(np.fromfile(str(p), np.uint8), cv2.IMREAD_COLOR)
        a, b = hashes(img)
        old.append((sp, p.name, sha(p), a, b))
OPH = np.array([o[3] for o in old], np.uint64); ODH = np.array([o[4] for o in old], np.uint64)
old_sha = {o[2]: (o[0], o[1]) for o in old}
cross_exact = [(f"{r['split']}/{r['name']}", old_sha[r["sha"]]) for r in recs if r["sha"] in old_sha]
old_near = []
for i0 in range(0, len(recs), CH):
    P = ham(PH[i0:i0 + CH], OPH); D = ham(DH[i0:i0 + CH], ODH)
    ii, jj = np.where((P <= 8) & (D <= 12))
    for a, b in zip(ii + i0, jj):
        old_near.append((recs[a]["split"], recs[a]["name"], old[b][0], old[b][1], int(P[a - i0, b]), int(D[a - i0, b])))
old_stems = {STEM.match(o[1]).group(1) if STEM.match(o[1]) else Path(o[1]).stem: o[0] for o in old}
stem_overlap_old = Counter((r["split"], old_stems[r["src"]]) for r in recs if r["src"] in old_stems)
print(f"old-dataset comparison done {time.time() - t0:.0f}s", flush=True)

# ------------------------------------------------------------------ 5. contact sheets
SHEETS.mkdir()
rng = random.Random(SEED)


def draw(img, boxes, s=1.0, thick=2):
    for c, x1, y1, x2, y2 in boxes:
        cv2.rectangle(img, (int(x1 * s), int(y1 * s)), (int(x2 * s), int(y2 * s)), COLORS[c], thick)
        cv2.putText(img, NAMES[c], (int(x1 * s), max(10, int(y1 * s) - 3)), cv2.FONT_HERSHEY_SIMPLEX, 0.4, COLORS[c], 1, cv2.LINE_AA)
    return img


def tile(r, size=300, focus=None):
    img = cv2.imread(str(EX / r["split"] / "images" / r["name"]))
    if focus is not None:
        c, x1, y1, x2, y2 = focus
        bw, bh = x2 - x1, y2 - y1
        X1, Y1 = int(max(0, x1 - bw)), int(max(0, y1 - bh))
        X2, Y2 = int(min(r["w"], x2 + bw)), int(min(r["h"], y2 + bh))
        img = img[Y1:Y2, X1:X2].copy()
        shifted = [[b[0], b[1] - X1, b[2] - Y1, b[3] - X1, b[4] - Y1] for b in r["boxes"]]
        draw(img, shifted, 1.0, 1)
        cv2.rectangle(img, (int(x1 - X1), int(y1 - Y1)), (int(x2 - X1), int(y2 - Y1)), (0, 255, 255), 2)
    else:
        draw(img, r["boxes"], 1.0, max(1, int(max(r["w"], r["h"]) / 500)))
    s = size / max(img.shape[:2])
    img = cv2.resize(img, (max(1, int(img.shape[1] * s)), max(1, int(img.shape[0] * s))), interpolation=cv2.INTER_AREA)
    can = np.full((size + 16, size, 3), 30, np.uint8); can[:img.shape[0], :img.shape[1]] = img
    cv2.putText(can, f"{r['split']}/{r['name'][:38]}", (2, size + 12), cv2.FONT_HERSHEY_SIMPLEX, 0.33, (255, 255, 255), 1)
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
    made.append(sheet([tile(r) for r in pick], 4, f"random_{sp}.jpg", f"Random {sp} images (seed {SEED}), all annotations"))
for c, n in NAMES.items():
    items = [(r, b) for r in recs for b in r["boxes"] if b[0] == c]
    pick = rng.sample(items, min(20, len(items)))
    made.append(sheet([tile(r, 220, b) for r, b in pick], 5, f"class_{c}_{n.replace(' ', '_')}.jpg", f"Class {c} '{n}': 20 random instances (yellow = sampled box)"))
by_name = {(r["split"], r["name"]): r for r in recs}
for key in ("person_without_head_label", "person_without_torso_label"):
    L = [x for x in susp[key] if x[3] >= 1.0]            # only persons >= 1% of image (assessable size)
    pick = rng.sample(L, min(20, len(L)))
    made.append(sheet([tile(by_name[(s, n)], 220, [3, *b]) for s, n, b, _ in pick], 5, f"suspect_{key}.jpg",
                      f"AUTOMATED SUSPICION ONLY - {key} (person >=1% of image), 20 random"))
if cross_groups:
    tl = []
    for g in rng.sample(cross_groups, min(8, len(cross_groups))):
        for i in sorted(g, key=lambda k: recs[k]["split"])[:2]:
            tl.append(tile(recs[i], 240))
    made.append(sheet(tl, 4, "near_duplicates_cross_split.jpg", "Cross-split near-duplicate pairs (pHash<=8 & dHash<=12), 8 random groups"))
if old_near:
    tl = []
    for s, n, os_, on, p, d in rng.sample(old_near, min(8, len(old_near))):
        tl.append(tile(by_name[(s, n)], 240))
        o = cv2.imread(str(OLD / os_ / "images" / on)); sc = 240 / max(o.shape[:2]); o = cv2.resize(o, None, fx=sc, fy=sc)
        can = np.full((256, 240, 3), 30, np.uint8); can[:o.shape[0], :o.shape[1]] = o
        cv2.putText(can, f"OLD {os_}/{on[:30]}", (2, 252), cv2.FONT_HERSHEY_SIMPLEX, 0.33, (0, 255, 255), 1); tl.append(can)
    made.append(sheet(tl, 4, "overlap_with_old_dataset.jpg", "v9 image (left) vs near-duplicate in OUR CURRENT dataset (right), 8 random pairs"))

# ------------------------------------------------------------------ 6. save
res = {"archive": "dataset/roboflow_ppe_v9/PPE.v9i.yolov8.zip", "data_yaml": cfg, "names": NAMES, "seconds": round(time.time() - t0, 1),
       "problems_counts": {k: len(v) for k, v in problems.items()}, "problems_examples": {k: v[:25] for k, v in problems.items()},
       "label_row_field_counts": dict(Counter(k for r in recs for k in r["fields"] for _ in range(r["fields"][k]))),
       "split_stats": stats, "box_geometry": geom,
       "head_box_width_over_person_width_median": round(float(np.median(helmet_head_ratio)), 3) if helmet_head_ratio else None,
       "person_heuristics": {"person_boxes": n_person, "images_with_person": images_with_person,
                             "images_with_ppe_labels_but_no_person": images_with_ppe_no_person,
                             **{k: len(v) for k, v in susp.items()},
                             **{k + "_person_ge_1pct": sum(1 for x in v if x[3] >= 1.0) for k, v in susp.items() if k.startswith("person_")}},
       "duplicates": {"exact_sha_groups": len(exact_groups), "exact_sha_cross_split_groups": len(exact_cross), "exact_examples": exact_groups[:20],
                      "roboflow_source_stems_in_multiple_splits": len(src_cross), "source_stem_examples": dict(list(src_cross.items())[:20]),
                      "source_stems_with_multiple_images": sum(1 for v in src_multi.values() if v > 1),
                      "near_dup_pairs_phash8_dhash12": len(near_pairs), "near_dup_pairs_strict_phash4_dhash6": len(strict),
                      "near_dup_groups": len(groups), "near_dup_groups_cross_split": len(cross_groups), "leakage_counts": dict(leak),
                      "cross_split_group_examples": [[f"{recs[i]['split']}/{recs[i]['name']}" for i in g] for g in cross_groups[:30]]},
       "overlap_with_current_project_dataset": {"exact_sha_matches": len(cross_exact), "exact_examples": cross_exact[:20],
                                                "near_dup_pairs": len(old_near),
                                                "near_dup_by_split_pair": dict(Counter(f"v9_{a}->old_{c}" for a, _, c, *_ in old_near)),
                                                "v9_images_with_near_dup_in_old": len({(a, b) for a, b, *_ in old_near}),
                                                "near_dup_examples": old_near[:30],
                                                "roboflow_stem_matches_by_split_pair": {f"v9_{a}->old_{b}": n for (a, b), n in stem_overlap_old.items()}},
       "contact_sheets": made}
OUTJ.write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
for k in ("person_without_head_label", "person_without_torso_label"):
    p = AUD / f"suspect_{k}.csv"
    assert not p.exists()
    p.write_text("split,image,person_box_xyxy_px,person_area_pct\n" + "".join(f"{s},{n},\"{b}\",{a}\n" for s, n, b, a in susp[k]), encoding="utf-8")
print(json.dumps({k: res[k] for k in ("problems_counts", "label_row_field_counts", "box_geometry", "head_box_width_over_person_width_median",
                                     "person_heuristics", "duplicates", "overlap_with_current_project_dataset")}, indent=1, default=str)[:9000])
print(json.dumps(stats, indent=1))
print("done", round(time.time() - t0, 1), "s")
