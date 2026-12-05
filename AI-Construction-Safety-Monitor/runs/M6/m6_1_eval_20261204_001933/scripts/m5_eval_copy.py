"""M5 Phase 1 baseline evaluation of best.pt (offline, read-only with respect to project data).

Modes
  validate  : synthetic metric tests + reproduction of the saved valid-split evaluation. Writes nothing.
  evaluate  : full test-full / test-clean evaluation. Creates ONLY the new --out directory (must not exist).

Design
  * Images are decoded with cv2 and passed as arrays (PIL.Image.open is never called).
  * One forward pass per image. The raw head output is post-processed twice, offline, from the same tensor:
      - "val"  NMS: conf 0.001, IoU 0.7, multi_label=True  (identical to Ultralytics DetectionValidator) -> mAP
      - "prod" NMS: conf 0.001, IoU 0.7, multi_label=False (identical to the production predict call)  -> thresholds,
        confusion matrix, error examples. Each threshold t keeps predictions with conf > t (NMS uses '>').
  * Matching: Ultralytics DetectionValidator.match_predictions (greedy, class-aware, descending confidence, 10 IoU
    thresholds 0.50:0.05:0.95). AP: ultralytics.utils.metrics.ap_per_class (101-point COCO interpolation).
  * No Ultralytics validator / dataloader is used, so no labels.cache is read or written.
"""
import argparse, csv, hashlib, json, os, re, shutil, sys, time
from collections import Counter, defaultdict
from pathlib import Path
from types import SimpleNamespace

os.environ["YOLO_AUTOINSTALL"] = "false"
import cv2
import numpy as np
import torch
from ultralytics import YOLO
from ultralytics.models.yolo.detect.val import DetectionValidator
from ultralytics.utils import nms, ops
from ultralytics.utils.metrics import ConfusionMatrix, ap_per_class, box_iou

NAMES = {0: "Helmet", 1: "NoHelmet", 2: "NoVest", 3: "Vest"}
IOUV = torch.linspace(0.5, 0.95, 10)
THRESHOLDS = [0.10, 0.15, 0.20, 0.25, 0.30, 0.35, 0.40, 0.50]
OPERATING_CONF = 0.25          # production ppe_confidence (read-only reference, not changed)
NMS_CONF, NMS_IOU, IMGSZ, MAX_DET = 0.001, 0.7, 320, 300
LEAKED = ["00679", "00699", "00702", "00706", "00717", "00719", "00721", "00731", "00738"]
STEM_RE = re.compile(r"^(.*?)_(jpg|jpeg|png)\.rf\.", re.I)
_STUB = SimpleNamespace(iouv=IOUV)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def tree_manifest(paths):
    """Hash of (relative name, size, mtime_ns, sha256) for every file under the given dirs/files."""
    h, n = hashlib.sha256(), 0
    for root in paths:
        root = Path(root)
        files = [root] if root.is_file() else sorted(p for p in root.rglob("*") if p.is_file())
        for p in files:
            st = p.stat()
            h.update(f"{p.as_posix()}|{st.st_size}|{st.st_mtime_ns}|{sha256(p)}\n".encode())
            n += 1
    return {"files": n, "sha256": h.hexdigest()}


def stem_of(name):
    m = STEM_RE.match(name)
    return m.group(1) if m else Path(name).stem


# ----------------------------------------------------------------------------------------- matching / metrics
def match(pred_boxes, pred_cls, gt_boxes, gt_cls):
    """(N,10) bool correct matrix. Predictions MUST already be sorted by descending confidence."""
    n = len(pred_cls)
    if n == 0 or len(gt_cls) == 0:
        return np.zeros((n, len(IOUV)), dtype=bool)
    iou = box_iou(torch.as_tensor(gt_boxes, dtype=torch.float32), torch.as_tensor(pred_boxes, dtype=torch.float32))
    return DetectionValidator.match_predictions(
        _STUB, torch.as_tensor(pred_cls, dtype=torch.float32), torch.as_tensor(gt_cls, dtype=torch.float32), iou
    ).numpy()


def sort_desc(d):
    o = np.argsort(-d["conf"], kind="stable")
    return {k: v[o] for k, v in d.items()}


def map_metrics(records, key="val"):
    """Ultralytics-compatible mAP over a list of per-image records."""
    tps, confs, pcls, tcls = [], [], [], []
    for r in records:
        p = sort_desc(r[key])
        tps.append(match(p["boxes"], p["cls"], r["gt_boxes"], r["gt_cls"]))
        confs.append(p["conf"]); pcls.append(p["cls"]); tcls.append(r["gt_cls"])
    tp, conf, pc, tc = (np.concatenate(x) for x in (tps, confs, pcls, tcls))
    if tp.ndim == 1:
        tp = tp.reshape(0, len(IOUV))
    _, _, p, r, f1, ap, uc, *_ = ap_per_class(tp, conf, pc, tc, names=NAMES)
    out = {"aggregate": {"precision_at_max_mean_f1": float(p.mean()), "recall_at_max_mean_f1": float(r.mean()),
                         "map50": float(ap[:, 0].mean()), "map50_95": float(ap.mean()),
                         "images": len(records), "instances": int(len(tc)), "predictions": int(len(conf))},
           "per_class": {}}
    for i, c in enumerate(uc):
        out["per_class"][NAMES[int(c)]] = {
            "instances": int((tc == c).sum()), "precision_at_max_mean_f1": float(p[i]),
            "recall_at_max_mean_f1": float(r[i]), "f1_at_max_mean_f1": float(f1[i]),
            "ap50": float(ap[i, 0]), "ap75": float(ap[i, 5]), "ap50_95": float(ap[i].mean())}
    return out


