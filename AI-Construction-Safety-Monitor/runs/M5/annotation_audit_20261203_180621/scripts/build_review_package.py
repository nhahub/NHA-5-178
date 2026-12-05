"""M5 Phase 2 Stage B: build the human-review package (no model inference, read-only on all project data).

Run from anywhere:  python -B -I build_review_package.py <project_dir>
Creates ONLY new files inside runs/M5/annotation_audit_20261203_180621/ and refuses to overwrite anything.
Inputs (read-only): Phase 1 predictions_raw.json / dataset_audit.json, test images and labels, scripts/select_sample.py.
"""
import csv, hashlib, html, json, random, shutil, sys, time
from collections import Counter
from pathlib import Path

PROJECT = Path(sys.argv[1]).resolve()
OUT = PROJECT / "runs/M5/annotation_audit_20261203_180621"
SCRIPTS = OUT / "scripts"
sys.path.insert(0, str(SCRIPTS))
import select_sample as S          # noqa: E402  (deterministic selection, seed 20261203; computed at import)
import cv2                          # noqa: E402
import numpy as np                  # noqa: E402

DS = PROJECT / "dataset/processed/PPE"
TEST = DS / "test"
P1 = PROJECT / "runs/M5/baseline_eval_20261203_174822"
WEIGHTS = (PROJECT / "../runs/detect/runs/PPE/balanced_30_epochs/weights/best.pt").resolve()
NAMES = S.NAMES
NEG = S.NEG
POLICY_VERSION = "v0.2-approved-2026-12-03"
DOUBLE_SEED = 20261205
TEMPLATE_COLS = next(csv.reader(open(OUT / "review_template.csv", encoding="utf-8")))
EXTRA_COLS = ["existing_bbox_wh_px", "model_bbox_wh_px"]          # D4: record object dimensions in pixels
COLS = TEMPLATE_COLS + EXTRA_COLS
COLOR = {"Helmet": (40, 160, 40), "NoHelmet": (40, 40, 220), "NoVest": (0, 120, 255), "Vest": (200, 150, 0)}  # BGR


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def manifest(paths):
    h, n = hashlib.sha256(), 0
    for root in paths:
        root = Path(root)
        files = [root] if root.is_file() else sorted(p for p in root.rglob("*") if p.is_file())
        for p in files:
            st = p.stat()
            h.update(f"{p.as_posix()}|{st.st_size}|{st.st_mtime_ns}|{sha256(p)}\n".encode())
            n += 1
    return {"files": n, "sha256": h.hexdigest()}


