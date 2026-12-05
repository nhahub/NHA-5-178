"""M6.3 derived dataset build: dataset/derived/ppe_m6_v1 (approved plan P1-P7, M6_3_REPORT.md section 8).

python -B -I build_ppe_m6_v1.py plan   <project_dir> <build_dir>   # dry run: decode, select, leakage-check the PLANNED splits;
                                                                    # writes only <build_dir>/plan/*
python -B -I build_ppe_m6_v1.py build  <project_dir> <build_dir>   # copy per plan into dataset/derived/ppe_m6_v1 (must not exist)
python -B -I build_ppe_m6_v1.py verify <project_dir> <build_dir>   # independent re-read of the derived folder from disk;
                                                                    # writes only <build_dir>/verification/*

Sources are READ ONLY: dataset/processed/PPE/{train,valid,test} (never train_balanced) and the V9 extraction
runs/M5/roboflow_v9_audit_20261203_191208/extracted. Images and our labels are copied byte-for-byte (shutil.copy2).
V9 labels are rewritten in the copy only: class 0->0, 1->1, 2->2, 4->3, person (3) rows dropped, coordinates verbatim.
Exclusion inputs are the M6.3 audit lists (runs/M6/m6_3_dataset_audit_20261204_012616), counts asserted.
Hash functions and near-duplicate thresholds are identical to audit_m6_3.py.
"""
import csv, hashlib, json, re, shutil, sys, time
from collections import Counter, defaultdict
from pathlib import Path

import cv2
import numpy as np

MODE = sys.argv[1]
PROJECT, OUT = Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve()
assert MODE in ("plan", "build", "verify") and OUT.parent == PROJECT / "runs/M6", (MODE, OUT)
DS = PROJECT / "dataset/processed/PPE"
V9 = PROJECT / "runs/M5/roboflow_v9_audit_20261203_191208/extracted"
AUD = PROJECT / "runs/M6/m6_3_dataset_audit_20261204_012616"
DST = PROJECT / "dataset/derived/ppe_m6_v1"
PLAN = OUT / "plan"
NAMES = {0: "Helmet", 1: "NoHelmet", 2: "NoVest", 3: "Vest"}
V9_TO_OURS = {0: 0, 1: 1, 2: 2, 4: 3}            # V9: helmet, no helmet, no-vest, person, vest
LEAKED = {"00679", "00699", "00702", "00706", "00717", "00719", "00721", "00731", "00738"}
STEM = re.compile(r"^(.*?)_(jpg|jpeg|png)\.rf\.", re.I)
POP = np.array([bin(i).count("1") for i in range(256)], np.uint8)
LEVELS = {"near_std": (8, 12), "near_loose": (12, 18)}       # mirrored uses the std thresholds on flipped hashes
t0 = time.time()


def log(*a):
    print(f"[{time.time() - t0:6.0f}s]", *a, flush=True)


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


def pairs(PA, DA, PB, DB, pt, dt):
    out = []
    for i0 in range(0, len(PA), 400):
        P = ham(PA[i0:i0 + 400], PB); D = ham(DA[i0:i0 + 400], DB)
        ii, jj = np.where((P <= pt) & (D <= dt))
        out += [(int(a + i0), int(b), int(P[a, b]), int(D[a, b])) for a, b in zip(ii, jj)]
    return out


def stem_of(name):
    m = STEM.match(name)
    return m.group(1) if m else Path(name).stem


def iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0])); iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    return inter / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter + 1e-12)