def threshold_counts(records, t, key="prod"):
    """Per-class TP/FP/FN at conf > t, class-aware greedy matching at IoU 0.50 (column 0 of match())."""
    tp, fp, fn = Counter(), Counter(), Counter()
    for r in records:
        p = sort_desc(r[key])
        keep = p["conf"] > t
        boxes, cls = p["boxes"][keep], p["cls"][keep]
        correct = match(boxes, cls, r["gt_boxes"], r["gt_cls"])[:, 0] if len(cls) else np.zeros(0, bool)
        for c, ok in zip(cls.astype(int), correct):
            (tp if ok else fp)[c] += 1
        for c in r["gt_cls"].astype(int):
            fn[c] += 1
    for c in tp:
        fn[c] -= tp[c]
    rows = {}
    for c, name in NAMES.items():
        P = tp[c] / (tp[c] + fp[c]) if tp[c] + fp[c] else 0.0
        R = tp[c] / (tp[c] + fn[c]) if tp[c] + fn[c] else 0.0
        F = 2 * P * R / (P + R) if P + R else 0.0
        rows[name] = dict(tp=tp[c], fp=fp[c], fn=fn[c], precision=P, recall=R, f1=F)
    T, Fp, Fn = sum(tp.values()), sum(fp.values()), sum(fn.values())
    P = T / (T + Fp) if T + Fp else 0.0
    R = T / (T + Fn) if T + Fn else 0.0
    rows["ALL(micro)"] = dict(tp=T, fp=Fp, fn=Fn, precision=P, recall=R, f1=2 * P * R / (P + R) if P + R else 0.0)
    return rows


# ----------------------------------------------------------------------------------------- data / inference
def load_split(split_dir, names=None):
    split_dir = Path(split_dir)
    files = sorted(p for p in (split_dir / "images").iterdir() if p.is_file())
    if names is not None:
        files = [p for p in files if p.name in names]
    return files


def read_gt(label_path, w, h):
    cls, boxes = [], []
    for line in Path(label_path).read_text().splitlines():
        f = line.split()
        if not f:
            continue
        c, x, y, bw, bh = int(f[0]), *map(float, f[1:5])
        cls.append(c)
        boxes.append([(x - bw / 2) * w, (y - bh / 2) * h, (x + bw / 2) * w, (y + bh / 2) * h])
    return np.array(cls, dtype=np.float32), np.array(boxes, dtype=np.float32).reshape(-1, 4)


class DualNMS:
    """Captures the raw head output inside the standard predictor and applies validator-style NMS to the same tensor."""

    def __init__(self, model):
        self.model, self.captured = model, None

    def install(self, warm_img):
        self.model.predict(source=warm_img, imgsz=IMGSZ, conf=NMS_CONF, iou=NMS_IOU, max_det=MAX_DET,
                           device="cpu", verbose=False, save=False)
        pred = self.model.predictor
        original = pred.postprocess

        def postprocess(preds, img, orig_imgs, **kw):
            raw = preds[0] if isinstance(preds, (list, tuple)) else preds
            out = nms.non_max_suppression(raw.clone(), NMS_CONF, NMS_IOU, None, False, multi_label=True,
                                          max_det=MAX_DET, nc=0, end2end=False)[0]
            boxes = ops.scale_boxes(img.shape[2:], out[:, :4].clone(), orig_imgs[0].shape)
            self.captured = {"boxes": boxes.numpy().astype(np.float32), "conf": out[:, 4].numpy().astype(np.float32),
                             "cls": out[:, 5].numpy().astype(np.float32)}
            return original(preds, img, orig_imgs, **kw)

        pred.postprocess = postprocess

    def __call__(self, img):
        res = self.model.predict(source=img, imgsz=IMGSZ, conf=NMS_CONF, iou=NMS_IOU, max_det=MAX_DET,
                                 device="cpu", verbose=False, save=False)[0]
        b = res.boxes
        prod = {"boxes": b.xyxy.numpy().astype(np.float32), "conf": b.conf.numpy().astype(np.float32),
                "cls": b.cls.numpy().astype(np.float32)}
        return self.captured, prod