def new_file(path):
    path = Path(path)
    if path.exists():
        raise FileExistsError(f"refusing to overwrite {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def fmt_box(b):
    return "[" + ",".join(f"{v:.1f}" for v in b) + "]"


def wh(b):
    return f"{b[2] - b[0]:.0f}x{b[3] - b[1]:.0f}"


def read_labels(name, w, h):
    rows = []
    for line in (TEST / "labels" / (Path(name).stem + ".txt")).read_text().splitlines():
        f = line.split()
        if f:
            c, x, y, bw, bh = int(f[0]), *map(float, f[1:5])
            rows.append([c, (x - bw / 2) * w, (y - bh / 2) * h, (x + bw / 2) * w, (y + bh / 2) * h])
    return rows


def dashed_rect(img, p1, p2, color, th, dash):
    (x1, y1), (x2, y2) = p1, p2
    for a, b in (((x1, y1), (x2, y1)), ((x2, y1), (x2, y2)), ((x2, y2), (x1, y2)), ((x1, y2), (x1, y1))):
        length = int(np.hypot(b[0] - a[0], b[1] - a[1]))
        for s in range(0, max(length, 1), dash * 2):
            e = min(s + dash, length)
            pa = (int(a[0] + (b[0] - a[0]) * s / max(length, 1)), int(a[1] + (b[1] - a[1]) * s / max(length, 1)))
            pb = (int(a[0] + (b[0] - a[0]) * e / max(length, 1)), int(a[1] + (b[1] - a[1]) * e / max(length, 1)))
            cv2.line(img, pa, pb, color, th, cv2.LINE_AA)


def render(src, boxes, title, legend, mode):
    """mode 'gt': solid boxes; mode 'pred': dashed (>0.25) / dotted thin (0.10-0.25). Native resolution, plus header/legend strips."""
    img = cv2.imdecode(np.fromfile(str(src), np.uint8), cv2.IMREAD_COLOR)
    H, W = img.shape[:2]
    sc = max(0.38, min(1.6, max(W, H) / 1400))
    th = max(2, int(round(2 * sc)))
    lfs = max(0.42, 0.45 * sc)                     # label font scale (readable on small images)
    lth = 1 if lfs < 0.7 else 2
    for b in boxes:
        x1, y1, x2, y2 = (int(round(v)) for v in b["box"])
        col = COLOR[b["cls"]]
        if mode == "gt":
            cv2.rectangle(img, (x1, y1), (x2, y2), col, th, cv2.LINE_AA)
        elif b["conf"] > 0.25:
            dashed_rect(img, (x1, y1), (x2, y2), col, th, max(6, int(9 * sc)))
        else:
            dashed_rect(img, (x1, y1), (x2, y2), col, max(1, th - 1), max(3, int(4 * sc)))
        (tw, tht), base = cv2.getTextSize(b["label"], cv2.FONT_HERSHEY_SIMPLEX, lfs, lth)
        ty = y1 - 3 if y1 - tht - 6 >= 0 else min(H - 2, y2 + tht + 4)
        tx = min(max(0, x1), max(0, W - tw - 4))
        cv2.rectangle(img, (tx, ty - tht - 3), (tx + tw + 4, ty + 3), col, -1)
        cv2.putText(img, b["label"], (tx + 2, ty), cv2.FONT_HERSHEY_SIMPLEX, lfs, (255, 255, 255), lth, cv2.LINE_AA)
    if W < 640:  # narrow image: pad on the right (image itself stays at native scale) so header and legend fit
        img = np.hstack([img, np.full((H, 640 - W, 3), 200, np.uint8)])
        W = 640
    fs = max(0.45, 0.5 * sc)
    lh = int(26 * max(1, sc))
    lines = title.split(" || ")
    hfs = min([fs] + [fs * (W - 12) / max(1, cv2.getTextSize(t, cv2.FONT_HERSHEY_SIMPLEX, fs, 1)[0][0]) for t in lines])
    head = np.full((len(lines) * lh + 8, W, 3), 25, np.uint8)
    for i, t in enumerate(lines):
        cv2.putText(head, t, (6, (i + 1) * lh - 4), cv2.FONT_HERSHEY_SIMPLEX, hfs, (255, 255, 255), 1, cv2.LINE_AA)
    rows = [legend[i:i + 3] for i in range(0, len(legend), 3)] if W < 900 else [legend]
    leg = np.full((len(rows) * (lh + 6) + 6, W, 3), 245, np.uint8)
    for r, items in enumerate(rows):
        x = 6
        y = r * (lh + 6) + lh - 2
        for text, col, style in items:
            if style == "solid":
                cv2.rectangle(leg, (x, y - lh + 8), (x + 28, y - 2), col, 2)
            elif style == "dash":
                dashed_rect(leg, (x, y - lh + 8), (x + 28, y - 2), col, 2, 5)
            elif style == "dot":
                dashed_rect(leg, (x, y - lh + 8), (x + 28, y - 2), col, 1, 2)
            else:
                pass
            cv2.putText(leg, text, (x + (34 if style else 0), y - 6), cv2.FONT_HERSHEY_SIMPLEX, fs * 0.9, (20, 20, 20), 1, cv2.LINE_AA)
            x += (34 if style else 0) + cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, fs * 0.9, 1)[0][0] + 18
    return np.vstack([head, img, leg])


def write_jpg(path, img):
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 92])
    assert ok
    new_file(path).write_bytes(buf.tobytes())