def load_dir(root, nc, contra, problems, tag, names=None):
    """Decode every image of root/images (or only `names`), parse root/labels; same checks as audit_m6_3.load()."""
    imgs = {p.stem: p for p in (root / "images").iterdir() if p.is_file()}
    labs = {p.stem: p for p in (root / "labels").iterdir() if p.is_file() and p.suffix == ".txt"} if (root / "labels").exists() else {}
    if names is None:
        for s in sorted(set(labs) - set(imgs)):
            problems[f"{tag}:orphan_label"].append(s)
    recs = []
    for stem, ip in sorted(imgs.items()):
        if names is not None and ip.name not in names:
            continue
        if stem not in labs:
            problems[f"{tag}:image_without_label_file"].append(ip.name)
        raw = ip.read_bytes()
        img = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            problems[f"{tag}:undecodable_image"].append(ip.name); continue
        H, W = img.shape[:2]
        ph, dh = hashes(img); fph, fdh = hashes(cv2.flip(img, 1))
        lp = labs.get(stem)
        text = lp.read_text(encoding="utf-8", errors="replace") if lp else ""
        boxes = []
        for ln, line in enumerate(text.splitlines(), 1):
            f = line.split()
            if not f:
                continue
            where = f"{ip.name}:{ln}"
            if len(f) != 5:
                problems[f"{tag}:wrong_field_count"].append(where); continue
            try:
                c = int(f[0]); x, y, w, h = map(float, f[1:])
            except ValueError:
                problems[f"{tag}:unparseable_row"].append(where); continue
            if float(f[0]) != c or not 0 <= c < nc:
                problems[f"{tag}:invalid_class_id"].append(where); continue
            if not all(np.isfinite([x, y, w, h])):
                problems[f"{tag}:non_finite"].append(where); continue
            if any(v < -1e-6 or v > 1 + 1e-6 for v in (x, y, w, h)):
                problems[f"{tag}:coord_out_of_0_1"].append(where)
            if w <= 0 or h <= 0:
                problems[f"{tag}:zero_or_negative_size"].append(where); continue
            x1, y1, x2, y2 = (x - w / 2) * W, (y - h / 2) * H, (x + w / 2) * W, (y + h / 2) * H
            if x1 < -1 or y1 < -1 or x2 > W + 1 or y2 > H + 1:
                problems[f"{tag}:box_extends_outside_image_gt_1px"].append(where)
            if (x2 - x1) < 3 or (y2 - y1) < 3:
                problems[f"{tag}:WARN_tiny_box_lt_3px"].append(where)
            boxes.append([c, max(0, x1), max(0, y1), min(W, x2), min(H, y2)])
        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                a, b = boxes[i], boxes[j]; v = iou(a[1:], b[1:])
                if a[0] == b[0] and v > 0.9:
                    problems[f"{tag}:WARN_duplicate_box_same_class_iou_gt_0.9"].append(ip.name)
                if v > 0.6 and {a[0], b[0]} in contra:
                    problems[f"{tag}:WARN_contradictory_overlap_iou_gt_0.6"].append(f"{ip.name}: {sorted({a[0], b[0]})}")
        recs.append({"path": ip, "label": lp, "name": ip.name, "src": stem_of(ip.name), "sha": hashlib.sha256(raw).hexdigest(),
                     "w": W, "h": H, "ph": ph, "dh": dh, "fph": fph, "fdh": fdh, "cls": [b[0] for b in boxes]})
    return recs


def scope(cls, head, torso):
    h, t = any(c in head for c in cls), any(c in torso for c in cls)
    return "both" if h and t else "head_only" if h else "torso_only" if t else "background"


def counts(cls_lists):
    c = Counter(NAMES[x] for cl in cls_lists for x in cl)
    sc = Counter(scope(cl, {0, 1}, {2, 3}) for cl in cls_lists)
    return {"images": len(cls_lists), "instances": {n: c.get(n, 0) for n in NAMES.values()}, "instances_total": sum(c.values()),
            "helmet_to_nohelmet": round(c["Helmet"] / c["NoHelmet"], 2) if c["NoHelmet"] else None,
            "scope": {k: sc.get(k, 0) for k in ("both", "head_only", "torso_only", "background")}}


def arr(recs, k):
    return np.array([r[k] for r in recs], np.uint64)