def run_inference(model_path, split_dir, files, log_every=50):
    model = YOLO(str(model_path))
    dual, records, t0 = DualNMS(model), [], time.time()
    for i, p in enumerate(files):
        img = cv2.imdecode(np.fromfile(str(p), np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            raise RuntimeError(f"undecodable image {p}")
        if i == 0:
            dual.install(img)
        val, prod = dual(img)
        h, w = img.shape[:2]
        gc, gb = read_gt(Path(split_dir) / "labels" / (p.stem + ".txt"), w, h)
        records.append({"name": p.name, "stem": stem_of(p.name), "w": w, "h": h, "gt_cls": gc, "gt_boxes": gb,
                        "val": val, "prod": prod})
        if (i + 1) % log_every == 0:
            print(f"  inference {i + 1}/{len(files)}  {time.time() - t0:.1f}s", flush=True)
    return records, time.time() - t0


# ----------------------------------------------------------------------------------------- validation
def synthetic_tests():
    res = []

    def check(name, cond, detail=""):
        res.append((name, bool(cond), detail))
        print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))

    def rec(gtb, gtc, pb, pc, pcf):
        a = lambda x, s=(-1, 4): np.array(x, dtype=np.float32).reshape(s)
        d = {"boxes": a(pb), "conf": np.array(pcf, np.float32), "cls": np.array(pc, np.float32)}
        return {"gt_boxes": a(gtb), "gt_cls": np.array(gtc, np.float32), "val": d, "prod": d}

    # Ultralytics compute_ap appends a zero-precision sentinel at recall 1 and integrates 101 points with the
    # trapezoid rule, so a perfect curve scores exactly 0.995 (verified: compute_ap([1],[1]) == 0.995).
    PERFECT = 0.995
    # 1 perfect predictions -> AP 0.995 (Ultralytics ceiling) at every IoU
    r = rec([[0, 0, 100, 100], [200, 200, 300, 300]], [0, 1], [[0, 0, 100, 100], [200, 200, 300, 300]], [0, 1], [0.9, 0.8])
    m = map_metrics([r])
    check("perfect -> mAP50=mAP50-95=0.995 (Ultralytics ceiling)", abs(m["aggregate"]["map50"] - PERFECT) < 1e-6 and abs(m["aggregate"]["map50_95"] - PERFECT) < 1e-6,
          f'{m["aggregate"]["map50"]:.4f}/{m["aggregate"]["map50_95"]:.4f}')
    # 2 IoU 0.72 box: correct at 0.50..0.70 (5 thresholds), wrong at 0.75..0.95 -> mAP50-95 = 0.5
    # gt 0..100, pred 0..72 -> IoU = 72/100 = 0.72
    r = rec([[0, 0, 100, 100]], [0], [[0, 0, 100, 72]], [0], [0.9])
    tp = match(r["val"]["boxes"], r["val"]["cls"], r["gt_boxes"], r["gt_cls"])
    check("IoU 0.72 -> correct at thresholds 0.50..0.70 only", tp[0].tolist() == [True] * 5 + [False] * 5, str(tp[0].astype(int).tolist()))
    m = map_metrics([r])
    check("IoU 0.72 -> mAP50=0.995, mAP50-95=0.995*5/10", abs(m["aggregate"]["map50"] - PERFECT) < 1e-6 and abs(m["aggregate"]["map50_95"] - PERFECT * 0.5) < 1e-6,
          f'{m["aggregate"]["map50"]:.4f}/{m["aggregate"]["map50_95"]:.4f}')
    # 3 wrong class never matches
    r = rec([[0, 0, 100, 100]], [0], [[0, 0, 100, 100]], [1], [0.9])
    check("wrong class -> no TP", not match(r["val"]["boxes"], r["val"]["cls"], r["gt_boxes"], r["gt_cls"]).any())
    # 4 confidence ordering: high-conf FP ranked above TP lowers AP; input order must not matter
    gt = [[0, 0, 100, 100]]
    a = rec(gt, [0], [[500, 500, 600, 600], [0, 0, 100, 100]], [0, 0], [0.9, 0.5])
    b = rec(gt, [0], [[0, 0, 100, 100], [500, 500, 600, 600]], [0, 0], [0.5, 0.9])   # same set, shuffled input order
    c = rec(gt, [0], [[500, 500, 600, 600], [0, 0, 100, 100]], [0, 0], [0.5, 0.9])   # TP ranked first
    ma, mb, mc = (map_metrics([x])["aggregate"]["map50"] for x in (a, b, c))
    check("high-conf FP before TP lowers AP50 (<0.995)", ma < PERFECT - 1e-3, f"{ma:.4f}")
    check("input order invariant (sorted internally)", abs(ma - mb) < 1e-9, f"{ma:.4f} vs {mb:.4f}")
    check("TP ranked first -> AP50 = 0.995", abs(mc - PERFECT) < 1e-6, f"{mc:.4f}")
    # 5 greedy matching by confidence: two preds on one GT -> the higher-confidence one is the TP, other is FP
    r = rec(gt, [0], [[0, 0, 100, 95], [0, 0, 100, 100]], [0, 0], [0.4, 0.8])
    p = sort_desc(r["val"])
    tp = match(p["boxes"], p["cls"], r["gt_boxes"], r["gt_cls"])
    check("duplicate: highest-confidence pred matched, duplicate FP", p["conf"][0] == np.float32(0.8) and tp[0, 0] and not tp[1, 0])
    # 6 matching uses best unclaimed GT per threshold: pred near GT A (IoU .6) and GT B (IoU .9)
    r = rec([[0, 0, 100, 100], [0, 0, 100, 60]], [0, 0], [[0, 0, 100, 60]], [0], [0.9])
    tp = match(r["val"]["boxes"], r["val"]["cls"], r["gt_boxes"], r["gt_cls"])
    check("pred claims best-IoU GT (IoU 1.0) -> correct at all thresholds", tp[0].all())
    # 7 missed GT -> recall < 1, missing predictions -> AP 0 for that class
    r = rec([[0, 0, 100, 100], [300, 300, 400, 400]], [2, 2], [[0, 0, 100, 100]], [2], [0.9])
    m = map_metrics([r])
    check("1 of 2 GTs found -> AP50 = 0.5 (101-pt)", abs(m["per_class"]["NoVest"]["ap50"] - 0.5) < 0.02, f'{m["per_class"]["NoVest"]["ap50"]:.4f}')
    # 8 threshold_counts: conf > t filtering equals matching-all-then-filtering (greedy order property)
    r = rec([[0, 0, 100, 100], [200, 0, 300, 100]], [1, 1], [[0, 0, 100, 100], [200, 0, 300, 100], [0, 0, 100, 98]], [1, 1, 1], [0.3, 0.2, 0.6])
    t = threshold_counts([r], 0.25)["NoHelmet"]
    check("threshold 0.25: tp=1 fp=1 fn=1", (t["tp"], t["fp"], t["fn"]) == (1, 1, 1), str(t))
    t = threshold_counts([r], 0.10)["NoHelmet"]
    check("threshold 0.10: tp=2 fp=1 fn=0", (t["tp"], t["fp"], t["fn"]) == (2, 1, 0), str(t))
    # 9 box_iou orientation (gt rows, pred cols)
    iou = box_iou(torch.tensor([[0, 0, 10, 10.]]), torch.tensor([[0, 0, 10, 5.], [20, 20, 30, 30.]]))
    check("box_iou shape (M,N) and value", tuple(iou.shape) == (1, 2) and abs(float(iou[0, 0]) - 0.5) < 1e-6)
    return res


