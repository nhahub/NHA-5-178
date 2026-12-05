"""M6.3 dataset audit (read-only). No model, no training, no file in dataset/ or the V9 extraction is written.

python -B -I audit_m6_3.py <project_dir> <out_dir>
Reads   dataset/processed/PPE (all splits, YAMLs, split_groups.csv) and, for overlap analysis only,
        runs/M5/roboflow_v9_audit_20261203_191208/extracted.
Writes  only new files in <out_dir>: file_manifest.csv, audit_results.json, csv lists, contact_sheets/.
Near-duplicate thresholds are the ones used in the V5/V9 audits (pHash<=8 & dHash<=12; strict <=4 & <=6), plus a
'loose' level (pHash<=12 & dHash<=18) used only to propose conservative exclusions.
"""
import ast, csv, hashlib, json, random, re, sys, time
from collections import Counter, defaultdict
from pathlib import Path

import cv2
import numpy as np

PROJECT, OUT = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
DS = PROJECT / "dataset/processed/PPE"
V9 = PROJECT / "runs/M5/roboflow_v9_audit_20261203_191208/extracted"
SPLITS = ["train", "train_balanced", "valid", "test"]
CORE = ["train", "valid", "test"]
NAMES = {0: "Helmet", 1: "NoHelmet", 2: "NoVest", 3: "Vest"}
V9_TO_OURS = {0: 0, 1: 1, 2: 2, 4: 3}          # v9 person (3) dropped
LEAKED = {"00679", "00699", "00702", "00706", "00717", "00719", "00721", "00731", "00738"}
SEED = 20261204
STEM = re.compile(r"^(.*?)_(jpg|jpeg|png)\.rf\.", re.I)
SHEETS = OUT / "contact_sheets"
for f in ("audit_results.json", "file_manifest.csv"):
    assert not (OUT / f).exists()
assert not SHEETS.exists()
t0 = time.time()
POP = np.array([bin(i).count("1") for i in range(256)], np.uint8)


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def hashes(img):
    g = img if img.ndim == 2 else cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    d = cv2.dct(cv2.resize(g, (32, 32), interpolation=cv2.INTER_AREA).astype(np.float32))[:8, :8].flatten()
    s = cv2.resize(g, (9, 8), interpolation=cv2.INTER_AREA)
    pk = lambda bits: np.packbits(bits).view(np.uint64)[0]
    return pk(d > np.median(d[1:])), pk((s[:, 1:] > s[:, :-1]).flatten())


def ham(a, b):
    x = np.bitwise_xor(a[:, None], b[None, :]).view(np.uint8).reshape(len(a), len(b), 8)
    return POP[x].sum(axis=2, dtype=np.uint16)


def iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0])); iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    return inter / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter + 1e-12)


def stem_of(name):
    m = STEM.match(name)
    return m.group(1) if m else Path(name).stem


# ------------------------------------------------------------------ 0. file manifest (sha256 of every dataset file)
man_rows = []
tree = hashlib.sha256()
for p in sorted(x for x in DS.rglob("*") if x.is_file()):
    st = p.stat(); h = sha(p)
    man_rows.append([p.relative_to(PROJECT).as_posix(), st.st_size, st.st_mtime_ns, h])
    tree.update(f"{p.as_posix()}|{st.st_size}|{st.st_mtime_ns}|{h}\n".encode())