def leakage(groups):
    """groups: {name: [rec]}. Cross-group links: exact SHA, near std, near loose, mirrored (both flip directions)."""
    names = list(groups)
    out = {}
    for i, A in enumerate(names):
        for B in names[i + 1:]:
            a, b = groups[A], groups[B]
            key = f"{A}__vs__{B}"
            res = {"exact_sha256": [], "near_std": [], "near_loose": [], "mirrored": []}
            sb = defaultdict(list)
            for j, r in enumerate(b):
                sb[r["sha"]].append(j)
            res["exact_sha256"] = [(x["name"], b[j]["name"], 0, 0) for x in a for j in sb.get(x["sha"], [])]
            for lvl, (pt, dt) in LEVELS.items():
                res[lvl] = [(a[x]["name"], b[y]["name"], p, d) for x, y, p, d in pairs(arr(a, "ph"), arr(a, "dh"), arr(b, "ph"), arr(b, "dh"), pt, dt)]
            m = {(a[x]["name"], b[y]["name"], p, d) for x, y, p, d in pairs(arr(a, "fph"), arr(a, "fdh"), arr(b, "ph"), arr(b, "dh"), 8, 12)}
            m |= {(a[y]["name"], b[x]["name"], p, d) for x, y, p, d in pairs(arr(b, "fph"), arr(b, "fdh"), arr(a, "ph"), arr(a, "dh"), 8, 12)}
            res["mirrored"] = sorted(m)
            out[key] = res
    return out


def sequences(groups):
    """Same rule as audit_m6_3: consecutive numeric stems (+1..+3), same size, pHash<=16; report sequences spanning groups.
    Applied to our project images only (V9 numbering is a different namespace)."""
    recs = [(g, r) for g, rs in groups.items() for r in rs if r["src"].isdigit()]
    num = {int(r["src"]): k for k, (g, r) in enumerate(recs)}
    parent = list(range(len(recs)))

    def f(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]; x = parent[x]
        return x
    for n, i in num.items():
        for k in (1, 2, 3):
            j = num.get(n + k)
            if j is None:
                continue
            a, b = recs[i][1], recs[j][1]
            if (a["w"], a["h"]) == (b["w"], b["h"]) and int(ham(np.array([a["ph"]], np.uint64), np.array([b["ph"]], np.uint64))[0, 0]) <= 16:
                parent[f(i)] = f(j)
    seqs = defaultdict(list)
    for i in range(len(recs)):
        seqs[f(i)].append(i)
    return [{"range": f"{recs[g[0]][1]['src']}-{recs[g[-1]][1]['src']}", "by_group": dict(Counter(recs[i][0] for i in g))}
            for g in (sorted(v, key=lambda i: int(recs[i][1]["src"])) for v in seqs.values() if len(v) >= 3)
            if len({recs[i][0] for i in g}) > 1]


def leak_summary(lk):
    return {k: {lvl: len(v) for lvl, v in res.items()} for k, res in lk.items()}