# ----------------------------------------------------------------------------------------- error analysis
def classify_errors(records, t=OPERATING_CONF):
    """At conf > t: label every FN/FP of every class with a cause."""
    fns, fps = [], []
    for r in records:
        p, v = sort_desc(r["prod"]), r["prod"]
        keep = p["conf"] > t
        boxes, cls, conf = p["boxes"][keep], p["cls"][keep], p["conf"][keep]
        correct = match(boxes, cls, r["gt_boxes"], r["gt_cls"])[:, 0] if len(cls) else np.zeros(0, bool)
        gtb, gtc = r["gt_boxes"], r["gt_cls"]
        iou_all = box_iou(torch.as_tensor(gtb), torch.as_tensor(boxes)).numpy() if len(gtb) and len(boxes) else np.zeros((len(gtb), len(boxes)))
        # which GTs were matched: re-run matching to recover the assignment (greedy, as in match_predictions)
        matched_gt = set()
        claimed = np.zeros(len(gtb), bool)
        for j in range(len(cls)):
            cand = np.where((gtc == cls[j]) & ~claimed, iou_all[:, j] if len(gtb) else 0, 0)
            if len(gtb) and cand.max() >= 0.5:
                k = int(cand.argmax()); claimed[k] = True; matched_gt.add(k)
        assert int(claimed.sum()) == int(correct.sum()), "assignment reconstruction mismatch"
        # all low-confidence predictions (below t) for 'recoverable' check
        low = ~keep
        lb, lc, lf = p["boxes"][low], p["cls"][low], p["conf"][low]
        iou_low = box_iou(torch.as_tensor(gtb), torch.as_tensor(lb)).numpy() if len(gtb) and len(lb) else np.zeros((len(gtb), len(lb)))
        area_img = r["w"] * r["h"]
        for k in range(len(gtb)):
            if k in matched_gt:
                continue
            c = int(gtc[k]); area = float((gtb[k, 2] - gtb[k, 0]) * (gtb[k, 3] - gtb[k, 1])) / area_img
            row = iou_all[k] if len(boxes) else np.zeros(0)
            other = [(float(row[j]), int(cls[j]), float(conf[j])) for j in range(len(cls)) if cls[j] != c and row[j] >= 0.5]
            same_loc = [float(row[j]) for j in range(len(cls)) if cls[j] == c and 0.1 <= row[j] < 0.5]
            lowsame = [float(lf[j]) for j in range(len(lc)) if lc[j] == c and iou_low[k, j] >= 0.5]
            if other:
                cause, info = "wrong_class", NAMES[max(other)[1]]
            elif same_loc:
                cause, info = "poor_localization", f"best IoU {max(same_loc):.2f}"
            elif lowsame:
                cause, info = "below_threshold", f"best conf {max(lowsame):.3f}"
            else:
                cause, info = "missed", ""
            fns.append(dict(image=r["name"], cls=NAMES[c], box=gtb[k].tolist(), area_frac=area, cause=cause, info=info))
        for j in range(len(cls)):
            if correct[j]:
                continue
            c = int(cls[j]); col = iou_all[:, j] if len(gtb) else np.zeros(0)
            if len(gtb) and ((gtc != c) & (col >= 0.5)).any():
                cause, info = "wrong_class", NAMES[int(gtc[np.argmax(np.where(gtc != c, col, 0))])]
            elif len(gtb) and ((gtc == c) & (col >= 0.5)).any():
                cause, info = "duplicate", ""
            elif len(gtb) and ((gtc == c) & (col >= 0.1)).any():
                cause, info = "poor_localization", f"best IoU {float(np.where(gtc == c, col, 0).max()):.2f}"
            else:
                cause, info = "background_or_unlabelled", f"max IoU any GT {float(col.max()) if len(col) else 0:.2f}"
            fps.append(dict(image=r["name"], cls=NAMES[c], box=boxes[j].tolist(), conf=float(conf[j]), cause=cause, info=info))
    return fns, fps


