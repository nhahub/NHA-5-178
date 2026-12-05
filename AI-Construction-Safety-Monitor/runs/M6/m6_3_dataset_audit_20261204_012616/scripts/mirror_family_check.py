"""M6.3 add-on (read-only): the helmet_jacket_* family and self-mirrored (left/right symmetric) images; test-clean images
implicated by mirrored cross-split evidence. Writes <out>/mirror_family.json and <out>/self_mirrored_images.csv only."""
import csv, json, re, sys
from collections import Counter
from pathlib import Path
import cv2, numpy as np
PROJECT, OUT = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
DS = PROJECT / "dataset/processed/PPE"
assert not (OUT / "mirror_family.json").exists()
POP = np.array([bin(i).count("1") for i in range(256)], np.uint8)
def h(img):
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    d = cv2.dct(cv2.resize(g, (32, 32), interpolation=cv2.INTER_AREA).astype(np.float32))[:8, :8].flatten()
    return np.packbits(d > np.median(d[1:]))
def selfsym(img):
    """symmetry: mean abs diff between left half and mirrored right half, relative to image std"""
    g = cv2.cvtColor(cv2.resize(img, (256, 256)), cv2.COLOR_BGR2GRAY).astype(np.float32)
    return float(np.abs(g[:, :128] - g[:, ::-1][:, :128]).mean() / (g.std() + 1e-6))
LEAKED = {"00679", "00699", "00702", "00706", "00717", "00719", "00721", "00731", "00738"}
rows, fam = [], Counter()
for sp in ("train", "valid", "test"):
    for p in sorted((DS / sp / "images").iterdir()):
        img = cv2.imdecode(np.fromfile(str(p), np.uint8), cv2.IMREAD_COLOR)
        stem = re.split(r"_(?:jpg|jpeg|png)\.rf\.", p.name)[0]
        f = re.sub(r"\d+", "#", stem)
        s = selfsym(img)
        lab = [l.split() for l in (DS / sp / "labels" / (p.stem + ".txt")).read_text().splitlines() if l.strip()]
        xs = [float(l[1]) for l in lab]
        left, right = sum(x < 0.5 for x in xs), sum(x >= 0.5 for x in xs)
        rows.append([sp, p.name, f, round(s, 4), len(lab), left, right, stem not in LEAKED])
        fam[(f, sp)] += 1
sym = [r for r in rows if r[3] < 0.08]
leak = list(csv.DictReader(open(OUT / "holdout_leakage_candidates.csv", encoding="utf-8")))
tc_mirror = sorted({r["holdout_image"] for r in leak if r["holdout_split"] == "test" and r["evidence"] == "mirrored"
                    and re.split(r"_(?:jpg|jpeg|png)\.rf\.", r["holdout_image"])[0] not in LEAKED})
res = {"families_top": {f"{f}|{sp}": n for (f, sp), n in fam.most_common(15)},
       "helmet_jacket_family_by_split": {sp: fam.get(("helmet_jacket_#", sp), 0) for sp in ("train", "valid", "test")},
       "self_mirrored_threshold": "left half vs mirrored right half mean abs diff / std < 0.08",
       "self_mirrored_images_by_split": dict(Counter(r[0] for r in sym)),
       "self_mirrored_by_family": dict(Counter(r[2] for r in sym).most_common(10)),
       "self_mirrored_with_labels_on_one_half_only": sum(1 for r in sym if r[4] and (r[5] == 0 or r[6] == 0)),
       "self_mirrored_with_unequal_left_right_label_counts": sum(1 for r in sym if r[5] != r[6]),
       "test_clean_images_with_mirrored_cross_split_evidence": tc_mirror}
(OUT / "mirror_family.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
with open(OUT / "self_mirrored_images.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f); w.writerow(["split", "image", "family", "symmetry_score", "labels", "labels_left_half", "labels_right_half", "in_test_clean_or_not_test"])
    w.writerows(sorted(sym, key=lambda r: r[3]))
print(json.dumps(res, indent=1))