with open(OUT / "file_manifest.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f); w.writerow(["path", "size", "mtime_ns", "sha256"]); w.writerows(man_rows)
manifest = {"files": len(man_rows), "tree_sha256": tree.hexdigest(),
            "yaml_and_csv": {r[0]: r[3] for r in man_rows if r[0].endswith((".yaml", ".csv"))},
            "labels_cache": {r[0]: {"sha256": r[3], "mtime": time.strftime("%Y-%m-%d %H:%M", time.localtime(r[2] / 1e9))}
                             for r in man_rows if r[0].endswith("labels.cache")}}
print(f"manifest {len(man_rows)} files {time.time() - t0:.0f}s", flush=True)

# ------------------------------------------------------------------ 1. load + validate
problems = defaultdict(list)


def load(root, sp, nc, contra, with_flip=True, tag=""):
    recs = []
    imgs = {p.stem: p for p in (root / sp / "images").iterdir() if p.is_file()}
    labs = {p.stem: p for p in (root / sp / "labels").iterdir() if p.is_file() and p.suffix == ".txt"}
    for s in sorted(set(labs) - set(imgs)):
        problems[f"{tag}{sp}:orphan_label"].append(s)
    for s in sorted(set(imgs) - set(labs)):
        problems[f"{tag}{sp}:image_without_label_file"].append(s)
    for stem, ip in sorted(imgs.items()):
        raw = ip.read_bytes()
        img = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            problems[f"{tag}{sp}:undecodable_image"].append(ip.name); continue
        H, W = img.shape[:2]
        ph, dh = hashes(img)
        fph, fdh = hashes(cv2.flip(img, 1)) if with_flip else (None, None)
        boxes, raw_rows = [], []
        lp = labs.get(stem)
        text = lp.read_text(encoding="utf-8", errors="replace") if lp else ""
        for ln, line in enumerate(text.splitlines(), 1):
            f = line.split()
            if not f:
                continue
            where = f"{sp}/{stem}.txt:{ln}"
            if len(f) != 5:
                problems[f"{tag}{sp}:wrong_field_count"].append(where); continue
            try:
                c = int(f[0]); x, y, w, h = map(float, f[1:])
            except ValueError:
                problems[f"{tag}{sp}:unparseable_row"].append(where); continue
            if float(f[0]) != c or not 0 <= c < nc:
                problems[f"{tag}{sp}:invalid_class_id"].append(where); continue
            if not all(np.isfinite([x, y, w, h])):
                problems[f"{tag}{sp}:non_finite"].append(where); continue
            if any(v < -1e-6 or v > 1 + 1e-6 for v in (x, y, w, h)):
                problems[f"{tag}{sp}:coord_out_of_0_1"].append(where)
            if w <= 0 or h <= 0:
                problems[f"{tag}{sp}:zero_or_negative_size"].append(where); continue
            x1, y1, x2, y2 = (x - w / 2) * W, (y - h / 2) * H, (x + w / 2) * W, (y + h / 2) * H
            if x1 < -1 or y1 < -1 or x2 > W + 1 or y2 > H + 1:
                problems[f"{tag}{sp}:box_extends_outside_image_gt_1px"].append(where)
            if (x2 - x1) < 3 or (y2 - y1) < 3:
                problems[f"{tag}{sp}:tiny_box_lt_3px"].append(where)
            boxes.append([c, max(0, x1), max(0, y1), min(W, x2), min(H, y2)])
            raw_rows.append((c, x, y, w, h))
        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                a, b = boxes[i], boxes[j]
                v = iou(a[1:], b[1:])
                if a[0] == b[0] and v > 0.9:
                    problems[f"{tag}{sp}:duplicate_box_same_class_iou_gt_0.9"].append(f"{stem}")
                if v > 0.6 and {a[0], b[0]} in contra:
                    problems[f"{tag}{sp}:contradictory_overlap_iou_gt_0.6"].append(f"{stem}: {sorted({a[0], b[0]})}")
        recs.append({"split": sp, "name": ip.name, "stem": stem, "src": stem_of(ip.name), "sha": hashlib.sha256(raw).hexdigest(),
                     "w": W, "h": H, "ph": ph, "dh": dh, "fph": fph, "fdh": fdh, "boxes": boxes, "rows": raw_rows,
                     "empty": not boxes, "mean": float(img.mean())})
    return recs


R = {sp: load(DS, sp, 4, ({0, 1}, {2, 3})) for sp in SPLITS}
print(f"dataset decoded {time.time() - t0:.0f}s", flush=True)

# ------------------------------------------------------------------ 2. statistics, imbalance, small objects
def scope(r):
    hd = any(b[0] in (0, 1) for b in r["boxes"]); ts = any(b[0] in (2, 3) for b in r["boxes"])
    return "both" if hd and ts else ("head_only" if hd else ("torso_only" if ts else "none"))


stats = {}
for sp in SPLITS + ["test_clean"]:
    L = [r for r in R["test"] if r["src"] not in LEAKED] if sp == "test_clean" else R[sp]
    inst = Counter(NAMES[b[0]] for r in L for b in r["boxes"])
    imgw = Counter(n for r in L for n in {NAMES[b[0]] for b in r["boxes"]})
    sizes = Counter(f"{r['w']}x{r['h']}" for r in L)
    stats[sp] = {"images": len(L), "instances": dict(inst), "total_instances": sum(inst.values()),
                 "images_containing_class": dict(imgw), "background_images": sum(r["empty"] for r in L),
                 "boxes_per_image_mean": round(sum(len(r["boxes"]) for r in L) / max(len(L), 1), 2),
                 "boxes_per_image_max": max(len(r["boxes"]) for r in L),
                 "distinct_image_sizes": len(sizes), "top_image_sizes": dict(sizes.most_common(8)),
                 "square_images": sum(r["w"] == r["h"] for r in L),
                 "width_px_p5_median_p95": [int(np.percentile([r["w"] for r in L], q)) for q in (5, 50, 95)],
                 "scope": dict(Counter(scope(r) for r in L)),
                 "imbalance": {"Helmet_per_NoHelmet": round(inst["Helmet"] / max(inst["NoHelmet"], 1), 2),
                               "Vest_per_NoVest": round(inst["Vest"] / max(inst["NoVest"], 1), 2),
                               "max_over_min_class": round(max(inst.values()) / max(min(inst.values()), 1), 2)}}
small = {}
for sp in ["train", "valid", "test_clean"]:
    L = [r for r in R["test"] if r["src"] not in LEAKED] if sp == "test_clean" else R[sp]
    small[sp] = {}
    for c, n in NAMES.items():
        B = [(r, b) for r in L for b in r["boxes"] if b[0] == c]
        area = np.array([(b[3] - b[1]) * (b[4] - b[2]) / (r["w"] * r["h"]) for r, b in B])
        lng = np.array([max(b[3] - b[1], b[4] - b[2]) for _, b in B])
        scale = np.array([1.0 / max(r["w"], r["h"]) for r, _ in B])
        e = {"n": len(B), "area_lt_1pct": int((area < 0.01).sum()), "area_1_to_5pct": int(((area >= 0.01) & (area < 0.05)).sum()),
             "area_ge_5pct": int((area >= 0.05).sum()), "native_long_side_px_p5_median": [round(float(np.percentile(lng, 5)), 1), round(float(np.median(lng)), 1)]}
        for s in (320, 416, 640):
            eff = lng * scale * s
            e[f"at_imgsz_{s}"] = {"median_px": round(float(np.median(eff)), 1), "lt_8px": int((eff < 8).sum()),
                                  "lt_16px": int((eff < 16).sum()), "lt_16px_pct": round(float((eff < 16).mean()) * 100, 1)}
        small[sp][n] = e

# ------------------------------------------------------------------ 3. train_balanced composition
tb, tr = {r["stem"]: r for r in R["train_balanced"]}, {r["stem"]: r for r in R["train"]}
flips = [s for s in tb if s.endswith("_flip")]
copies = [s for s in tb if not s.endswith("_flip")]
tbc = {"images": len(tb), "copies_of_train": len(copies), "flipped_images": len(flips),
       "copies_missing_from_train": [s for s in copies if s not in tr], "train_images_missing_from_balanced": [s for s in tr if s not in tb],
       "copies_byte_identical_to_train": sum(tb[s]["sha"] == tr[s]["sha"] for s in copies if s in tr),
       "copies_label_identical": sum(tb[s]["rows"] == tr[s]["rows"] for s in copies if s in tr)}
pix = []
for s in random.Random(SEED).sample([s for s in copies if s in tr], 50):
    a = cv2.imread(str(DS / "train/images" / tr[s]["name"])).astype(np.int16)
    b = cv2.imread(str(DS / "train_balanced/images" / tb[s]["name"])).astype(np.int16)
    pix.append(float(np.abs(a - b).mean()))
tbc["reencode_mean_abs_pixel_diff_50_sample"] = [round(min(pix), 3), round(float(np.median(pix)), 3), round(max(pix), 3)]
flip_ok, flip_cls = 0, Counter()
for s in flips:
    src = tr.get(s[:-5])
    if src is None:
        continue
    exp = sorted((c, round(1 - x, 5), round(y, 5), round(w, 5), round(h, 5)) for c, x, y, w, h in src["rows"])
    got = sorted((c, round(x, 5), round(y, 5), round(w, 5), round(h, 5)) for c, x, y, w, h in tb[s]["rows"])
    flip_ok += all(abs(a[i] - b[i]) < 2e-5 for a, b in zip(exp, got) for i in range(5)) and len(exp) == len(got)
    flip_cls.update(NAMES[c] for c, *_ in src["rows"])
tbc["flip_labels_consistent_with_source"] = flip_ok
tbc["instances_added_by_flips"] = dict(flip_cls)
tbc["flip_sources_also_in_train_counted_twice"] = sum(s[:-5] in tr for s in flips)

# ------------------------------------------------------------------ 4. split_groups.csv consistency
sg = list(csv.DictReader(open(DS / "split_groups.csv", encoding="utf-8-sig")))
actual = {r["name"]: sp for sp in CORE for r in R[sp]}
sgc = {"rows": len(sg), "groups": len({r["Group_ID"] for r in sg}),
       "split_mismatch": [r["Image_Name"] for r in sg if actual.get(r["Image_Name"]) != r["New_Split"]][:50],
       "listed_but_missing": [r["Image_Name"] for r in sg if r["Image_Name"] not in actual][:50],
       "present_but_unlisted": [n for n in actual if n not in {r["Image_Name"] for r in sg}][:50],
       "multi_image_groups": sum(1 for g, c in Counter(r["Group_ID"] for r in sg).items() if c > 1)}

# ------------------------------------------------------------------ 5. duplicates and leakage across train / valid / test
core = [r for sp in CORE for r in R[sp]]
by_sha = defaultdict(list)
for r in core:
    by_sha[r["sha"]].append(f"{r['split']}/{r['name']}")
exact = [v for v in by_sha.values() if len(v) > 1]
PH = np.array([r["ph"] for r in core], np.uint64); DH = np.array([r["dh"] for r in core], np.uint64)
FPH = np.array([r["fph"] for r in core], np.uint64); FDH = np.array([r["fdh"] for r in core], np.uint64)


def pairs(PA, DA, PB, DB, pt, dt, same):
    out = []
    for i0 in range(0, len(PA), 400):
        P = ham(PA[i0:i0 + 400], PB); D = ham(DA[i0:i0 + 400], DB)
        ii, jj = np.where((P <= pt) & (D <= dt))
        for a, b in zip(ii + i0, jj):
            if not same or a < b:
                out.append((int(a), int(b), int(P[a - i0, b]), int(D[a - i0, b])))
    return out


near = pairs(PH, DH, PH, DH, 8, 12, True)
loose = pairs(PH, DH, PH, DH, 12, 18, True)
mirror = [(a, b, p, d) for a, b, p, d in pairs(FPH, FDH, PH, DH, 8, 12, False) if a != b]
mirror = list({tuple(sorted((a, b))) + (p, d) for a, b, p, d in mirror})


def summarize(pl, label):
    cross = [(a, b, p, d) for a, b, p, d in pl if core[a]["split"] != core[b]["split"]]
    kinds = Counter("-".join(sorted((core[a]["split"], core[b]["split"]))) for a, b, *_ in cross)
    holdout = {core[x]["name"] for a, b, *_ in cross for x in (a, b) if core[x]["split"] in ("valid", "test")}
    return {"pairs": len(pl), "cross_split_pairs": len(cross), "by_split_pair": dict(kinds),
            "valid_images_involved": sum(1 for n in holdout if actual[n] == "valid"),
            "test_images_involved": sum(1 for n in holdout if actual[n] == "test"),
            "test_clean_images_involved": sum(1 for n in holdout if actual[n] == "test" and stem_of(n) not in LEAKED)}, cross


dup_std, cross_std = summarize(near, "std")
dup_loose, cross_loose = summarize(loose, "loose")
dup_mirror, cross_mirror = summarize(mirror, "mirror")
# sequences: consecutive numeric stems, same resolution, loose visual similarity, spanning splits
num = {}
for i, r in enumerate(core):
    if r["src"].isdigit():
        num[int(r["src"])] = i
seq_parent = {i: i for i in num.values()}


def sf(x):
    while seq_parent[x] != x:
        seq_parent[x] = seq_parent[seq_parent[x]]; x = seq_parent[x]
    return x


for n, i in num.items():
    for k in range(1, 4):
        j = num.get(n + k)
        if j is None:
            continue
        a, b = core[i], core[j]
        if (a["w"], a["h"]) == (b["w"], b["h"]) and int(ham(np.array([a["ph"]], np.uint64), np.array([b["ph"]], np.uint64))[0, 0]) <= 16:
            seq_parent[sf(i)] = sf(j)
seqs = defaultdict(list)
for i in num.values():
    seqs[sf(i)].append(i)
seqs = [sorted(g, key=lambda i: int(core[i]["src"])) for g in seqs.values() if len(g) >= 3]
seq_cross = [g for g in seqs if len({core[i]["split"] for i in g}) > 1]
seq_info = {"sequences_ge3_frames": len(seqs), "sequences_spanning_splits": len(seq_cross),
            "detail": [{"range": f"{core[g[0]]['src']}-{core[g[-1]]['src']}", "size": f"{core[g[0]]['w']}x{core[g[0]]['h']}",
                        "frames": len(g), "by_split": dict(Counter(core[i]["split"] for i in g)),
                        "holdout_frames": [core[i]["name"] for i in g if core[i]["split"] != "train"]} for g in seq_cross]}
# leakage list (union of evidence) for the proposed clean holdouts
leak_rows = []
for kind, cl in (("near_std", cross_std), ("near_loose", cross_loose), ("mirrored", cross_mirror)):
    for a, b, p, d in cl:
        for x, y in ((a, b), (b, a)):
            if core[x]["split"] in ("valid", "test"):
                leak_rows.append([core[x]["split"], core[x]["name"], kind, core[y]["split"], core[y]["name"], p, d])
for g in seq_cross:
    for i in g:
        if core[i]["split"] in ("valid", "test"):
            leak_rows.append([core[i]["split"], core[i]["name"], "sequence", "", f"{core[g[0]]['src']}-{core[g[-1]]['src']}", "", ""])
with open(OUT / "holdout_leakage_candidates.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f); w.writerow(["holdout_split", "holdout_image", "evidence", "other_split", "other_image_or_range", "phash", "dhash"])
    w.writerows(sorted(leak_rows))
print(f"internal duplicates done {time.time() - t0:.0f}s", flush=True)

# ------------------------------------------------------------------ 6. V9 overlap (for the proposed training copy)
v9 = []
for sp in CORE:
    v9 += load(V9, sp, 5, ({0, 1}, {2, 4}), with_flip=True, tag="V9_")
print(f"v9 decoded {time.time() - t0:.0f}s", flush=True)
VPH = np.array([r["ph"] for r in v9], np.uint64); VDH = np.array([r["dh"] for r in v9], np.uint64)
VFPH = np.array([r["fph"] for r in v9], np.uint64); VFDH = np.array([r["fdh"] for r in v9], np.uint64)
ov = {}
for kind, (A, B, pt, dt) in {"std": ((VPH, VDH), (PH, DH), 8, 12), "loose": ((VPH, VDH), (PH, DH), 12, 18),
                             "mirrored": ((VFPH, VFDH), (PH, DH), 8, 12)}.items():
    ov[kind] = pairs(A[0], A[1], B[0], B[1], pt, dt, False)
v9_excl = defaultdict(set)
for kind, pl in ov.items():
    for a, b, p, d in pl:
        v9_excl[a].add(f"{kind}:{core[b]['split']}")
v9_dupgroups_parent = list(range(len(v9)))


def vf(x):
    while v9_dupgroups_parent[x] != x:
        v9_dupgroups_parent[x] = v9_dupgroups_parent[v9_dupgroups_parent[x]]; x = v9_dupgroups_parent[x]
    return x


for a, b, p, d in pairs(VPH, VDH, VPH, VDH, 8, 12, True):
    v9_dupgroups_parent[vf(a)] = vf(b)
grp = defaultdict(list)
for i in range(len(v9)):
    grp[vf(i)].append(i)
# conservative rule: exclude a whole V9 near-dup group if ANY member overlaps OUR valid or test (any evidence level)
hold_hit = {i for i, ev in v9_excl.items() if any(e.split(":")[1] in ("valid", "test") for e in ev)}
excl_groups = {vf(i) for i in hold_hit}
excluded_holdout = {i for g in excl_groups for i in grp[g]}
train_dup = {i for i, ev in v9_excl.items() if i not in excluded_holdout}          # only overlaps our train
collage = {i for i, r in enumerate(v9) if re.fullmatch(r"r\d+", r["src"]) or re.fullmatch(r"r\d+_png", r["src"])}
person_only = {i for i, r in enumerate(v9) if r["boxes"] and all(b[0] == 3 for b in r["boxes"])}
keep = [i for i in range(len(v9)) if i not in excluded_holdout and i not in train_dup and i not in person_only]
keep_no_collage = [i for i in keep if i not in collage]


def remapped_counts(idx):
    c = Counter(NAMES[V9_TO_OURS[b[0]]] for i in idx for b in v9[i]["boxes"] if b[0] in V9_TO_OURS)
    return {"images": len(idx), "instances": dict(c), "scope": dict(Counter(
        ("both" if any(b[0] in (0, 1) for b in v9[i]["boxes"]) and any(b[0] in (2, 4) for b in v9[i]["boxes"])
         else "head_only" if any(b[0] in (0, 1) for b in v9[i]["boxes"]) else "torso_only" if any(b[0] in (2, 4) for b in v9[i]["boxes"]) else "none")
        for i in idx))}


v9_plan = {"v9_images": len(v9),
           "overlap_pairs": {k: len(v) for k, v in ov.items()},
           "v9_images_overlapping_our_valid_or_test_any_level": len(hold_hit),
           "v9_images_excluded_with_their_near_dup_group": len(excluded_holdout),
           "v9_images_overlapping_only_our_train": len(train_dup),
           "v9_person_only_images": len(person_only), "v9_collage_r_family": len(collage),
           "proposed_keep": remapped_counts(keep), "proposed_keep_without_collages": remapped_counts(keep_no_collage),
           "our_train": {"images": len(R["train"]), "instances": stats["train"]["instances"]}}
with open(OUT / "v9_proposed_exclusions.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f); w.writerow(["v9_split", "v9_image", "reason", "evidence"])
    for i in sorted(excluded_holdout | train_dup | person_only):
        reason = "overlaps_our_valid_or_test_group" if i in excluded_holdout else ("duplicate_of_our_train" if i in train_dup else "person_only_no_ppe")
        w.writerow([v9[i]["split"], v9[i]["name"], reason, ";".join(sorted(v9_excl.get(i, [])))])
with open(OUT / "v9_collage_candidates.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f); w.writerow(["v9_split", "v9_image"]); w.writerows([[v9[i]["split"], v9[i]["name"]] for i in sorted(collage)])
print(f"v9 overlap done {time.time() - t0:.0f}s", flush=True)

# ------------------------------------------------------------------ 7. contact sheets
SHEETS.mkdir()
rng = random.Random(SEED)
COL = [(40, 160, 40), (40, 40, 220), (0, 120, 255), (200, 150, 0), (200, 80, 200)]


def tile(root, r, names, tag, size=240):
    img = cv2.imdecode(np.fromfile(str(root / r["split"] / "images" / r["name"]), np.uint8), cv2.IMREAD_COLOR)
    for c, x1, y1, x2, y2 in r["boxes"]:
        cv2.rectangle(img, (int(x1), int(y1)), (int(x2), int(y2)), COL[c], max(1, int(max(r["w"], r["h"]) / 400)))
    s = size / max(img.shape[:2]); img = cv2.resize(img, (max(1, int(img.shape[1] * s)), max(1, int(img.shape[0] * s))))
    can = np.full((size + 16, size, 3), 30, np.uint8); can[:img.shape[0], :img.shape[1]] = img
    cv2.putText(can, f"{tag}{r['split']}/{r['name'][:30]}", (2, size + 12), cv2.FONT_HERSHEY_SIMPLEX, 0.33, (255, 255, 255), 1)
    return can


def sheet(tiles, path, title, cols=4):
    if not tiles:
        return None
    while len(tiles) % cols:
        tiles.append(np.zeros_like(tiles[0]))
    grid = np.vstack([np.hstack(tiles[i:i + cols]) for i in range(0, len(tiles), cols)])
    head = np.full((26, grid.shape[1], 3), 245, np.uint8)
    cv2.putText(head, title, (6, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (20, 20, 20), 1, cv2.LINE_AA)
    cv2.imwrite(str(SHEETS / path), np.vstack([head, grid]), [cv2.IMWRITE_JPEG_QUALITY, 88])
    return path


made = []
known = set()
for g in seq_cross:
    known |= set(g)
new_cross = [(a, b) for a, b, *_ in cross_std if a not in known and b not in known]
made.append(sheet([t for a, b in rng.sample(new_cross, min(8, len(new_cross))) for t in (tile(DS, core[a], NAMES, ""), tile(DS, core[b], NAMES, ""))],
                  "cross_split_near_duplicates.jpg", "Cross-split near-duplicates (pHash<=8 & dHash<=12), excluding known video sequences"))
lo = [(a, b) for a, b, p, d in cross_loose if (p > 8 or d > 12) and a not in known and b not in known]
made.append(sheet([t for a, b in rng.sample(lo, min(8, len(lo))) for t in (tile(DS, core[a], NAMES, ""), tile(DS, core[b], NAMES, ""))],
                  "cross_split_loose_only.jpg", "Cross-split pairs found ONLY at loose thresholds (pHash<=12 & dHash<=18): check for false alarms"))
made.append(sheet([t for a, b, *_ in rng.sample(cross_mirror, min(8, len(cross_mirror))) for t in (tile(DS, core[a], NAMES, ""), tile(DS, core[b], NAMES, ""))],
                  "cross_split_mirrored.jpg", "Cross-split MIRRORED near-duplicates (flipped pHash<=8 & dHash<=12)"))
for g in seq_cross[:2]:
    pick = [g[0]] + [i for i in g if core[i]["split"] != "train"][:6] + [g[-1]]
    made.append(sheet([tile(DS, core[i], NAMES, "") for i in pick], f"sequence_{core[g[0]]['src']}.jpg", f"Sequence {core[g[0]]['src']}-{core[g[-1]]['src']} spanning splits"))
vh = [(a, b) for kind in ("std", "loose", "mirrored") for a, b, *_ in ov[kind] if core[b]["split"] in ("valid", "test")]
vh = list(dict.fromkeys(vh))
made.append(sheet([t for a, b in rng.sample(vh, min(8, len(vh))) for t in (tile(V9, v9[a], None, "V9 "), tile(DS, core[b], NAMES, "OURS "))],
                  "v9_overlap_with_our_holdouts.jpg", "V9 image (left) vs OUR valid/test image (right): proposed exclusions, 8 random"))
made = [m for m in made if m]

# ------------------------------------------------------------------ 8. save
res = {"dataset": "dataset/processed/PPE", "manifest": manifest, "problems_counts": {k: len(v) for k, v in problems.items()},
       "problems_examples": {k: v[:20] for k, v in problems.items()}, "split_stats": stats, "small_objects": small,
       "train_balanced": tbc, "split_groups_csv": sgc,
       "exact_duplicate_groups": exact, "near_duplicates_std": dup_std, "near_duplicates_loose": dup_loose,
       "mirrored_near_duplicates": dup_mirror, "sequences": seq_info,
       "holdout_leakage_candidates": {"rows": len(leak_rows), "valid_images": len({r[1] for r in leak_rows if r[0] == "valid"}),
                                      "test_images": len({r[1] for r in leak_rows if r[0] == "test"}),
                                      "test_clean_images": len({r[1] for r in leak_rows if r[0] == "test" and stem_of(r[1]) not in LEAKED})},
       "v9_plan": v9_plan, "contact_sheets": made, "seconds": round(time.time() - t0, 1)}
(OUT / "audit_results.json").write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
print(json.dumps({k: v for k, v in res.items() if k not in ("problems_examples", "small_objects")}, indent=1, default=str)[:20000])
print(json.dumps(small, indent=1))