def size_recall(records, t=OPERATING_CONF):
    """Recall at conf > t, IoU 0.5, by class and normalized-area bucket (<1%, 1-5%, >=5%)."""
    found, total = Counter(), Counter()
    for r in records:
        p = sort_desc(r["prod"]); keep = p["conf"] > t
        boxes, cls = p["boxes"][keep], p["cls"][keep]
        gtb, gtc = r["gt_boxes"], r["gt_cls"]
        iou = box_iou(torch.as_tensor(gtb), torch.as_tensor(boxes)).numpy() if len(gtb) and len(boxes) else np.zeros((len(gtb), len(boxes)))
        claimed = np.zeros(len(gtb), bool)
        for j in range(len(cls)):
            cand = np.where((gtc == cls[j]) & ~claimed, iou[:, j] if len(gtb) else 0, 0)
            if len(gtb) and cand.max() >= 0.5:
                claimed[int(cand.argmax())] = True
        for k in range(len(gtb)):
            a = (gtb[k, 2] - gtb[k, 0]) * (gtb[k, 3] - gtb[k, 1]) / (r["w"] * r["h"])
            b = "small_lt1pct" if a < 0.01 else ("medium_1to5pct" if a < 0.05 else "large_ge5pct")
            key = (NAMES[int(gtc[k])], b)
            total[key] += 1; found[key] += int(claimed[k])
    out = defaultdict(dict)
    for (c, b), n in sorted(total.items()):
        out[c][b] = {"instances": n, "found": found[(c, b)], "recall": found[(c, b)] / n}
    return dict(out)


COL = {"Helmet": (21, 128, 61), "NoHelmet": (38, 38, 220), "NoVest": (12, 65, 194), "Vest": (118, 118, 15)}


def draw_example(img_path, r, focus_box, title, out_path, t=OPERATING_CONF):
    img = cv2.imdecode(np.fromfile(str(img_path), np.uint8), cv2.IMREAD_COLOR)
    s = 960 / max(img.shape[:2]) if max(img.shape[:2]) > 960 else 1.0
    if s != 1.0:
        img = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    for b, c in zip(r["gt_boxes"], r["gt_cls"]):
        x1, y1, x2, y2 = (b * s).astype(int)
        cv2.rectangle(img, (x1, y1), (x2, y2), (0, 200, 0), 1)
        cv2.putText(img, "GT " + NAMES[int(c)], (x1, max(10, y1 - 3)), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 200, 0), 1)
    p = r["prod"]
    for b, c, cf in zip(p["boxes"], p["cls"], p["conf"]):
        if cf <= t:
            continue
        x1, y1, x2, y2 = (b * s).astype(int)
        cv2.rectangle(img, (x1, y1), (x2, y2), COL[NAMES[int(c)]], 1)
        cv2.putText(img, f"P {NAMES[int(c)]} {cf:.2f}", (x1, min(img.shape[0] - 3, y2 + 12)), cv2.FONT_HERSHEY_SIMPLEX, 0.4, COL[NAMES[int(c)]], 1)
    x1, y1, x2, y2 = (np.array(focus_box) * s).astype(int)
    cv2.rectangle(img, (x1 - 3, y1 - 3), (x2 + 3, y2 + 3), (0, 255, 255), 2)
    cv2.rectangle(img, (0, 0), (img.shape[1], 22), (0, 0, 0), -1)
    cv2.putText(img, title[:110], (4, 15), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    assert not out_path.exists(), f"refusing to overwrite {out_path}"
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 88])
    out_path.write_bytes(buf.tobytes())


def phash_dhash(path):
    a = cv2.imdecode(np.fromfile(str(path), np.uint8), cv2.IMREAD_GRAYSCALE)
    d = cv2.dct(cv2.resize(a, (32, 32), interpolation=cv2.INTER_AREA).astype(np.float32))[:8, :8].flatten()
    s = cv2.resize(a, (9, 8), interpolation=cv2.INTER_AREA)
    return np.packbits(d > np.median(d[1:])), np.packbits((s[:, 1:] > s[:, :-1]).flatten())


def hamming(A, B):
    return np.unpackbits(np.bitwise_xor(A[:, None, :], B[None, :, :]), axis=2).sum(axis=2)


def to_jsonable(records):
    out = []
    for r in records:
        out.append({"image": r["name"], "w": r["w"], "h": r["h"],
                    "gt": [[int(c), *map(lambda v: round(float(v), 2), b)] for c, b in zip(r["gt_cls"], r["gt_boxes"])],
                    **{k: [[int(c), round(float(f), 5), *map(lambda v: round(float(v), 2), b)]
                           for c, f, b in zip(r[k]["cls"], r[k]["conf"], r[k]["boxes"])] for k in ("val", "prod")}})
    return out