def main():
    t0 = time.time()
    if (OUT / "review_images").exists():
        raise FileExistsError("review_images/ already exists")
    stage_a = sorted(p for p in OUT.rglob("*") if p.is_file())
    watch = [DS, WEIGHTS, P1] + stage_a
    before = manifest(watch)
    stage_a_hashes = {p.relative_to(OUT).as_posix(): sha256(p) for p in stage_a}
    inputs = {str(p.relative_to(PROJECT)): sha256(p) for p in (P1 / "predictions_raw.json", P1 / "dataset_audit.json", SCRIPTS / "select_sample.py")}

    selected, pilot = S.selected, set(S.pilot)
    assert len(selected) == 100 and len(pilot) == 20 and pilot <= set(selected)
    recs = {im["image"]: im for im in S.clean}
    main80 = sorted(n for n in selected if n not in pilot)
    double_full = set(random.Random(DOUBLE_SEED).sample(main80, 20))
    order = sorted(pilot) + main80                     # pilot first, then main, each alphabetical

    man_rows, sheet = {"pilot": [], "main": []}, None
    sheet = {"pilot": [], "main": []}
    generated = []
    legend_gt = [("GROUND TRUTH (existing labels), solid:", None, None)] + [(c, COLOR[c], "solid") for c in NAMES.values()]
    legend_pr = [("MODEL PREDICTIONS (not ground truth):", None, None)] + [(c, COLOR[c], "dash") for c in NAMES.values()] + \
                [("dashed = conf > 0.25", None, None), ("dotted thin = 0.10-0.25", (90, 90, 90), "dot")]
    for n in order:
        src = TEST / "images" / n
        src_sha = sha256(src)
        image_id = "T-" + src_sha[:10]
        rec, by = recs[n], S.by if hasattr(S, "by") else None
        w, h = rec["w"], rec["h"]
        gts = read_labels(n, w, h)
        assert len(gts) == len(rec["gt"]) and all(int(a[0]) == int(b[0]) and np.allclose(a[1:], b[1:], atol=0.02) for a, b in zip(gts, rec["gt"])), n
        # predictions shown: production-NMS set, conf > 0.10, sorted by confidence (P01 = highest)
        shown = sorted([p for p in rec["prod"] if p[1] > S.LOW], key=lambda p: -p[1])
        pid = {id(p): f"P{i + 1:02d}" for i, p in enumerate(shown)}
        m, claimed = S.greedy(shown, [[g[0], *g[1:]] for g in gts], S.LOW)
        gt_match = {k: p for p, k in m if k is not None}
        # copy original byte-identically
        copy = new_file(OUT / "review_images/originals" / f"{image_id}{src.suffix.lower()}")
        shutil.copyfile(src, copy)
        copy_sha = sha256(copy)
        assert copy_sha == src_sha, n
        # renders
        rel = f"test/images/{n}"
        gt_boxes = [{"box": g[1:], "cls": NAMES[g[0]], "label": f"G{k + 1:02d} {NAMES[g[0]]}"} for k, g in enumerate(gts)]
        pr_boxes = [{"box": p[2:], "cls": NAMES[p[0]], "conf": p[1], "label": f"{pid[id(p)]} {NAMES[p[0]]} {p[1]:.2f}"} for p in shown]
        gpath = OUT / "review_images/gt" / f"{image_id}_gt.jpg"
        ppath = OUT / "review_images/pred" / f"{image_id}_pred.jpg"
        write_jpg(gpath, render(src, gt_boxes, f"{image_id} | split: test | {n} || PASS 1: GROUND TRUTH ONLY (existing labels)", legend_gt, "gt"))
        write_jpg(ppath, render(src, pr_boxes, f"{image_id} | split: test | {n} || PASS 2: MODEL PREDICTIONS ONLY (not ground truth)", legend_pr, "pred"))
        # review rows
        part = "pilot" if n in pilot else "main"
        base = {"image_id": image_id, "split": "test", "image_file": n, "selection_category": "withheld_see_manifest",
                "all_flags": "withheld_see_manifest", "review_round": part, "policy_version": POLICY_VERSION}
        rows = [{**base, "item_id": f"{image_id}-IMG", "item_type": "IMAGE"}]
        for k, g in enumerate(gts):
            r = {**base, "item_id": f"{image_id}-G{k + 1:02d}", "item_type": "GT", "existing_class": NAMES[g[0]],
                 "existing_bbox_xyxy_px": fmt_box(g[1:]), "existing_bbox_wh_px": wh(g[1:])}
            p = gt_match.get(k)
            if p is None:   # report the best-overlapping other-class prediction, if any
                cands = [(S.iou(q[2:], g[1:]), q) for q in shown if q[0] != g[0] and S.iou(q[2:], g[1:]) >= 0.5]
                if cands:
                    v, p = max(cands, key=lambda t: t[0])
                    r.update(auto_match=f"matched_other_class:{pid[id(p)]}", auto_match_iou=f"{v:.2f}")
                else:
                    r.update(auto_match="unmatched", auto_match_iou="")
            else:
                r.update(auto_match=f"matched_same_class:{pid[id(p)]}", auto_match_iou=f"{S.iou(p[2:], g[1:]):.2f}")
            if p is not None:
                r.update(model_class=NAMES[p[0]], model_conf=f"{p[1]:.3f}", model_bbox_xyxy_px=fmt_box(p[2:]), model_bbox_wh_px=wh(p[2:]))
            rows.append(r)
        n_pred_rows = 0
        for p, k in m:   # D11 option B: unmatched >0.25 (all classes) + unmatched NoHelmet/NoVest 0.10-0.25
            if k is not None or not (p[1] > 0.25 or p[0] in NEG):
                continue
            best = max([(S.iou(p[2:], g[1:]), j) for j, g in enumerate(gts)], default=(0.0, None))
            am = "unmatched"
            if best[1] is not None and best[0] >= 0.5:
                am = f"overlaps_other_class:G{best[1] + 1:02d}" if gts[best[1]][0] != p[0] else f"overlaps_claimed_same_class:G{best[1] + 1:02d}"
            elif best[1] is not None and best[0] >= 0.1:
                am = f"partial_overlap:G{best[1] + 1:02d}"
            rows.append({**base, "item_id": f"{image_id}-{pid[id(p)]}", "item_type": "PRED", "model_class": NAMES[p[0]],
                         "model_conf": f"{p[1]:.3f}", "model_bbox_xyxy_px": fmt_box(p[2:]), "model_bbox_wh_px": wh(p[2:]),
                         "auto_match": am, "auto_match_iou": f"{best[0]:.2f}"})
            n_pred_rows += 1
        sheet[part] += rows
        cs = Counter(NAMES[g[0]] for g in gts)
        flags = sorted(S.by[n]["flags"])
        stratum = selected[n]
        man_rows[part].append({
            "image_id": image_id, "image_file": n, "original_relative_path": f"dataset/processed/PPE/{rel}", "split": "test",
            "label_relative_path": f"dataset/processed/PPE/test/labels/{Path(n).stem}.txt",
            "review_category": stratum, "all_flags": ";".join(flags),
            "sampling_method": "simple_random_from_test_clean" if stratum == "S0_random" else "stratified_uniform_random_within_pool",
            "random_seed": S.SEED, "in_pilot": "yes" if n in pilot else "no",
            "pilot_seed": S.SEED + 1 if n in pilot else "",
            "second_review_scope": "full" if (n in pilot or n in double_full) else
                                   ("image_row" if stratum in ("S1_novest_fp_high", "S2_nohelmet_fp_high", "S5_neg_fn") else "uncertain_items_only"),
            "double_review_seed": DOUBLE_SEED if n in double_full else "",
            "annotation_scope": S.by[n]["scope"], "width_px": w, "height_px": h,
            "gt_total": len(gts), **{f"gt_{c}": cs.get(c, 0) for c in NAMES.values()},
            "predictions_rendered_gt_0.10": len(shown), "pred_review_rows": n_pred_rows,
            "source_sha256": src_sha, "copy_relative_path": copy.relative_to(OUT).as_posix(), "copy_sha256": copy_sha,
            "sha256_match": "yes", "gt_render": gpath.relative_to(OUT).as_posix(), "pred_render": ppath.relative_to(OUT).as_posix()})
        generated += [copy, gpath, ppath]

    def write_csv(path, cols, rows):
        with open(new_file(path), "x", newline="", encoding="utf-8") as f:
            wr = csv.DictWriter(f, fieldnames=cols, extrasaction="raise")
            wr.writeheader()
            for r in rows:
                wr.writerow({c: r.get(c, "") for c in cols})
        generated.append(Path(path))

    mcols = list(man_rows["pilot"][0].keys())
    write_csv(OUT / "review_manifest.csv", mcols, man_rows["pilot"] + man_rows["main"])
    write_csv(OUT / "review_sheet_pilot.csv", COLS, sheet["pilot"])
    write_csv(OUT / "review_sheet_main.csv", COLS, sheet["main"])

    # index.html (reviewer-facing: instructions, approved policy, legend, image list; no selection reasons, no provisional review notes)
    def row_html(r, i):
        return (f"<tr><td>{i}</td><td><code>{r['image_id']}</code></td><td>{html.escape(r['image_file'])}</td>"
                f"<td>{r['width_px']}×{r['height_px']}</td><td>{r['gt_total']}</td>"
                f"<td><a href='{r['copy_relative_path'].replace('review_images/', '')}'>original</a></td>"
                f"<td><a href='{r['gt_render'].replace('review_images/', '')}'>pass 1: ground truth</a></td>"
                f"<td><a href='{r['pred_render'].replace('review_images/', '')}'>pass 2: predictions</a></td></tr>")
    head = "<tr><th>#</th><th>image_id</th><th>file</th><th>size</th><th>GT boxes</th><th colspan=3>open</th></tr>"
    page = (INDEX_HTML
            .replace("{{PILOT}}", head + "".join(row_html(r, i + 1) for i, r in enumerate(man_rows["pilot"])))
            .replace("{{MAIN}}", head + "".join(row_html(r, i + 1) for i, r in enumerate(man_rows["main"])))
            .replace("{{POLICY_VERSION}}", POLICY_VERSION))
    ip = new_file(OUT / "review_images/index.html")
    ip.write_text(page, encoding="utf-8")
    generated.append(ip)

    after = manifest(watch)
    log = {"created": time.strftime("%Y-%m-%d %H:%M:%S"), "script": "scripts/build_review_package.py",
           "script_sha256": sha256(Path(__file__)), "inputs_sha256": inputs, "checkpoint_sha256": sha256(WEIGHTS),
           "selection_seed": S.SEED, "pilot_seed": S.SEED + 1, "double_review_seed": DOUBLE_SEED,
           "protected_manifest": {"watched": [str(p) for p in watch], "before": before, "after": after, "unchanged": before == after},
           "stage_a_files_sha256": stage_a_hashes,
           "originals": [{"image_file": r["image_file"], "source_sha256": r["source_sha256"], "copy": r["copy_relative_path"],
                          "copy_sha256": r["copy_sha256"]} for r in man_rows["pilot"] + man_rows["main"]],
           "generated_files": [{"path": p.relative_to(OUT).as_posix(), "bytes": p.stat().st_size, "sha256": sha256(p)} for p in generated],
           "counts": {"images": len(order), "pilot_images": len(pilot), "pilot_rows": Counter(r["item_type"] for r in sheet["pilot"]),
                      "main_rows": Counter(r["item_type"] for r in sheet["main"])},
           "seconds": round(time.time() - t0, 1)}
    lp = new_file(OUT / "package_audit_log.json")
    lp.write_text(json.dumps(log, indent=1), encoding="utf-8")
    print(json.dumps({k: log[k] for k in ("counts", "seconds", "checkpoint_sha256")}, indent=1))
    print("protected manifest unchanged:", before == after, before["files"])
    print("generated files:", len(generated) + 1, "bytes:", sum(p.stat().st_size for p in generated) + lp.stat().st_size)
    if before != after:
        sys.exit("WARNING: protected files changed")


