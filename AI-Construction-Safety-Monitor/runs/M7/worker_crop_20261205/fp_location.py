"""Where do false positives fall? On a person with at least one labelled PPE box, on a person with no labelled
PPE box at all (possibly unannotated), or outside every detected person. Read-only; no label is changed or added.
Usage: python -B -I fp_location.py <eval.json> <method> [...]"""
import json, sys
from collections import Counter
sys.path.insert(0, __import__("os").path.dirname(__file__))
data = json.load(open(sys.argv[1], encoding="utf-8"))


def iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0])); iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy; u = (a[2]-a[0])*(a[3]-a[1]) + (b[2]-b[0])*(b[3]-b[1]) - inter
    return inter / u if u > 0 else 0.0


def inside(pt, b):
    return b[0] <= pt[0] <= b[2] and b[1] <= pt[1] <= b[3]


for method in sys.argv[2:]:
    c = Counter()
    for r in data["records"]:
        gts, people = r["gts"], r["people"]
        labelled = [any(inside(((g["box"][0]+g["box"][2])/2, (g["box"][1]+g["box"][3])/2), p["box"]) for g in gts) for p in people]
        dets = sorted([d for d in r["dets"][method] if d["s"] >= 0.25], key=lambda d: -d["s"])
        for cls in ("Helmet", "NoHelmet", "Vest", "NoVest"):
            used = set()
            for d in [x for x in dets if x["c"] == cls]:
                best, bi = 0.5, None
                for i, g in enumerate(gts):
                    if g["class_name"] == cls and i not in used and iou(d["b"], g["box"]) >= best:
                        best, bi = iou(d["b"], g["box"]), i
                if bi is not None:
                    used.add(bi); continue
                ctr = ((d["b"][0]+d["b"][2])/2, (d["b"][1]+d["b"][3])/2)
                hosts = [k for k, p in enumerate(people) if inside(ctr, p["box"])]
                near_gt = any(iou(d["b"], g["box"]) >= 0.3 for g in gts)   # overlaps a labelled box (wrong class or poor box)
                where = ("outside_every_person" if not hosts else
                         "on_labelled_person" if any(labelled[k] for k in hosts) else "on_person_without_any_label")
                c[where] += 1
                c[f"{where}:{cls}"] += 1
                c["overlaps_a_labelled_box_iou>=0.3"] += near_gt
                c["total"] += 1
    print(method, json.dumps({k: c[k] for k in sorted(c)}, indent=0))
