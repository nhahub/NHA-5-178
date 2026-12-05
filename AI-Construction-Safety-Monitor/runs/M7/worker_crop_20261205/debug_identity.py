"""Why does a whole-image 'crop' differ from the full-image run on one image? (diagnostic only)"""
import sys, os, json
from pathlib import Path
import cv2
sys.argv = [sys.argv[0], sys.argv[1], "valid", os.devnull, "0"]
project = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(Path(__file__).parent))
exec(open(Path(__file__).parent / "crop_eval.py", encoding="utf-8").read().split("# ------------------------------------------------------------------ run")[0])
images = sorted((project / "dataset/processed/PPE/valid/images").iterdir())[:12]
for path in images:
    img = cv2.imread(str(path)); H, W = img.shape[:2]
    a = ppe_predict(img, LOW_CONF)
    raw = ppe_predict(img[0:H, 0:W], LOW_CONF)
    merged = nms([dict(d, owner=0) for d in raw])
    key = lambda L: sorted((d["class_name"], round(d["confidence"], 5), tuple(round(v, 3) for v in d["box"])) for d in L)
    if key(a) != key(merged):
        print(path.name, "raw crop == A:", key(raw) == key(a), "| after custom NMS:", len(raw), "->", len(merged))
        removed = [d for d in raw if d not in [{k: m[k] for k in ("class_name", "confidence", "box")} for m in merged]]
        print("  removed by custom NMS:", [(d["class_name"], round(d["confidence"], 4)) for d in removed][:5])
        for d in removed[:3]:
            best = max((iou_one(d["box"], m["box"]), m["confidence"]) for m in merged if m["class_name"] == d["class_name"])
            print("  max IoU with a kept same-class box:", round(best[0], 6))