INDEX_HTML = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>M5 Phase 2 annotation review package</title>
<style>body{font:14px/1.45 system-ui,sans-serif;max-width:1100px;margin:24px auto;padding:0 16px;color:#1f2937}
table{border-collapse:collapse;width:100%;margin:8px 0 24px}td,th{border:1px solid #d1d5db;padding:4px 8px;text-align:left;vertical-align:top}
th{background:#f3f4f6}code{background:#f3f4f6;padding:0 3px}.warn{background:#fff7ed;border-left:4px solid #c2410c;padding:8px 12px}
h2{margin-top:32px}.sw{display:inline-block;width:22px;height:12px;border:3px solid;margin-right:4px;vertical-align:middle}</style></head><body>
<h1>Annotation review package: test-clean (M5 Phase 2)</h1>
<p class="warn"><b>Review only.</b> Nothing here changes the dataset. Model predictions are <b>not</b> ground truth: an unmatched
prediction is a <i>missing annotation</i> only if you, the reviewer, confirm it. When the visual evidence is insufficient, do not force a label:
record <code>uncertain</code> with <code>insufficient_evidence = yes</code>.</p>

<h2>1. Procedure</h2>
<ol>
<li>Save your own copy of the sheet, e.g. <code>review_sheet_pilot_R1.csv</code> (Reviewer 1) or <code>…_R2.csv</code> (Reviewer 2). Never edit the
original sheet. Do not look at the other reviewer's file. Fill in <code>reviewer_id</code> with your role placeholder (R1 or R2) and <code>review_date</code>.</li>
<li><b>Pass 1, ground truth only.</b> Open the <i>original</i> (zoom to 100% at native resolution) and the <i>pass 1</i> render. Hide the model columns
(<code>model_class</code>, <code>model_conf</code>, <code>model_bbox_xyxy_px</code>, <code>auto_match</code>, <code>auto_match_iou</code>, <code>model_bbox_wh_px</code>) and the PRED rows.
Judge every <b>GT</b> row and the <b>IMAGE</b> row, and add an <b>ADDED</b> row for each assessable person or object with no label.
Do not open the pass 2 render yet.</li>
<li><b>Pass 2, model predictions.</b> Open the <i>pass 2</i> render. Judge every <b>PRED</b> row and fill <code>model_assessment</code> on the GT rows.
Do not change pass 1 answers; if pass 2 makes you doubt one, write it in <code>reviewer_notes</code>.</li>
<li>The project owner (adjudicator) collects both files, computes agreement and resolves disagreements in a separate file.</li>
</ol>

<h2>2. Fields</h2>
<table><tr><th>Row type</th><th>What it is</th></tr>
<tr><td>IMAGE</td><td>One per image: <code>image_head_labels_complete</code>, <code>image_torso_labels_complete</code> (yes / no / not_applicable / unsure),
<code>unlabelled_assessable_people</code> (number), notes.</td></tr>
<tr><td>GT</td><td>An existing label (<code>G##</code> in the pass 1 render).</td></tr>
<tr><td>PRED</td><td>A model prediction with no same-class label at IoU ≥ 0.5 (<code>P##</code> in the pass 2 render). Listed: every such prediction above conf 0.25,
plus NoHelmet/NoVest between 0.10 and 0.25. Helmet and Vest predictions between 0.10 and 0.25 are drawn but have no row.</td></tr>
<tr><td>ADDED</td><td>Added by you: a real, assessable object that neither the labels nor the model boxed. Give <code>suggested_class</code> and an approximate <code>suggested_bbox_xyxy_px</code> (pixels, x1,y1,x2,y2).</td></tr></table>
<table><tr><th><code>review_status</code></th><th>On a GT row</th><th>On a PRED row</th></tr>
<tr><td>correct</td><td>label is right (class and visible extent)</td><td>the labels are right to have no box here, so this is a genuine model false positive</td></tr>
<tr><td>missing_annotation</td><td>n/a</td><td>a real, assessable object of this (or <code>suggested_class</code>) class has no label</td></tr>
<tr><td>wrong_class</td><td>the label's class is wrong</td><td>the prediction sits on a label whose class is wrong</td></tr>
<tr><td>wrong_bbox</td><td>the label's box extent is wrong</td><td>the prediction sits on a same-class label whose box is wrong</td></tr>
<tr><td>uncertain</td><td colspan=2>not decidable from the image; set <code>insufficient_evidence</code> and add case tags</td></tr>
<tr><td>not_applicable</td><td colspan=2>outside the policy scope (e.g. a person in a poster, screen or reflection), or a duplicate prediction</td></tr></table>
<p><code>model_assessment</code>: model_correct, model_false_positive, model_wrong_class, model_localization_error, model_missed, unsure, n/a.
Use <code>existing_label_unsupported = yes</code> for a label on something that is not there or cannot be assessed.
<code>suggested_*</code> fields are a record only. <b>They are never applied to the dataset.</b></p>

<h2>3. Approved policy ({{POLICY_VERSION}})</h2>
<ul>
<li><b>Two independent attributes per person.</b> Head: Helmet / NoHelmet. Torso: Vest / NoVest. Judge each one on its own.</li>
<li><b>Confirmed absence versus insufficient evidence.</b> NoHelmet needs the top of the head visible with no hard hat on it. NoVest needs enough of the torso
(shoulders and chest at minimum) visible to see no hi-vis garment. Helmet and Vest may be recognised from partial views.
Never infer the presence or absence of PPE from an invisible region: use <code>uncertain</code>.</li>
<li><b>Helmet</b>: industrial hard hat worn on the head. Helmets carried or lying around are not labelled.
<b>Soft caps, hats, hoods, headscarves</b>: <code>uncertain</code>, tag <code>soft_headwear</code>.
<b>Bicycle or motorcycle helmets</b>: <code>uncertain</code>, tag <code>non_hard_hat_helmet</code>.</li>
<li><b>Vest</b>: high-visibility garment worn on the torso (fluorescent fabric and/or retroreflective strips). <b>NoVest</b>: torso visible with ordinary clothing.
<b>Ambiguous hi-vis jackets or coveralls</b>: <code>uncertain</code>, tag <code>hivis_non_vest_garment</code>.
<b>Bright ordinary clothing resembling a vest</b>: <code>uncertain</code>, tag <code>vest_like_clothing</code>.</li>
<li><b>Boxes</b>: head boxes include the face. Boxes cover the <b>visible</b> extent only. Existing whole-body torso boxes: tag <code>whole_body_box</code>
(do not judge them wrong for that reason alone). Box dimensions are listed in pixels (<code>*_wh_px</code>).</li>
<li><b>Size</b>: judge at native resolution and 100% zoom. There is no minimum pixel size in this phase. If you cannot decide, use <code>uncertain</code> with tag <code>too_small</code>.</li>
<li><b>Back views</b>: assessable only if the relevant region shows enough evidence; otherwise <code>uncertain</code> (tag <code>back_view</code>).</li>
<li><b>Who is in scope</b>: every real, visible person, including officials and visitors. People only in posters, screens or reflections: <code>not_applicable</code>
(tag <code>poster_or_reflection</code>). Record ambiguous cases with a note.</li>
<li><b>Annotation scope (open question)</b>: many images carry only head labels or only torso labels. <b>Do not treat this alone as an error.</b>
Record it on the IMAGE row (<code>image_head_labels_complete</code>, <code>image_torso_labels_complete</code>), and still mark individual objects you can see.</li>
<li>Several people close together: one head box and one torso box per person. No box may span two people. Unclear ownership: <code>uncertain</code>.</li>
</ul>
<p><b>Case tags</b> (separate with <code>;</code>): soft_headwear, non_hard_hat_helmet, carried_ppe, hivis_non_vest_garment, vest_like_clothing, back_view,
head_top_hidden, torso_occluded, image_edge, too_small, crowd_overlap, motion_blur_or_dark, poster_or_reflection, box_extent_amodal, whole_body_box, duplicate_label.</p>

<h2>4. Legend</h2>
<p>Pass 1 renders: <b>solid</b> boxes = existing labels, IDs <code>G01…</code>. Pass 2 renders: <b>dashed</b> boxes = predictions with conf &gt; 0.25,
<b>dotted thin</b> = 0.10–0.25, IDs <code>P01…</code> (P01 = highest confidence), with class and confidence. Colours:
<span class="sw" style="border-color:#28a028"></span>Helmet <span class="sw" style="border-color:#dc2828"></span>NoHelmet
<span class="sw" style="border-color:#ff7800"></span>NoVest <span class="sw" style="border-color:#0096c8"></span>Vest.
Every box also carries its class name, so colour is never the only cue. All coordinates are pixels in the original image.</p>

<h2>5. Pilot: 20 images (review these first)</h2><table>{{PILOT}}</table>
<h2>6. Main review: 80 images (only after the pilot has been reviewed and the policy confirmed)</h2><table>{{MAIN}}</table>
</body></html>"""

if __name__ == "__main__":
    main()