# ----------------------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["validate", "evaluate"])
    ap.add_argument("--project", required=True)
    ap.add_argument("--weights", required=True)
    ap.add_argument("--out")
    a = ap.parse_args()
    project, weights = Path(a.project).resolve(), Path(a.weights).resolve()
    ds = project / "dataset" / "processed" / "PPE"
    sha_before = sha256(weights)
    print("best.pt sha256 before:", sha_before)
    if sha_before != "949868ad6938a30ac1b380c25e0ceb6eebb17ece9fbf0a00953b453143503f23":
        sys.exit("ABORT: checkpoint hash differs from the recorded best.pt")

    if a.mode == "validate":
        res = synthetic_tests()
        if not all(ok for _, ok, _ in res):
            sys.exit("ABORT: synthetic metric tests failed")
        print("\nReproducing saved valid-split evaluation (runs/PPE/step3_evaluation/review_20261118_01/evaluation.json)")
        saved = json.loads((project / "runs/PPE/step3_evaluation/review_20261118_01/evaluation.json").read_text())
        files = load_split(ds / "valid")
        recs, secs = run_inference(weights, ds / "valid", files)
        m = map_metrics(recs, "val")
        mp = map_metrics(recs, "prod")
        print(f"valid: {len(recs)} images, {m['aggregate']['instances']} instances, {secs:.1f}s")
        print(f"  mAP50     mine(val NMS) {m['aggregate']['map50']:.4f}  saved {saved['aggregate']['map50']:.4f}  | prod NMS {mp['aggregate']['map50']:.4f}")
        print(f"  mAP50-95  mine(val NMS) {m['aggregate']['map50_95']:.4f}  saved {saved['aggregate']['map50_95']:.4f}  | prod NMS {mp['aggregate']['map50_95']:.4f}")
        worst = 0
        for pc in saved["per_class"]:
            mine = m["per_class"][pc["class"]]
            d50, d95 = mine["ap50"] - pc["map50"], mine["ap50_95"] - pc["map50_95"]
            worst = max(worst, abs(d50), abs(d95))
            print(f"  {pc['class']:9s} AP50 {mine['ap50']:.4f} vs {pc['map50']:.4f} ({d50:+.4f})  AP50-95 {mine['ap50_95']:.4f} vs {pc['map50_95']:.4f} ({d95:+.4f})"
                  f"  P {mine['precision_at_max_mean_f1']:.3f} vs {pc['precision']:.3f}  R {mine['recall_at_max_mean_f1']:.3f} vs {pc['recall']:.3f}")
        # offline threshold == direct predict at conf 0.25 (production call) on a 25-image subset
        model = YOLO(str(weights)); mism = 0
        for r, p in zip(recs[:25], files[:25]):
            img = cv2.imdecode(np.fromfile(str(p), np.uint8), cv2.IMREAD_COLOR)
            b = model.predict(source=img, imgsz=IMGSZ, conf=OPERATING_CONF, device="cpu", verbose=False, save=False)[0].boxes
            keep = r["prod"]["conf"] > OPERATING_CONF
            A = np.sort(np.round(np.c_[r["prod"]["cls"][keep], r["prod"]["conf"][keep], r["prod"]["boxes"][keep]], 2), axis=0)
            B = np.sort(np.round(np.c_[b.cls.numpy(), b.conf.numpy(), b.xyxy.numpy()], 2), axis=0)
            mism += int(A.shape != B.shape or not np.allclose(A, B, atol=0.02))
        print(f"  offline conf>0.25 filter vs direct production predict(conf=0.25): {mism}/25 images differ")
        agg = max(abs(m['aggregate']['map50'] - saved['aggregate']['map50']), abs(m['aggregate']['map50_95'] - saved['aggregate']['map50_95']))
        print(f"  max |aggregate diff| {agg:.4f}, max |per-class diff| {worst:.4f}")
        print("best.pt sha256 after:", sha256(weights))
        verdict = agg <= 0.01 and worst <= 0.03 and mism == 0 and sha256(weights) == sha_before
        print("VALIDATION", "PASS" if verdict else "FAIL")
        sys.exit(0 if verdict else 2)

    # ------------------------------------------------------------------ evaluate
    out = Path(a.out).resolve()
    assert (project / "runs") in out.parents, "output must be under runs/"
    out.mkdir(parents=True, exist_ok=False)          # refuses an existing folder
    (out / "scripts").mkdir()
    shutil.copy2(__file__, out / "scripts" / "m5_eval.py")
    watch = [ds / "test", ds / "valid", ds / "train", ds / "train_balanced", ds / "data.yaml", ds / "data_balanced.yaml", weights]
    manifest_before = tree_manifest(watch)
    t_start = time.time()

    # audit (in memory) -------------------------------------------------
    audit = {"splits": {}}
    hashes = {}
    for s in ["train", "train_balanced", "valid", "test"]:
        files = load_split(ds / s)
        cls_n, img_n, small_n, bad = Counter(), Counter(), Counter(), 0
        shas = []
        for p in files:
            shas.append(sha256(p))
            img = cv2.imdecode(np.fromfile(str(p), np.uint8), cv2.IMREAD_GRAYSCALE)
            bad += img is None
            rows = [l.split() for l in (ds / s / "labels" / (p.stem + ".txt")).read_text().splitlines() if l.strip()]
            seen = set()
            for f in rows:
                c = int(f[0]); cls_n[NAMES[c]] += 1; seen.add(NAMES[c])
                if float(f[3]) * float(f[4]) < 0.01:
                    small_n[NAMES[c]] += 1
            for c in seen:
                img_n[c] += 1
        hashes[s] = {"names": [p.name for p in files], "sha": shas, "stems": [stem_of(p.name) for p in files],
                     "ph": np.stack([phash_dhash(p)[0] for p in files]), "dh": np.stack([phash_dhash(p)[1] for p in files])}
        audit["splits"][s] = {"images": len(files), "labels": len(list((ds / s / "labels").glob("*.txt"))),
                              "undecodable": int(bad), "instances": dict(cls_n), "images_with_class": dict(img_n),
                              "small_lt1pct_instances": dict(small_n)}
    pairs = {}
    for A_, B_ in [("train", "test"), ("train_balanced", "test"), ("valid", "test"), ("train", "valid"), ("train_balanced", "valid")]:
        A, B = hashes[A_], hashes[B_]
        P, D = hamming(A["ph"], B["ph"]), hamming(A["dh"], B["dh"])
        pairs[f"{A_}_vs_{B_}"] = {"sha256_overlap": len(set(A["sha"]) & set(B["sha"])),
                                  "filename_overlap": len(set(A["names"]) & set(B["names"])),
                                  "roboflow_source_stem_overlap": len(set(A["stems"]) & set(B["stems"])),
                                  **{f"{B_}_images_min_phash_le_{t}": int((P.min(0) <= t).sum()) for t in (5, 8, 10, 12)}}
        if B_ == "test":
            for j in np.where(P.min(0) <= 12)[0]:
                i = int(P[:, j].argmin())
                pairs.setdefault("test_near_duplicate_pairs", []).append(
                    {"test": B["names"][j], "train_split": A_, "train_image": A["names"][i], "phash": int(P[i, j]), "dhash": int(D[i, j])})
    audit["cross_split"] = pairs
    test_names = hashes["test"]["names"]
    leaked = sorted(n for n in test_names if stem_of(n) in LEAKED)
    assert len(leaked) == 9, leaked
    near = sorted({d["test"] for d in pairs.get("test_near_duplicate_pairs", [])} - set(leaked))
    audit["confirmed_leakage"] = {"description": "1280x720 timestamped rooftop video, frames 00678-00739: 44 train, 6 valid, 9 test frames; "
                                                 "test 00721 vs train 00715 visually confirmed (same scene/people, 3 s apart).",
                                  "test_frames_excluded_from_test_clean": leaked}
    audit["potential_near_duplicates_not_excluded"] = near
    audit["prior_test_usage"] = ("runs/detect/runs/PPE/test_evaluation/confusion_matrix.png column totals equal the test split "
                                 "(Helmet 391, NoHelmet 162, NoVest 136, Vest 195): the test split was evaluated before by an "
                                 "unidentified checkpoint (no args.yaml). Recall in that matrix ~97%.")

    # inference ---------------------------------------------------------
    files = load_split(ds / "test")
    recs, secs = run_inference(weights, ds / "test", files)
    clean = [r for r in recs if r["name"] not in leaked]
    sens = [r for r in clean if r["name"] not in near]
    sets = {"test_full": recs, "test_clean": clean, "test_clean_minus_near_duplicates_sensitivity": sens}

    metrics = {"checkpoint": str(weights), "checkpoint_sha256_before": sha_before,
               "settings": {"imgsz": IMGSZ, "device": "cpu", "nms_conf": NMS_CONF, "nms_iou": NMS_IOU, "max_det": MAX_DET,
                            "map_nms": "multi_label=True (Ultralytics validator equivalent)",
                            "operating_point_nms": "multi_label=False (production predict equivalent)",
                            "operating_conf_reference": OPERATING_CONF, "fixed_threshold_match_iou": 0.5,
                            "confusion_matrix": "Ultralytics ConfusionMatrix, conf>0.25, class-agnostic IoU>0.45 (Ultralytics default)"},
               "inference_seconds_test": secs, "sets": {}}
    csv_rows = []
    for name, rs in sets.items():
        m = map_metrics(rs, "val")
        th = {f"{t:.2f}": threshold_counts(rs, t) for t in THRESHOLDS}
        metrics["sets"][name] = {"map": m, "fixed_threshold": th, "recall_by_size_at_0.25": size_recall(rs)}
        for t, rows in th.items():
            for c, v in rows.items():
                csv_rows.append({"set": name, "conf_threshold": t, "class": c, **{k: (round(x, 4) if isinstance(x, float) else x) for k, x in v.items()}})
    fns, fps = classify_errors(recs)
    in_clean = {r["name"] for r in clean}
    summ = lambda L, cl: dict(Counter((e["cls"], e["cause"]) for e in L if e["image"] in cl))
    metrics["error_causes_at_0.25"] = {
        s: {"false_negatives": {f"{k[0]}|{k[1]}": v for k, v in sorted(summ(fns, names).items())},
            "false_positives": {f"{k[0]}|{k[1]}": v for k, v in sorted(summ(fps, names).items())}}
        for s, names in (("test_full", {r["name"] for r in recs}), ("test_clean", in_clean))}

    with open(out / "threshold_analysis.csv", "x", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(csv_rows[0].keys())); w.writeheader(); w.writerows(csv_rows)

    # confusion matrices (Ultralytics) ----------------------------------
    for name, rs, fname in (("test_full", recs, "confusion_matrix.png"), ("test_clean", clean, "confusion_matrix_clean.png")):
        cm = ConfusionMatrix(names=NAMES)
        for r in rs:
            p = r["prod"]
            cm.process_batch({"bboxes": torch.as_tensor(p["boxes"]), "conf": torch.as_tensor(p["conf"]), "cls": torch.as_tensor(p["cls"])},
                             {"bboxes": torch.as_tensor(r["gt_boxes"]), "cls": torch.as_tensor(r["gt_cls"])}, conf=OPERATING_CONF)
        tmp = out / f"_cm_{name}"; tmp.mkdir()
        cm.plot(normalize=False, save_dir=tmp)
        os.replace(tmp / "confusion_matrix.png", out / fname); tmp.rmdir()
        labels = [*NAMES.values(), "background"]
        metrics["sets"][name]["confusion_matrix_at_0.25"] = {"rows_predicted_cols_true": labels, "matrix": cm.matrix.astype(int).tolist()}

    # error examples ------------------------------------------------------
    by_name = {r["name"]: r for r in recs}
    idx_rows, rank = [], Counter()
    plan = [("nohelmet_fn", fns, "NoHelmet", lambda e: -e["area_frac"]), ("novest_fn", fns, "NoVest", lambda e: -e["area_frac"]),
            ("nohelmet_fp", fps, "NoHelmet", lambda e: -e["conf"]), ("novest_fp", fps, "NoVest", lambda e: -e["conf"])]
    for folder, L, c, key in plan:
        cand = sorted([e for e in L if e["cls"] == c], key=key)
        chosen, per_cause = [], Counter()
        for e in cand:                         # up to 4 per cause, max 12 per folder, keep cause diversity
            if per_cause[e["cause"]] < 4 and len(chosen) < 12:
                chosen.append(e); per_cause[e["cause"]] += 1
        for e in chosen:
            rank[folder] += 1
            fn = out / "error_examples" / folder / f"{rank[folder]:02d}_{e['cause']}_{Path(e['image']).stem[:24]}.jpg"
            title = f"{folder.upper()} {e['cls']} cause={e['cause']} {e['info']} " + (f"conf={e['conf']:.2f}" if "conf" in e else f"area={e['area_frac']*100:.2f}%")
            draw_example(ds / "test" / "images" / e["image"], by_name[e["image"]], e["box"], title, fn)
            idx_rows.append({"file": fn.relative_to(out).as_posix(), "image": e["image"], "class": e["cls"], "cause": e["cause"], "info": e["info"],
                             "conf": round(e.get("conf", float("nan")), 3), "area_pct": round(e.get("area_frac", float("nan")) * 100, 3),
                             "in_test_clean": e["image"] in in_clean})
    conf_pairs = sorted([e for e in fps if e["cause"] == "wrong_class"], key=lambda e: -e["conf"])[:10]
    for e in conf_pairs:
        rank["class_confusion"] += 1
        fn = out / "error_examples" / "class_confusion" / f"{rank['class_confusion']:02d}_pred{e['cls']}_true{e['info']}_{Path(e['image']).stem[:20]}.jpg"
        draw_example(ds / "test" / "images" / e["image"], by_name[e["image"]], e["box"], f"PRED {e['cls']} {e['conf']:.2f} on TRUE {e['info']}", fn)
        idx_rows.append({"file": fn.relative_to(out).as_posix(), "image": e["image"], "class": e["cls"], "cause": "wrong_class", "info": e["info"],
                         "conf": round(e["conf"], 3), "area_pct": float("nan"), "in_test_clean": e["image"] in in_clean})
    with open(out / "error_examples" / "index.csv", "x", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(idx_rows[0].keys())); w.writeheader(); w.writerows(idx_rows)
    with open(out / "error_examples" / "all_errors_at_0.25.json", "x", encoding="utf-8") as f:
        json.dump({"false_negatives": fns, "false_positives": fps}, f, indent=1)

    # outputs -------------------------------------------------------------
    with open(out / "predictions_raw.json", "x", encoding="utf-8") as f:
        json.dump({"format": "per image: gt [cls,x1,y1,x2,y2]; val/prod [cls,conf,x1,y1,x2,y2] in original pixels",
                   "images": to_jsonable(recs)}, f)
    sha_after = sha256(weights)
    manifest_after = tree_manifest(watch)
    metrics["checkpoint_sha256_after"] = sha_after
    metrics["read_only_manifest"] = {"watched": [str(p) for p in watch], "before": manifest_before, "after": manifest_after,
                                     "unchanged": manifest_before == manifest_after}
    metrics["total_seconds"] = time.time() - t_start
    audit["checkpoint"] = {"path": str(weights), "sha256": sha_before}
    with open(out / "evaluation_metrics.json", "x", encoding="utf-8") as f:
        json.dump(metrics, f, indent=1)
    with open(out / "dataset_audit.json", "x", encoding="utf-8") as f:
        json.dump(audit, f, indent=1)
    print(json.dumps({k: {"map50": v["map"]["aggregate"]["map50"], "map50_95": v["map"]["aggregate"]["map50_95"],
                          "images": v["map"]["aggregate"]["images"], "instances": v["map"]["aggregate"]["instances"]}
                      for k, v in metrics["sets"].items()}, indent=1))
    print("sha before/after equal:", sha_before == sha_after, "| manifest unchanged:", manifest_before == manifest_after)
    if sha_before != sha_after or manifest_before != manifest_after:
        sys.exit("WARNING: checkpoint or watched dataset files changed during evaluation")


if __name__ == "__main__":
    main()