def write_csv(path, header, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(header); w.writerows(rows)


def tree_hash(root):
    """Exactly the audit_m6_3 manifest formula (absolute posix path | size | mtime_ns | sha256)."""
    h, n = hashlib.sha256(), 0
    for p in sorted(x for x in root.rglob("*") if x.is_file()):
        st = p.stat(); h.update(f"{p.as_posix()}|{st.st_size}|{st.st_mtime_ns}|{sha(p)}\n".encode()); n += 1
    return n, h.hexdigest()


# =========================================================================================== PLAN
if MODE == "plan":
    assert not PLAN.exists(), "plan already exists"
    for p in (AUD / "holdout_leakage_candidates.csv", AUD / "v9_proposed_exclusions.csv", AUD / "v9_collage_candidates.csv", AUD / "mirror_family.json"):
        assert p.exists(), p
    audit_inputs = {p.name: sha(p) for p in AUD.glob("*.csv")} | {"mirror_family.json": sha(AUD / "mirror_family.json")}
    probs = defaultdict(list)
    ours = {sp: load_dir(DS / sp, 4, ({0, 1}, {2, 3}), probs, f"ours_{sp}") for sp in ("train", "valid", "test")}
    log("ours decoded", {k: len(v) for k, v in ours.items()})
    assert [len(ours[s]) for s in ("train", "valid", "test")] == [1600, 343, 343]

    # ---- holdout cleanup (P2): evidence list from the M6.3 audit
    ev = list(csv.DictReader(open(AUD / "holdout_leakage_candidates.csv", encoding="utf-8")))
    valid_leak = {r["holdout_image"] for r in ev if r["holdout_split"] == "valid"}
    test_leak = {r["holdout_image"] for r in ev if r["holdout_split"] == "test"}
    test_clean_leak = {n for n in test_leak if stem_of(n) not in LEAKED}
    mirrored7 = set(json.loads((AUD / "mirror_family.json").read_text(encoding="utf-8"))["test_clean_images_with_mirrored_cross_split_evidence"])
    assert len(valid_leak) == 17 and len(test_leak) == 13 and test_clean_leak == mirrored7 and len(mirrored7) == 7
    valid_v2 = [r for r in ours["valid"] if r["name"] not in valid_leak]
    rooftop = [r for r in ours["test"] if r["src"] in LEAKED]
    test_v2 = [r for r in ours["test"] if r["src"] not in LEAKED and r["name"] not in mirrored7]
    moved = [r for r in ours["valid"] if r["name"] in valid_leak]                       # plan step 2: train-only material
    assert len(valid_v2) == 326 and len(test_v2) == 327 and len(rooftop) == 9 and len(moved) == 17

    # ---- V9 (P3, P4): audit exclusion lists, counts asserted
    v9 = {sp: load_dir(V9 / sp, 5, ({0, 1}, {2, 4}), probs, f"v9_{sp}") for sp in ("train", "valid", "test")}
    log("v9 decoded", {k: len(v) for k, v in v9.items()})
    ex = {(r["v9_split"], r["v9_image"]): r for r in csv.DictReader(open(AUD / "v9_proposed_exclusions.csv", encoding="utf-8"))}
    col = {(r["v9_split"], r["v9_image"]) for r in csv.DictReader(open(AUD / "v9_collage_candidates.csv", encoding="utf-8"))}
    rc = Counter(r["reason"] for r in ex.values())
    assert rc == {"overlaps_our_valid_or_test_group": 30, "duplicate_of_our_train": 86} and len(col) == 230 and not (set(ex) & col)
    v9all = [(sp, r) for sp in v9 for r in v9[sp]]
    assert len(v9all) == 6491 and set(ex) | col <= {(sp, r["name"]) for sp, r in v9all}
    v9keep = [(sp, r) for sp, r in v9all if (sp, r["name"]) not in ex and (sp, r["name"]) not in col]
    assert len(v9keep) == 6145
    for sp, r in v9keep:
        r["dest"] = f"v9-{sp}__{r['name']}"
        r["cls_remapped"] = [V9_TO_OURS[c] for c in r["cls"] if c in V9_TO_OURS]
        r["person_dropped"] = sum(1 for c in r["cls"] if c == 3)
    v9C = [(sp, r) for sp, r in v9keep if scope(r["cls_remapped"], {0, 1}, {2, 3}) == "both"]

    # ---- destination names must be unique
    for r in ours["train"] + moved + valid_v2 + test_v2:
        r["dest"] = r["name"]
    train_dest = [r["dest"] for r in ours["train"] + moved] + [r["dest"] for _, r in v9keep]
    assert len(train_dest) == len(set(train_dest)), "name collision in train/"

    # ---- options (P5): shared holdouts
    our_train = ours["train"] + moved
    opt = {"A": our_train, "B": our_train + [r for _, r in v9keep], "C": our_train + [r for _, r in v9C]}
    cls_of = lambda r: r.get("cls_remapped", r["cls"])
    plan_counts = {f"train_{k}": counts([cls_of(r) for r in v]) for k, v in opt.items()}
    plan_counts["valid_v2"] = counts([r["cls"] for r in valid_v2]); plan_counts["test_clean_v2"] = counts([r["cls"] for r in test_v2])
    plan_counts["v9_keep"] = counts([r["cls_remapped"] for _, r in v9keep]); plan_counts["v9_option_C_subset"] = counts([r["cls_remapped"] for _, r in v9C])
    plan_counts["moved_valid_to_train"] = counts([r["cls"] for r in moved])

    # ---- leakage check on the PLANNED splits (B is the superset of every train option)
    lk = leakage({"train_B": opt["B"], "valid_v2": valid_v2, "test_clean_v2": test_v2})
    seq = sequences({"train": our_train, "valid_v2": valid_v2, "test_clean_v2": test_v2})
    log("planned leakage", json.dumps(leak_summary(lk)), "sequences", seq)

    PLAN.mkdir(parents=True)
    rows = []
    for r in ours["train"]:
        rows.append(["train", "ours_train", r["path"].relative_to(PROJECT).as_posix(), r["label"].relative_to(PROJECT).as_posix(), r["dest"], "copy", "A;B;C"])
    for r in moved:
        rows.append(["train", "ours_valid_moved_to_train", r["path"].relative_to(PROJECT).as_posix(), r["label"].relative_to(PROJECT).as_posix(), r["dest"], "copy", "A;B;C"])
    cset = {id(r) for _, r in v9C}
    for sp, r in v9keep:
        rows.append(["train", f"v9_{sp}", r["path"].relative_to(PROJECT).as_posix(), r["label"].relative_to(PROJECT).as_posix() if r["label"] else "",
                     r["dest"], "remap_v9", "B;C" if id(r) in cset else "B"])
    for r in valid_v2:
        rows.append(["valid", "ours_valid", r["path"].relative_to(PROJECT).as_posix(), r["label"].relative_to(PROJECT).as_posix(), r["dest"], "copy", "holdout"])
    for r in test_v2:
        rows.append(["test_clean_v2", "ours_test", r["path"].relative_to(PROJECT).as_posix(), r["label"].relative_to(PROJECT).as_posix(), r["dest"], "copy", "holdout"])
    write_csv(PLAN / "planned_files.csv", ["dest_split", "source", "src_image", "src_label", "dest_name", "label_mode", "options"], rows)
    excl = []
    evs = defaultdict(list)
    for r in ev:
        evs[r["holdout_image"]].append(f"{r['evidence']}:{r['other_split']}:{r['other_image_or_range']}")
    for r in moved:
        excl.append(["ours_valid", r["name"], "valid_leakage_evidence_moved_to_train", ";".join(sorted(set(evs[r["name"]])))])
    for r in ours["test"]:
        if r["src"] in LEAKED:
            excl.append(["ours_test", r["name"], "rooftop_leaked_frame_not_in_test_clean_unused", ";".join(sorted(set(evs.get(r["name"], []))))])
        elif r["name"] in mirrored7:
            excl.append(["ours_test", r["name"], "mirrored_twin_in_other_split_removed_unused", ";".join(sorted(set(evs[r["name"]])))])
    for (sp, n), r in sorted(ex.items()):
        excl.append([f"v9_{sp}", n, r["reason"], r["evidence"]])
    for sp, n in sorted(col):
        excl.append([f"v9_{sp}", n, "collage_or_cutout_r_family_P4", ""])
    write_csv(PLAN / "planned_exclusions.csv", ["source", "image", "reason", "evidence"], excl)
    lrows = [[k, lvl, a, b, p, d] for k, res in lk.items() for lvl, v in res.items() for a, b, p, d in v]
    write_csv(PLAN / "planned_residual_leakage.csv", ["split_pair", "evidence", "image_a", "image_b", "phash", "dhash"], lrows)
    (PLAN / "plan.json").write_text(json.dumps({
        "audit_inputs_sha256": audit_inputs, "counts": plan_counts, "leakage": leak_summary(lk), "sequences_spanning_splits": seq,
        "source_label_warnings": {k: len(v) for k, v in probs.items()}, "source_label_warning_examples": {k: v[:10] for k, v in probs.items()},
        "exclusions_by_reason": dict(Counter(r[2] for r in excl)),
        "v9_person_boxes_dropped": sum(r["person_dropped"] for _, r in v9keep), "seconds": round(time.time() - t0, 1)}, indent=1), encoding="utf-8")
    log("plan written", PLAN)

# =========================================================================================== BUILD
elif MODE == "build":
    assert (PLAN / "planned_files.csv").exists() and not DST.exists(), "plan missing or destination already exists"
    plan_sha = sha(PLAN / "planned_files.csv")
    rows = list(csv.DictReader(open(PLAN / "planned_files.csv", encoding="utf-8")))
    for sp in ("train", "valid", "test_clean_v2"):
        (DST / sp / "images").mkdir(parents=True); (DST / sp / "labels").mkdir(parents=True)
    (DST / "lists").mkdir(); (DST / "manifests").mkdir()
    man = []
    for i, r in enumerate(rows):
        si, sl = PROJECT / r["src_image"], (PROJECT / r["src_label"]) if r["src_label"] else None
        di = DST / r["dest_split"] / "images" / r["dest_name"]
        dl = DST / r["dest_split"] / "labels" / (Path(r["dest_name"]).stem + ".txt")
        assert not di.exists() and not dl.exists()
        s_img = sha(si)
        shutil.copy2(si, di)
        d_img = sha(di); assert d_img == s_img, di
        if r["label_mode"] == "copy":
            s_lab = sha(sl); shutil.copy2(sl, dl); d_lab = sha(dl); assert d_lab == s_lab, dl
            dropped = 0
        else:
            s_lab = sha(sl) if sl else ""
            src_lines = sl.read_text(encoding="utf-8").splitlines() if sl else []
            new, dropped = [], 0
            for line in src_lines:
                f = line.split(maxsplit=1)
                if not f:
                    continue
                c = int(f[0])
                if c == 3:
                    dropped += 1; continue
                new.append(f"{V9_TO_OURS[c]} {f[1]}")
            dl.write_bytes(("\n".join(new) + ("\n" if new else "")).encode("utf-8"))
            d_lab = sha(dl)
        man.append([r["dest_split"], r["options"], r["source"], di.relative_to(PROJECT).as_posix(), r["src_image"], s_img, d_img,
                    dl.relative_to(PROJECT).as_posix(), r["src_label"], s_lab, d_lab, r["label_mode"], dropped])
        if (i + 1) % 2000 == 0:
            log("copied", i + 1, "/", len(rows))
    write_csv(DST / "manifests/files_sha256.csv",
              ["dest_split", "options", "source", "dest_image", "src_image", "src_image_sha256", "dest_image_sha256",
               "dest_label", "src_label", "src_label_sha256", "dest_label_sha256", "label_mode", "person_rows_dropped"], man)
    shutil.copy2(PLAN / "planned_exclusions.csv", DST / "manifests/exclusions.csv")
    for k in "ABC":
        lst = [(DST / "train/images" / r["dest_name"]).as_posix() for r in rows if r["dest_split"] == "train" and k in r["options"].split(";")]
        (DST / "lists" / f"train_{k}.txt").write_text("\n".join(lst) + "\n", encoding="utf-8")
        (DST / f"data_{k}.yaml").write_text(
            f"# M6.3 derived dataset ppe_m6_v1, training option {k}. Generated by {Path(__file__).name}; do not hand-edit.\n"
            f"# test_clean_v2 is FROZEN: final comparison only, never for epoch or threshold selection.\n"
            f"path: {DST.as_posix()}\ntrain: {(DST / 'lists' / f'train_{k}.txt').as_posix()}\n"
            f"val: {(DST / 'valid/images').as_posix()}\ntest: {(DST / 'test_clean_v2/images').as_posix()}\n\n"
            f"nc: 4\nnames:\n  0: Helmet\n  1: NoHelmet\n  2: NoVest\n  3: Vest\n", encoding="utf-8")
    (DST / "README.md").write_text(
        "# ppe_m6_v1 (derived, training-ready copy; M6.3)\n\n"
        "Built from dataset/processed/PPE (train/valid/test, never train_balanced) and the Roboflow V9 extraction.\n"
        f"Build record: {OUT.relative_to(PROJECT).as_posix()}/M6_3_BUILD_REPORT.md\n\n"
        "- `train/` holds every training image; options A/B/C are the lists in `lists/` (see data_A/B/C.yaml).\n"
        "- `valid/` = valid_v2 (326): epoch and threshold selection.\n"
        "- `test_clean_v2/` (327) is FROZEN: final comparison only.\n"
        "- V9 labels remapped (0->0, 1->1, 2->2, 4->3), person rows dropped. V9 vest labels include unworn vests and hi-vis "
        "jackets (known label noise, decision P7).\n"
        "- Ultralytics will create `*.cache` files here on first use; one shared train/labels.cache is rewritten when switching options.\n"
        "- Do not edit files here; rebuild with the script instead.\n", encoding="utf-8")
    (OUT / "build_record.json").write_text(json.dumps({"plan_planned_files_sha256": plan_sha, "files_copied": len(rows),
                                                       "seconds": round(time.time() - t0, 1)}, indent=1), encoding="utf-8")
    log("build done", len(rows), "image/label pairs")

# =========================================================================================== VERIFY
else:
    VER = OUT / "verification"
    assert DST.exists() and not VER.exists()
    res = {}
    # 1. manifest: every destination file re-hashed from disk, every source re-hashed
    man = list(csv.DictReader(open(DST / "manifests/files_sha256.csv", encoding="utf-8")))
    bad = []
    for r in man:
        if sha(PROJECT / r["dest_image"]) != r["dest_image_sha256"] or sha(PROJECT / r["src_image"]) != r["src_image_sha256"] \
                or r["src_image_sha256"] != r["dest_image_sha256"]:
            bad.append(("image", r["dest_image"]))
        if sha(PROJECT / r["dest_label"]) != r["dest_label_sha256"] or (r["src_label"] and sha(PROJECT / r["src_label"]) != r["src_label_sha256"]):
            bad.append(("label", r["dest_label"]))
        if r["label_mode"] == "copy" and r["src_label_sha256"] != r["dest_label_sha256"]:
            bad.append(("label_not_byte_identical", r["dest_label"]))
    on_disk = sorted(p.relative_to(PROJECT).as_posix() for sp in ("train", "valid", "test_clean_v2") for p in (DST / sp).rglob("*") if p.is_file())
    in_man = sorted([r["dest_image"] for r in man] + [r["dest_label"] for r in man])
    res["manifest"] = {"rows": len(man), "hash_mismatches": bad, "files_on_disk_match_manifest": on_disk == in_man,
                       "unexpected_files": sorted(set(on_disk) - set(in_man)), "missing_files": sorted(set(in_man) - set(on_disk)),
                       "labels_cache_present": [p.name for p in DST.rglob("*.cache")]}
    log("manifest checked", len(bad), "mismatches")
    # 2. pairing + label validity (re-read from disk)
    probs = defaultdict(list)
    recs = {sp: load_dir(DST / sp, 4, ({0, 1}, {2, 3}), probs, sp) for sp in ("train", "valid", "test_clean_v2")}
    res["pairing_and_labels"] = {"images": {k: len(v) for k, v in recs.items()},
                                 "errors": {k: len(v) for k, v in probs.items() if ":WARN_" not in k},
                                 "warnings": {k: len(v) for k, v in probs.items() if ":WARN_" in k},
                                 "examples": {k: v[:10] for k, v in probs.items()}}
    log("decoded", res["pairing_and_labels"]["images"])
    # 3. option lists + class counts
    byname = {r["name"]: r for r in recs["train"]}
    opt = {}
    for k in "ABC":
        paths = [Path(x) for x in (DST / "lists" / f"train_{k}.txt").read_text(encoding="utf-8").splitlines() if x.strip()]
        assert all(p.parent == DST / "train/images" and p.exists() for p in paths) and len(paths) == len(set(paths))
        opt[k] = [byname[p.name] for p in paths]
    assert {r["name"] for r in opt["A"]} <= {r["name"] for r in opt["C"]} <= {r["name"] for r in opt["B"]} == set(byname)
    res["class_counts"] = {f"train_{k}": counts([r["cls"] for r in v]) for k, v in opt.items()}
    res["class_counts"]["valid_v2"] = counts([r["cls"] for r in recs["valid"]])
    res["class_counts"]["test_clean_v2"] = counts([r["cls"] for r in recs["test_clean_v2"]])
    res["yaml"] = {p.name: p.read_text(encoding="utf-8") for p in sorted(DST.glob("data_*.yaml"))}
    # 4. leakage from disk
    lk = leakage({"train_B": recs["train"], "valid_v2": recs["valid"], "test_clean_v2": recs["test_clean_v2"]})
    ours_train = [r for r in recs["train"] if not r["name"].startswith("v9-")]
    res["leakage"] = leak_summary(lk)
    res["sequences_spanning_splits"] = sequences({"train": ours_train, "valid_v2": recs["valid"], "test_clean_v2": recs["test_clean_v2"]})
    write_csv(VER / "residual_leakage.csv", ["split_pair", "evidence", "image_a", "image_b", "phash", "dhash"],
              [[k, lvl, a, b, p, d] for k, r in lk.items() for lvl, v in r.items() for a, b, p, d in v])
    # 5. V9 remap check: every V9 label = source rows minus class 3, classes mapped, coordinates verbatim
    remap_bad = 0
    for r in man:
        if r["label_mode"] != "remap_v9":
            continue
        src = [l.split(maxsplit=1) for l in (PROJECT / r["src_label"]).read_text(encoding="utf-8").splitlines() if l.split()] if r["src_label"] else []
        dst = [l.split(maxsplit=1) for l in (PROJECT / r["dest_label"]).read_text(encoding="utf-8").splitlines() if l.split()]
        exp = [[str(V9_TO_OURS[int(c)]), rest] for c, rest in src if int(c) != 3]
        remap_bad += exp != dst
    res["v9_remap_check"] = {"labels_checked": sum(r["label_mode"] == "remap_v9" for r in man), "mismatches": remap_bad,
                             "person_rows_dropped": sum(int(r["person_rows_dropped"]) for r in man)}
    # 6. originals unchanged
    n, h = tree_hash(DS)
    res["original_dataset_tree"] = {"files": n, "sha256": h, "identical_to_m6_3": (n, h) == (8179, "072ca68f038a70070862a8c71f05cc32e904a5cfcfa45252808ca559702c057b")}
    res["seconds"] = round(time.time() - t0, 1)
    (VER / "verification.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    log(json.dumps({k: res[k] for k in ("leakage", "sequences_spanning_splits", "v9_remap_check", "original_dataset_tree")}))
    log("pairing", json.dumps(res["pairing_and_labels"]["errors"]), "warnings", json.dumps(res["pairing_and_labels"]["warnings"]))
    log("manifest", json.dumps({k: v for k, v in res["manifest"].items() if k != "hash_mismatches"}), "mismatches", len(bad))
